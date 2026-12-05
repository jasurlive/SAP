from django.test import SimpleTestCase
from rest_framework.test import APITestCase

from apps.accounts.tests import make_user

from . import fieldtypes as ft
from .models import Page


class FieldTypeTests(SimpleTestCase):
    def test_definition_rejects_bad_settings(self):
        bad = [
            ("text", {"min_value": 3}, []),  # validator not for this type
            ("text", {"min_length": 10, "max_length": 5}, []),  # min > max
            ("text", {"pattern": "([a-z"}, []),  # broken regex
            ("text", {"max_length": 99999}, []),  # above the hard limit
            ("select", {}, []),  # options required
            ("select", {}, ["a", "a"]),  # duplicate option
            ("email", {"allowed_domains": "not a domain"}, []),
            ("multiselect", {"max_choices": 5}, ["a", "b"]),  # more than there are options
            ("nope", {}, []),
        ]
        for field_type, validators, options in bad:
            with self.subTest(field_type=field_type, validators=validators), self.assertRaises(ft.FieldError):
                ft.check_definition(field_type, validators, options)

    def test_definition_normalises(self):
        validators, options = ft.check_definition("email", {"allowed_domains": "Acme.com, @corp.example.org", "unique": True}, [])
        self.assertEqual(validators, {"allowed_domains": ["acme.com", "corp.example.org"], "unique": True})
        _, options = ft.check_definition("select", {}, ["red", {"value": "b", "label": "Blue"}])
        self.assertEqual(options, [{"value": "red", "label": "red"}, {"value": "b", "label": "Blue"}])
        validators, _ = ft.check_definition("text", {"min_length": None, "unique": False, "pattern_message": "x"}, [])
        self.assertEqual(validators, {})  # empty settings are "off"; a message without a pattern is dropped

    def test_clean_values(self):
        ok = [
            ("text", "  Hello    world ", "Hello world"),
            ("email", "Ann@Example.COM", "Ann@example.com"),
            ("phone", "+998 (90) 123-45-67", "+998901234567"),
            ("integer", "42", 42),
            ("integer", 7.0, 7),
            ("decimal", "1,250.50", "1250.5"),
            ("decimal", 100, "100"),
            ("date", "2026-12-02", "2026-12-02"),
            ("datetime", "2026-12-02T10:00:00+05:00", "2026-12-02T05:00:00Z"),
            ("boolean", None, False),
            ("text", "   ", None),
            ("reference", "12", 12),
        ]
        for field_type, raw, expected in ok:
            with self.subTest(field_type=field_type, raw=raw):
                self.assertEqual(ft.clean_value(field_type, raw), expected)
        self.assertEqual(ft.clean_value("multiselect", ["b", "a", "b"], [{"value": "a"}, {"value": "b"}]), ["a", "b"])

        bad = [("integer", "4.5"), ("integer", True), ("decimal", "abc"), ("decimal", "NaN"), ("email", "nope"),
               ("url", "javascript:alert(1)"), ("phone", "12"), ("date", "02/12/2026"), ("boolean", "yes"),
               ("text", "x" * 300), ("select", "zzz"), ("integer", str(2**60))]
        for field_type, raw in bad:
            with self.subTest(field_type=field_type, raw=raw), self.assertRaises(ft.FieldError):
                ft.clean_value(field_type, raw, [{"value": "a"}])

    def test_validators(self):
        cases = [
            ("text", "ab", {"min_length": 3}),
            ("text", "abc-1", {"pattern": r"^[A-Z]{3}-\d$"}),
            ("integer", 5, {"min_value": 10}),
            ("decimal", "10.123", {"decimal_places": 2}),
            ("date", "2000-01-01", {"no_past": True}),
            ("date", "2026-01-01", {"max_date": "2025-12-31"}),
            ("email", "a@gmail.com", {"allowed_domains": ["acme.com"]}),
            ("boolean", False, {"must_be_true": True}),
            ("multiselect", ["a"], {"min_choices": 2}),
        ]
        for field_type, value, validators in cases:
            with self.subTest(field_type=field_type, validators=validators), self.assertRaises(ft.FieldError):
                ft.run_validators(field_type, value, validators)
        self.assertEqual(ft.run_validators("email", "a@eu.acme.com", {"allowed_domains": ["acme.com"]}), "a@eu.acme.com")
        with self.assertRaisesMessage(ft.FieldError, "Use the form ABC-1234."):
            ft.run_validators("text", "x", {"pattern": "^[A-Z]{3}-\\d{4}$", "pattern_message": "Use the form ABC-1234."})


