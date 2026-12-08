"""Nesting: pages inside pages (the page tree) and records inside records (parent links), at any depth."""

from rest_framework.test import APITestCase

from apps.accounts.tests import make_user
from apps.builder.models import Field, Page

from .models import AuditEvent, Record
from .tests import field


class PageTreeTests(APITestCase):
    def setUp(self):
        self.admin = make_user("boss", role="admin")
        self.member = make_user("mia")
        self.client.force_authenticate(self.admin)

    def make(self, slug, parent=None, **extra):
        res = self.client.post("/api/pages/", {"slug": slug, "title": slug.title(), "parent": parent, "is_published": True, **extra}, format="json")
        self.assertEqual(res.status_code, 201, res.data)
        return res.data

    def test_pages_nest_as_deep_as_needed_and_take_the_top_module(self):
        self.make("warehouse", module="Stock")
        parent = "warehouse"
        for depth in range(1, 8):
            parent = self.make(f"level-{depth}", parent=parent, module="Ignored")["slug"]
        deepest = Page.objects.get(slug="level-7")
        self.assertEqual(deepest.module, "Stock")
        self.assertEqual(len(deepest.ancestors()), 7)

        detail = self.client.get("/api/pages/level-3/").data
        self.assertEqual([a["slug"] for a in detail["ancestors"]], ["warehouse", "level-1", "level-2"])
        self.assertEqual([c["slug"] for c in detail["children"]], ["level-4"])

        # the top page's module flows down the whole tree
        self.client.patch("/api/pages/warehouse/", {"module": "Logistics"}, format="json")
        self.assertEqual(set(Page.objects.values_list("module", flat=True)), {"Logistics"})

        listed = {p["slug"]: p["parent"] for p in self.client.get("/api/pages/").data}
        self.assertEqual(listed["level-1"], "warehouse")
        self.assertIsNone(listed["warehouse"])

    def test_a_page_cannot_be_inside_itself(self):
        self.make("a")
        self.make("b", parent="a")
        self.make("c", parent="b")
        for parent in ("a", "c"):
            res = self.client.patch("/api/pages/a/", {"parent": parent}, format="json")
            self.assertEqual(res.status_code, 400)
            self.assertIn("parent", res.data)
        # moving a sub-page to the top level is fine
        res = self.client.patch("/api/pages/c/", {"parent": None}, format="json")
        self.assertEqual(res.status_code, 200, res.data)

    def test_a_page_with_sub_pages_is_not_deleted(self):
        self.make("a")
        self.make("b", parent="a")
        self.assertEqual(self.client.delete("/api/pages/a/").status_code, 409)
        self.assertEqual(self.client.delete("/api/pages/b/").status_code, 204)
        self.assertEqual(self.client.delete("/api/pages/a/").status_code, 204)

    def test_members_see_only_published_sub_pages(self):
        self.make("a")
        self.make("b", parent="a")
        self.make("hidden", parent="a", is_published=False)
        self.client.force_authenticate(self.member)
        detail = self.client.get("/api/pages/a/").data
        self.assertEqual([c["slug"] for c in detail["children"]], ["b"])


