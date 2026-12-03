from django.core.management import call_command
from rest_framework.test import APITestCase

from apps.accounts.tests import make_user
from apps.builder.fieldtypes import check_definition
from apps.builder.models import Field, Page, StatusProfile

from .models import AuditEvent, Record


def field(page, key, type, position, **extra):
    validators, options = check_definition(type, extra.pop("validators", {}), extra.pop("options", []))
    return Field.objects.create(page=page, key=key, label=key.title(), type=type, position=position,
                                validators=validators, options=options, **extra)


class RecordApiTests(APITestCase):
    def setUp(self):
        self.admin = make_user("boss", role="admin")
        self.manager = make_user("max", role="manager")
        self.member = make_user("mia")
        self.other = make_user("otto")
        self.viewer = make_user("vic", role="viewer")

        self.vendors = Page.objects.create(slug="vendors", title="Vendors", is_published=True, number_pattern="V-{seq:5}", title_field="name")
        field(self.vendors, "name", "text", 1, required=True, validators={"unique": True, "max_length": 50})
        field(self.vendors, "email", "email", 2, validators={"allowed_domains": ["example.com"]})
        field(self.vendors, "rating", "integer", 3, validators={"min_value": 1, "max_value": 5})
        field(self.vendors, "kind", "select", 4, options=["goods", "services"], default="goods")

        self.invoices = Page.objects.create(slug="invoices", title="Invoices", is_published=True, status_profile=StatusProfile.objects.get(key="approval"), title_field="ref")
        field(self.invoices, "ref", "text", 1, required=True)
        field(self.invoices, "vendor", "reference", 2, required=True, reference_page=self.vendors)
        field(self.invoices, "amount", "decimal", 3, required=True, validators={"min_value": 0.01, "decimal_places": 2})

    def url(self, page, pk=None, extra=""):
        base = f"/api/pages/{page.slug}/records/"
        return f"{base}{pk}/{extra}" if pk else base + extra

    def create(self, page, data, user=None):
        self.client.force_authenticate(user or self.member)
        return self.client.post(self.url(page), {"data": data}, format="json")

    # ---- validation

    def test_create_validates_and_cleans(self):
        res = self.create(self.vendors, {"name": "  Acme   Ltd ", "email": "X@EXAMPLE.com", "rating": "4"})
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual(res.data["data"], {"name": "Acme Ltd", "email": "X@example.com", "rating": 4, "kind": "goods"})
        self.assertEqual(res.data["number"], "V-00001")
        self.assertEqual(res.data["title"], "Acme Ltd")
        self.assertEqual(res.data["status"], "active")

    def test_errors_are_per_field(self):
        res = self.create(self.vendors, {"email": "a@gmail.com", "rating": 9, "kind": "x", "hack": 1})
        self.assertEqual(res.status_code, 400)
        self.assertEqual(set(res.data["data"]), {"name", "email", "rating", "kind", "hack"})
        self.assertFalse(Record.objects.exists())

    def test_unique_is_case_insensitive_and_excludes_self(self):
        first = self.create(self.vendors, {"name": "Acme"}).data
        res = self.create(self.vendors, {"name": "ACME"})
        self.assertEqual(res.status_code, 400)
        self.assertIn("V-00001", res.data["data"]["name"][0])
        res = self.client.patch(self.url(self.vendors, first["id"]), {"data": {"name": "Acme"}, "version": 1}, format="json")
        self.assertEqual(res.status_code, 200)

    def test_reference_must_exist_on_target_page(self):
        vendor = self.create(self.vendors, {"name": "Acme"}).data
        res = self.create(self.invoices, {"ref": "INV-1", "vendor": 999, "amount": "10"})
        self.assertIn("vendor", res.data["data"])
        res = self.create(self.invoices, {"ref": "INV-1", "vendor": vendor["id"], "amount": "10.5"})
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual(res.data["refs"]["vendor"]["title"], "Acme")
        # the vendor can't be deleted while an invoice links to it
        self.client.force_authenticate(self.admin)
        self.assertEqual(self.client.delete(self.url(self.vendors, vendor["id"])).status_code, 409)

    # ---- permissions

    def test_viewer_reads_only(self):
        self.create(self.vendors, {"name": "Acme"})
        res = self.create(self.vendors, {"name": "Other"}, user=self.viewer)
        self.assertEqual(res.status_code, 403)
        self.assertEqual(self.client.get(self.url(self.vendors)).data["count"], 1)

    def test_members_edit_only_their_own(self):
        rec = self.create(self.vendors, {"name": "Acme"}).data
        self.client.force_authenticate(self.other)
        self.assertFalse(self.client.get(self.url(self.vendors, rec["id"])).data["permissions"]["can_edit"])
        res = self.client.patch(self.url(self.vendors, rec["id"]), {"data": {"name": "Hijack"}}, format="json")
        self.assertEqual(res.status_code, 403)
        self.client.force_authenticate(self.manager)
        res = self.client.patch(self.url(self.vendors, rec["id"]), {"data": {"rating": 5}}, format="json")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["data"]["name"], "Acme")  # PATCH keeps the other values

    def test_stale_version_is_rejected(self):
        rec = self.create(self.vendors, {"name": "Acme"}).data
        self.client.patch(self.url(self.vendors, rec["id"]), {"data": {"rating": 3}, "version": 1}, format="json")
        res = self.client.patch(self.url(self.vendors, rec["id"]), {"data": {"rating": 4}, "version": 1}, format="json")
        self.assertEqual(res.status_code, 409)

    # ---- workflow

    def test_workflow(self):
        vendor = self.create(self.vendors, {"name": "Acme"}).data
        inv = self.create(self.invoices, {"ref": "INV-1", "vendor": vendor["id"], "amount": "99.99"}).data
        self.assertEqual(inv["status"], "draft")
        self.assertEqual([t["to"] for t in inv["permissions"]["transitions"]], ["submitted"])

        move = lambda to, note="": self.client.post(self.url(self.invoices, inv["id"], "transition/"), {"to": to, "note": note}, format="json")  # noqa: E731
        self.assertEqual(move("approved").status_code, 403)  # members can't approve
        self.assertEqual(move("submitted").data["status"], "submitted")
        self.assertEqual(self.client.patch(self.url(self.invoices, inv["id"]), {"data": {"amount": "1"}}, format="json").status_code, 403)

        self.client.force_authenticate(self.manager)
        self.assertEqual(move("rejected").status_code, 400)  # needs a reason
        self.assertEqual(move("rejected", "Wrong amount").data["status"], "rejected")

        self.client.force_authenticate(self.member)
        self.assertEqual(move("draft").data["status"], "draft")
        self.assertEqual(move("submitted").status_code, 200)
        self.client.force_authenticate(self.manager)
        approved = move("approved").data
        self.assertFalse(approved["permissions"]["can_edit"])
        self.assertFalse(approved["permissions"]["can_delete"])

        history = self.client.get(self.url(self.invoices, inv["id"], "history/")).data
        self.assertEqual(history[0]["changes"], {"status": ["submitted", "approved"]})
        self.assertEqual(AuditEvent.objects.filter(record_id=inv["id"]).count(), 6)

    # ---- list, export, lookup

    def test_list_search_filter_order_export(self):
        for name, rating, kind in [("Alpha", 2, "goods"), ("Beta", 5, "services"), ("Gamma", 3, "services")]:
            self.create(self.vendors, {"name": name, "rating": rating, "kind": kind})
        res = self.client.get(self.url(self.vendors), {"search": "bet"})
        self.assertEqual([r["title"] for r in res.data["results"]], ["Beta"])
        res = self.client.get(self.url(self.vendors), {"field.kind": "services", "ordering": "-rating"})
        self.assertEqual([r["title"] for r in res.data["results"]], ["Beta", "Gamma"])
        res = self.client.get(self.url(self.vendors), {"ordering": "rating"})
        self.assertEqual([r["title"] for r in res.data["results"]], ["Alpha", "Gamma", "Beta"])

        self.create(self.vendors, {"name": "=HYPERLINK(1)"})
        res = self.client.get(self.url(self.vendors, extra="export/"))
        text = b"".join(res.streaming_content).decode("utf-8-sig")
        self.assertTrue(text.startswith("Number,Status,Name,Email,Rating,Kind"))
        self.assertIn(",services,", text)
        self.assertIn("'=HYPERLINK(1)", text)  # formula injection neutralised

        res = self.client.get(self.url(self.vendors, extra="lookup/"), {"search": "gam"})
        self.assertEqual([r["title"] for r in res.data], ["Gamma"])

    def test_dashboard(self):
        self.create(self.vendors, {"name": "Acme"})
        res = self.client.get("/api/dashboard/")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["totals"]["records"], 1)
        self.assertEqual(len(res.data["per_day"]), 14)
        self.assertEqual(res.data["per_day"][-1]["count"], 1)


class SeedDemoTests(APITestCase):
    def test_seed_demo_runs_twice(self):
        make_user("boss", role="admin")
        call_command("seed_demo", verbosity=0)
        call_command("seed_demo", verbosity=0)
        orders = Page.objects.get(slug="sales-orders")
        self.assertEqual(sorted(orders.records.values_list("status", flat=True)), ["approved", "draft", "submitted"])