class BuilderApiTests(APITestCase):
    def setUp(self):
        self.admin = make_user("boss", role="admin")
        self.member = make_user("mia")
        self.client.force_authenticate(self.admin)

    def make_page(self, **extra):
        res = self.client.post("/api/pages/", {"slug": "assets", "title": "Assets", "is_published": True, **extra}, format="json")
        self.assertEqual(res.status_code, 201, res.data)
        return res.data

    def add_field(self, slug="assets", **body):
        return self.client.post(f"/api/pages/{slug}/fields/", body, format="json")

    def test_only_admins_design(self):
        self.client.force_authenticate(self.member)
        self.assertEqual(self.client.post("/api/pages/", {"slug": "x", "title": "X"}, format="json").status_code, 403)
        self.assertEqual(self.client.get("/api/builder/schema/").status_code, 200)

    def test_unpublished_pages_hidden_from_non_admins(self):
        self.make_page(is_published=False)
        self.client.force_authenticate(self.member)
        self.assertEqual(self.client.get("/api/pages/").data, [])
        self.assertEqual(self.client.get("/api/pages/assets/").status_code, 404)

    def test_add_fields_with_validators(self):
        self.make_page()
        res = self.add_field(key="tag", label="Asset tag", type="text", required=True,
                             validators={"pattern": "^A\\d{5}$", "pattern_message": "A + 5 digits", "unique": True})
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual(Page.objects.get(slug="assets").title_field, "tag")  # first text field names records

        res = self.add_field(key="tag", label="Again", type="text")
        self.assertEqual(res.status_code, 400)
        self.assertIn("key", res.data)

        res = self.add_field(key="cost", label="Cost", type="decimal", validators={"min_value": 10, "max_value": 1})
        self.assertEqual(res.status_code, 400)
        self.assertIn("validators", res.data)

        res = self.add_field(key="Bad Key", label="x", type="text")
        self.assertEqual(res.status_code, 400)

        res = self.add_field(key="kind", label="Kind", type="select", default="zzz", options=["laptop", "phone"])
        self.assertEqual(res.status_code, 400)
        self.assertIn("default", res.data)

        res = self.add_field(key="owner", label="Owner", type="reference")
        self.assertEqual(res.status_code, 400)
        self.assertIn("reference_page", res.data)

        res = self.add_field(key="owner", label="Owner", type="reference", reference_page="assets")
        self.assertEqual(res.status_code, 201, res.data)

        res = self.add_field(key="terms", label="Terms", type="boolean", default=False, validators={"must_be_true": True})
        self.assertEqual(res.status_code, 201, res.data)

    def test_reorder_and_detail(self):
        self.make_page()
        a = self.add_field(key="a", label="A", type="text").data["id"]
        b = self.add_field(key="b", label="B", type="integer").data["id"]
        self.assertEqual(self.client.post("/api/pages/assets/fields/reorder/", {"order": [a]}, format="json").status_code, 400)
        res = self.client.post("/api/pages/assets/fields/reorder/", {"order": [b, a]}, format="json")
        self.assertEqual([f["key"] for f in res.data["fields"]], ["b", "a"])

    def test_key_and_type_locked_once_records_exist(self):
        self.make_page()
        field = self.add_field(key="name", label="Name", type="text").data
        self.client.post("/api/pages/assets/records/", {"data": {"name": "Drill"}}, format="json")
        res = self.client.patch(f"/api/fields/{field['id']}/", {"type": "integer"}, format="json")
        self.assertEqual(res.status_code, 400)
        res = self.client.patch(f"/api/fields/{field['id']}/", {"label": "Asset name", "validators": {"max_length": 50}}, format="json")
        self.assertEqual(res.status_code, 200, res.data)

    def test_readding_a_deleted_key_must_fit_old_values(self):
        self.make_page()
        name = self.add_field(key="name", label="Name", type="text").data
        self.add_field(key="code", label="Code", type="text")
        self.client.post("/api/pages/assets/records/", {"data": {"name": "Drill", "code": "AB-1"}}, format="json")
        self.client.delete(f"/api/fields/{name['id']}/")
        self.assertEqual(self.add_field(key="name", label="Qty", type="integer").status_code, 400)
        self.assertEqual(self.add_field(key="name", label="Name again", type="text").status_code, 201)

    def test_delete_page_needs_force_with_records(self):
        self.make_page()
        self.add_field(key="name", label="Name", type="text")
        self.client.post("/api/pages/assets/records/", {"data": {"name": "Drill"}}, format="json")
        self.assertEqual(self.client.delete("/api/pages/assets/").status_code, 409)
        self.assertEqual(self.client.delete("/api/pages/assets/?force=true").status_code, 204)

    def test_cannot_delete_page_others_link_to(self):
        self.make_page()
        self.client.post("/api/pages/", {"slug": "loans", "title": "Loans"}, format="json")
        self.add_field("loans", key="asset", label="Asset", type="reference", reference_page="assets")
        self.assertEqual(self.client.delete("/api/pages/assets/").status_code, 409)


class MenuOrderTests(APITestCase):
    def setUp(self):
        self.client.force_authenticate(make_user("boss", role="admin"))
        for slug, module in [("a", "Stock"), ("b", "Lab"), ("c", "Stock"), ("d", "Lab")]:
            self.client.post("/api/pages/", {"slug": slug, "title": slug.upper(), "module": module}, format="json")

    def slugs(self):
        return [p["slug"] for p in self.client.get("/api/pages/").data]

    def test_new_pages_go_last_and_order_is_saved_with_modules_kept_together(self):
        self.assertEqual(self.slugs(), ["a", "b", "c", "d"])
        res = self.client.post("/api/pages/reorder/", {"order": ["d", "c", "b", "a"]}, format="json")
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(self.slugs(), ["d", "b", "c", "a"])  # Lab first (d leads), then Stock

    def test_order_must_list_every_page_and_only_admins_may_change_it(self):
        res = self.client.post("/api/pages/reorder/", {"order": ["a", "b"]}, format="json")
        self.assertEqual(res.status_code, 400)
        self.client.force_authenticate(make_user("mia"))
        res = self.client.post("/api/pages/reorder/", {"order": ["a", "b", "c", "d"]}, format="json")
        self.assertEqual(res.status_code, 403)