class RecordsInsideRecordsTests(APITestCase):
    def setUp(self):
        self.admin = make_user("boss", role="admin")
        self.member = make_user("mia")

        self.orders = Page.objects.create(slug="orders", title="Orders", is_published=True, title_field="ref")
        field(self.orders, "ref", "text", 1, required=True)
        self.lines = Page.objects.create(slug="lines", title="Lines", is_published=True, title_field="item", parent=self.orders)
        field(self.lines, "item", "text", 1)
        field(self.lines, "qty", "integer", 2)
        field(self.lines, "order", "reference", 3, reference_page=self.orders, is_parent_link=True, required=True)
        self.parts = Page.objects.create(slug="parts", title="Parts", is_published=True, title_field="name", parent=self.lines)
        field(self.parts, "name", "text", 1)
        field(self.parts, "line", "reference", 2, reference_page=self.lines, is_parent_link=True)
        field(self.orders, "line_count", "rollup", 2, reference_page=self.lines, result_type="integer",
              rollup={"link": "order", "agg": "count"})
        self.client.force_authenticate(self.member)

    def post(self, page, data):
        res = self.client.post(f"/api/pages/{page.slug}/records/", {"data": data}, format="json")
        self.assertEqual(res.status_code, 201, res.data)
        return res.data

    def test_three_levels_with_children_and_breadcrumbs(self):
        order = self.post(self.orders, {"ref": "SO-1"})
        line = self.post(self.lines, {"item": "Bolt", "qty": 3, "order": order["id"]})
        self.post(self.lines, {"item": "Nut", "qty": 5, "order": order["id"]})
        part = self.post(self.parts, {"name": "Thread", "line": line["id"]})

        self.assertEqual(Record.objects.get(pk=line["id"]).parent_id, order["id"])
        self.assertEqual([a["id"] for a in part["ancestors"]], [order["id"], line["id"]])
        self.assertEqual(part["ancestors"][0]["page"]["slug"], "orders")

        groups = self.client.get(f"/api/pages/orders/records/{order['id']}/children/").data
        self.assertEqual(len(groups), 1)
        self.assertEqual(groups[0]["page"]["slug"], "lines")
        self.assertEqual(groups[0]["count"], 2)
        self.assertEqual([r["title"] for r in groups[0]["records"]], ["Bolt", "Nut"])
        self.assertEqual([r["inside"] for r in groups[0]["records"]], [1, 0])
        self.assertEqual([c["key"] for c in groups[0]["columns"]], ["qty"])  # not the title, not the parent link

        # rollups over child records read the parent column
        self.assertEqual(self.client.get(f"/api/pages/orders/records/{order['id']}/").data["data"]["line_count"], 2)

        # parent links are child tables, not "related records"
        self.assertEqual(self.client.get(f"/api/pages/orders/records/{order['id']}/related/").data, [])

        res = self.client.get("/api/pages/lines/records/", {"parent": order["id"]})
        self.assertEqual(res.data["count"], 2)

    def test_moving_a_child_moves_its_parent_column(self):
        a = self.post(self.orders, {"ref": "A"})
        b = self.post(self.orders, {"ref": "B"})
        line = self.post(self.lines, {"item": "Bolt", "order": a["id"]})
        res = self.client.patch(f"/api/pages/lines/records/{line['id']}/", {"data": {"order": b["id"]}, "version": 1}, format="json")
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(Record.objects.get(pk=line["id"]).parent_id, b["id"])
        self.assertEqual(self.client.get(f"/api/pages/orders/records/{a['id']}/").data["data"]["line_count"], 0)
        self.assertEqual(self.client.get(f"/api/pages/orders/records/{b['id']}/").data["data"]["line_count"], 1)

    def test_deleting_a_record_deletes_everything_inside_it(self):
        order = self.post(self.orders, {"ref": "SO-1"})
        line = self.post(self.lines, {"item": "Bolt", "order": order["id"]})
        self.post(self.parts, {"name": "Thread", "line": line["id"]})
        other = self.post(self.orders, {"ref": "SO-2"})
        kept = self.post(self.lines, {"item": "Kept", "order": other["id"]})

        res = self.client.delete(f"/api/pages/orders/records/{order['id']}/")
        self.assertEqual(res.status_code, 204, getattr(res, "data", None))
        self.assertEqual(set(Record.objects.values_list("pk", flat=True)), {other["id"], kept["id"]})
        deleted = AuditEvent.objects.filter(action="deleted")
        self.assertEqual(deleted.count(), 3)
        self.assertTrue(deleted.filter(note__startswith="Deleted with Orders").exists())

    def test_an_outside_link_into_the_tree_blocks_the_delete(self):
        order = self.post(self.orders, {"ref": "SO-1"})
        line = self.post(self.lines, {"item": "Bolt", "order": order["id"]})
        notes = Page.objects.create(slug="notes", title="Notes", is_published=True)
        field(notes, "about", "reference", 1, reference_page=self.lines)
        self.post(notes, {"about": line["id"]})
        res = self.client.delete(f"/api/pages/orders/records/{order['id']}/")
        self.assertEqual(res.status_code, 409)
        self.assertEqual(Record.objects.filter(page=self.lines).count(), 1)

    def test_one_parent_link_per_page(self):
        self.client.force_authenticate(self.admin)
        res = self.client.post("/api/pages/lines/fields/", {"key": "other", "label": "Other", "type": "reference",
                                                          "reference_page": "orders", "is_parent_link": True}, format="json")
        self.assertEqual(res.status_code, 400)
        self.assertIn("is_parent_link", res.data)

    def test_turning_a_link_into_a_parent_link_fills_existing_records(self):
        tags = Page.objects.create(slug="tags", title="Tags", is_published=True)
        link = field(tags, "order", "reference", 1, reference_page=self.orders)
        order = self.post(self.orders, {"ref": "SO-1"})
        tag = self.post(tags, {"order": order["id"]})
        self.assertIsNone(Record.objects.get(pk=tag["id"]).parent_id)

        self.client.force_authenticate(self.admin)
        res = self.client.patch(f"/api/fields/{link.pk}/", {"is_parent_link": True}, format="json")
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(Record.objects.get(pk=tag["id"]).parent_id, order["id"])
        self.client.patch(f"/api/fields/{link.pk}/", {"is_parent_link": False}, format="json")
        self.assertIsNone(Record.objects.get(pk=tag["id"]).parent_id)


