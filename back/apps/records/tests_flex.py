"""The configurable parts: workflows as data, conditions, formulas, rules, preview and number patterns."""

from unittest import mock

from django.utils import timezone
from rest_framework.test import APITestCase

from apps.accounts.tests import make_user
from apps.builder.models import Field, Page, Rule, StatusProfile

from .models import AuditEvent, Record
from .tests import field


class FlexTests(APITestCase):
    def setUp(self):
        self.admin = make_user("boss", role="admin")
        self.manager = make_user("max", role="manager")
        self.member = make_user("mia")

        self.items = Page.objects.create(slug="items", title="Items", is_published=True, title_field="name")
        field(self.items, "name", "text", 1, required=True)
        field(self.items, "price", "decimal", 2)
        field(self.items, "kind", "select", 3, options=["goods", "service"])

        self.orders = Page.objects.create(slug="orders", title="Orders", is_published=True,
                                          status_profile=StatusProfile.objects.get(key="approval"), title_field="ref")
        field(self.orders, "ref", "text", 1, required=True)
        field(self.orders, "item", "reference", 2, reference_page=self.items)
        field(self.orders, "qty", "integer", 3)
        field(self.orders, "delivery", "select", 4, options=["pickup", "express"])
        field(self.orders, "address", "text", 5, visible_when='delivery != "pickup"', required_when='delivery == "express"')
        field(self.orders, "total", "computed", 6, expression="qty * item.price", result_type="decimal", validators={"decimal_places": 2})
        self.client.force_authenticate(self.member)
        self.item = self.post(self.items, {"name": "Bolt", "price": "2.50", "kind": "goods"}).data

    def url(self, page, extra=""):
        return f"/api/pages/{page.slug}/records/{extra}"

    def post(self, page, data):
        return self.client.post(self.url(page), {"data": data}, format="json")

    # ---- conditions and formulas

    def test_hidden_fields_are_neither_checked_nor_saved(self):
        res = self.post(self.orders, {"ref": "A", "delivery": "pickup", "address": "ignored"})
        self.assertEqual(res.status_code, 201, res.data)
        self.assertIsNone(res.data["data"]["address"])
        res = self.post(self.orders, {"ref": "B", "delivery": "express"})
        self.assertEqual(res.data["data"], {"address": ["This field is required."]})

    def test_computed_values_are_stored_and_ignored_as_input(self):
        res = self.post(self.orders, {"ref": "A", "item": self.item["id"], "qty": 3, "total": "999"})
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual(res.data["data"]["total"], "7.50")
        rec = res.data
        res = self.client.patch(self.url(self.orders, f"{rec['id']}/"), {"data": {"qty": 4}, "version": 1}, format="json")
        self.assertEqual(res.data["data"]["total"], "10.00")
        res = self.client.get(self.url(self.orders), {"ordering": "-total"})
        self.assertEqual(res.status_code, 200)

    def test_rules_and_preview(self):
        Rule.objects.create(page=self.orders, condition="coalesce(qty, 0) <= 10 or me.role != 'member'", field_key="qty", message="Members order at most 10.")
        res = self.post(self.orders, {"ref": "A", "qty": 11})
        self.assertEqual(res.data["data"], {"qty": ["Members order at most 10."]})
        self.client.force_authenticate(self.manager)
        self.assertEqual(self.post(self.orders, {"ref": "A", "qty": 11}).status_code, 201)

        self.client.force_authenticate(self.member)
        before = Record.objects.count()
        res = self.client.post(self.url(self.orders, "preview/"), {"data": {"ref": "", "delivery": "pickup", "item": self.item["id"], "qty": 2}}, format="json")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["computed"], {"total": "5.00"})
        self.assertIn("address", res.data["hidden"])
        self.assertIn("ref", res.data["errors"])
        self.assertEqual(Record.objects.count(), before)  # nothing saved

    def test_read_only_fields_refuse_changes(self):
        Field.objects.filter(page=self.orders, key="ref").update(readonly_when="qty > 5")
        rec = self.post(self.orders, {"ref": "A", "qty": 6})
        self.assertEqual(rec.data["data"], {"ref": ["You can't change this field now."]})  # applies on create too
        rec = self.post(self.orders, {"ref": "A", "qty": 1}).data
        self.client.patch(self.url(self.orders, f"{rec['id']}/"), {"data": {"qty": 6}}, format="json")
        res = self.client.patch(self.url(self.orders, f"{rec['id']}/"), {"data": {"ref": "B"}}, format="json")
        self.assertEqual(res.data["data"], {"ref": ["You can't change this field now."]})
        res = self.client.patch(self.url(self.orders, f"{rec['id']}/"), {"data": {"ref": "A", "qty": 7}}, format="json")
        self.assertEqual(res.status_code, 200)  # sending the unchanged value is fine

    # ---- workflow as data

    def test_transitions_by_key_with_required_fields_and_conditions(self):
        profile = StatusProfile.objects.get(key="approval")
        submit = profile.transitions.get(key="submit")
        submit.required_fields = ["qty"]
        submit.save()
        approve = profile.transitions.get(key="approve")
        approve.condition = "qty < 100"
        approve.save()

        rec = self.post(self.orders, {"ref": "A"}).data
        self.assertEqual([t["key"] for t in rec["permissions"]["transitions"]], ["submit"])
        move = lambda key, note="": self.client.post(self.url(self.orders, f"{rec['id']}/transition/"), {"transition": key, "note": note}, format="json")  # noqa: E731
        self.assertEqual(move("submit").data["data"], {"qty": ["Fill this in to submit."]})
        self.client.patch(self.url(self.orders, f"{rec['id']}/"), {"data": {"qty": 500}}, format="json")
        self.assertEqual(move("submit").status_code, 200)

        self.client.force_authenticate(self.manager)
        detail = self.client.get(self.url(self.orders, f"{rec['id']}/")).data
        self.assertEqual([t["key"] for t in detail["permissions"]["transitions"]], ["reject", "withdraw"])  # approve's condition is false
        self.assertEqual(move("approve").status_code, 403)
        self.assertEqual(move("reject").status_code, 400)  # needs a note
        self.assertEqual(move("reject", "Too many").data["status"], "rejected")

    def test_profile_editing_and_status_mapping(self):
        self.client.force_authenticate(self.admin)
        body = {
            "key": "tickets", "label": "Tickets",
            "statuses": [
                {"key": "new", "label": "New", "category": "open", "color": "#2266aa", "is_initial": True},
                {"key": "doing", "label": "In progress", "category": "active", "color": "#aa8800"},
                {"key": "done", "label": "Done", "category": "done", "color": "#228844", "locks_record": True},
            ],
            "transitions": [
                {"key": "start", "label": "Start", "source": "new", "target": "doing"},
                {"key": "finish", "label": "Finish", "source": "doing", "target": "done", "min_role": "manager"},
                {"key": "cancel", "label": "Cancel", "source": None, "target": "new", "condition": "qty > 1"},
            ],
        }
        res = self.client.post("/api/status-profiles/", body, format="json")
        self.assertEqual(res.status_code, 201, res.data)

        bad = {**body, "key": "bad", "statuses": [{**s, "is_initial": True} for s in body["statuses"]]}
        self.assertIn("statuses", self.client.post("/api/status-profiles/", bad, format="json").data)
        bad = {**body, "key": "bad2", "transitions": [{"key": "x", "label": "X", "source": "nope", "target": "done"}]}
        self.assertIn("transitions", self.client.post("/api/status-profiles/", bad, format="json").data)

        self.client.force_authenticate(self.member)
        self.post(self.orders, {"ref": "A"})
        self.client.force_authenticate(self.admin)
        # the orders are in "draft", which "tickets" lacks: a mapping is required
        res = self.client.patch("/api/pages/orders/", {"status_profile": "tickets"}, format="json")
        self.assertIn("status_map", res.data)
        res = self.client.patch("/api/pages/orders/", {"status_profile": "tickets", "status_map": {"draft": "new"}}, format="json")
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(list(Record.objects.filter(page=self.orders).values_list("status", flat=True)), ["new"])
        self.assertEqual(AuditEvent.objects.filter(note="Workflow changed").count(), 1)

        # the "cancel" condition reads qty, which orders has; removing a used status is refused
        res = self.client.put("/api/status-profiles/tickets/", {**body, "statuses": body["statuses"][1:]}, format="json")
        self.assertIn("statuses", res.data)
        self.assertEqual(self.client.delete("/api/status-profiles/tickets/").status_code, 409)  # a page uses it
        self.assertEqual(self.client.delete("/api/status-profiles/simple/").status_code, 409)  # built in

    def test_fields_used_by_expressions_cant_be_deleted(self):
        self.client.force_authenticate(self.admin)
        qty = Field.objects.get(page=self.orders, key="qty")
        res = self.client.delete(f"/api/fields/{qty.pk}/")
        self.assertEqual(res.status_code, 409)
        self.assertIn("Total", res.data["detail"])
        price = Field.objects.get(page=self.items, key="price")  # read through the link: item.price
        self.assertEqual(self.client.delete(f"/api/fields/{price.pk}/").status_code, 409)

    def test_builder_refuses_bad_expressions_and_cycles(self):
        self.client.force_authenticate(self.admin)
        add = lambda body: self.client.post("/api/pages/orders/fields/", body, format="json")  # noqa: E731
        res = add({"key": "x", "label": "X", "type": "text", "visible_when": "nope == 1"})
        self.assertIn("visible_when", res.data)
        res = add({"key": "y", "label": "Y", "type": "computed", "expression": "__import__('os')"})
        self.assertIn("expression", res.data)
        self.assertEqual(add({"key": "a", "label": "A", "type": "computed", "expression": "qty + 1", "result_type": "integer"}).status_code, 201)
        self.assertEqual(add({"key": "b", "label": "B", "type": "computed", "expression": "a + 1", "result_type": "integer"}).status_code, 201)
        a = Field.objects.get(page=self.orders, key="a")
        res = self.client.patch(f"/api/fields/{a.pk}/", {"expression": "b + 1"}, format="json")
        self.assertIn("circle", res.data["expression"][0])
        res = self.client.post("/api/builder/check-expression/", {"expression": "qty * 2", "page": "orders"}, format="json")
        self.assertTrue(res.data["ok"])

    # ---- numbering

    def test_number_patterns_restart_each_year(self):
        self.client.force_authenticate(self.admin)
        res = self.client.patch("/api/pages/items/", {"number_pattern": "IT-{seq:3}", "number_reset": "yearly"}, format="json")
        self.assertIn("number_pattern", res.data)  # a yearly reset needs the year in the number
        res = self.client.patch("/api/pages/items/", {"number_pattern": "IT-{yyyy}-{seq:3}", "number_reset": "yearly"}, format="json")
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(self.client.patch("/api/pages/items/", {"number_pattern": "{bogus}"}, format="json").status_code, 400)

        year = timezone.localdate().year
        self.assertEqual(self.post(self.items, {"name": "A"}).data["number"], f"IT-{year}-001")
        self.assertEqual(self.post(self.items, {"name": "B"}).data["number"], f"IT-{year}-002")
        with mock.patch("django.utils.timezone.localdate", return_value=timezone.localdate().replace(year=year + 1)):
            self.assertEqual(self.post(self.items, {"name": "C"}).data["number"], f"IT-{year + 1}-001")
        # the first record kept its old-style number
        self.assertEqual(Record.objects.get(page=self.items, number=1).number_text, "00001")