class SelfNestingTests(APITestCase):
    """A page whose parent link points at itself: records inside records of the same page, without limit."""

    def setUp(self):
        self.member = make_user("mia")
        self.tasks = Page.objects.create(slug="tasks", title="Tasks", is_published=True, title_field="name")
        field(self.tasks, "name", "text", 1)
        self.link = field(self.tasks, "parent_task", "reference", 2, reference_page=self.tasks, is_parent_link=True)
        self.client.force_authenticate(self.member)

    def post(self, data):
        res = self.client.post("/api/pages/tasks/records/", {"data": data}, format="json")
        self.assertEqual(res.status_code, 201, res.data)
        return res.data

    def test_deep_chain_cycles_and_top_level_filter(self):
        chain = [self.post({"name": "root"})]
        for i in range(30):
            chain.append(self.post({"name": f"t{i}", "parent_task": chain[-1]["id"]}))
        self.assertEqual(len(chain[-1]["ancestors"]), 30)

        # a record can't go inside one of its own sub-records, nor inside itself
        root = chain[0]
        for target in (chain[5]["id"], root["id"]):
            res = self.client.patch(f"/api/pages/tasks/records/{root['id']}/", {"data": {"parent_task": target}, "version": 1}, format="json")
            self.assertEqual(res.status_code, 400)
            self.assertIn("parent_task", res.data["data"])

        self.assertEqual(self.client.get("/api/pages/tasks/records/", {"parent": "none"}).data["count"], 1)

        res = self.client.delete(f"/api/pages/tasks/records/{chain[10]['id']}/")
        self.assertEqual(res.status_code, 204)
        self.assertEqual(Record.objects.filter(page=self.tasks).count(), 10)

    def test_sync_breaks_loops_in_old_data(self):
        from .services import sync_parents

        self.link.is_parent_link = False
        self.link.save()
        a = self.post({"name": "a"})
        b = self.post({"name": "b", "parent_task": a["id"]})
        Record.objects.filter(pk=a["id"]).update(data={"name": "a", "parent_task": b["id"]})  # a loop, written before
        self.link.is_parent_link = True
        self.link.save()
        sync_parents(self.tasks)
        parents = dict(Record.objects.values_list("pk", "parent_id"))
        self.assertTrue(parents[a["id"]] is None or parents[b["id"]] is None)
        self.assertFalse(Field.objects.filter(page=self.tasks, is_parent_link=True).count() != 1)
