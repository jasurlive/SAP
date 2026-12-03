"""Building blocks for any app: icons, person and file fields, summaries (rollups), related records."""

import shutil
import tempfile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, override_settings
from rest_framework.test import APITestCase

from apps.accounts.tests import make_user
from apps.builder import svg
from apps.builder.models import Field, IconAsset, Page, StatusProfile

from .models import Attachment, Record
from .tests import field

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


class SvgTests(SimpleTestCase):
    def test_scripts_handlers_and_external_links_are_removed(self):
        dirty = """<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="24" height="24" onload="alert(1)">
          <script>alert(1)</script><foreignObject><div>x</div></foreignObject>
          <a href="javascript:alert(1)"><path d="M0 0h24v24H0z"/></a>
          <path d="M1 1L5 5" fill="url(#g)" style="fill:url(http://evil/x)" onclick="x()"/>
          <use xlink:href="http://evil/sprite.svg#a"/><use href="#g"/>
        </svg>"""
        clean = svg.sanitize(dirty)
        for bad in ("script", "onload", "onclick", "foreignObject", "javascript", "evil", "<a"):
            self.assertNotIn(bad, clean)
        self.assertIn('viewBox="0 0 24 24"', clean)
        self.assertIn('fill="url(#g)"', clean)
        self.assertIn('href="#g"', clean)

    def test_refuses_non_svg_and_entities(self):
        for text in ["<html/>", "not xml", '<!DOCTYPE svg [<!ENTITY x "y">]><svg/>', "<svg/>"]:
            with self.subTest(text=text), self.assertRaises(svg.SvgError):
                svg.sanitize(text)


@override_settings(FILES_ROOT=tempfile.mkdtemp())
class PlatformTests(APITestCase):
    @classmethod
    def tearDownClass(cls):
        from django.conf import settings

        shutil.rmtree(settings.FILES_ROOT, ignore_errors=True)
        super().tearDownClass()

    def setUp(self):
        self.admin = make_user("boss", role="admin")
        self.member = make_user("mia")
        self.other = make_user("otto")
        ledger = StatusProfile.objects.get(key="simple")
        self.parts = Page.objects.create(slug="parts", title="Parts", is_published=True, title_field="name")
        field(self.parts, "name", "text", 1, required=True)
        field(self.parts, "price", "decimal", 2)
        field(self.parts, "min_stock", "integer", 3)
        field(self.parts, "photos", "file", 4, validators={"max_files": 2, "allowed_extensions": ["png", "pdf"]})
        field(self.parts, "owner", "user", 5)
        self.moves = Page.objects.create(slug="moves", title="Stock moves", is_published=True, status_profile=ledger)
        field(self.moves, "part", "reference", 1, required=True, reference_page=self.parts)
        field(self.moves, "qty", "integer", 2, required=True)
        field(self.moves, "amount", "computed", 3, expression="qty * part.price", result_type="decimal")
        self.client.force_authenticate(self.admin)
        res = self.client.post("/api/pages/parts/fields/", {
            "key": "on_hand", "label": "On hand", "type": "rollup", "reference_page": "moves",
            "rollup": {"link": "part", "agg": "sum", "field": "qty"},
        }, format="json")
        self.assertEqual(res.status_code, 201, res.data)
        self.client.post("/api/pages/parts/fields/", {
            "key": "issues", "label": "Issues", "type": "rollup", "reference_page": "moves",
            "rollup": {"link": "part", "agg": "count", "filter": "qty < 0"},
        }, format="json")
        self.client.post("/api/pages/parts/fields/", {
            "key": "low", "label": "Low", "type": "computed", "result_type": "boolean", "expression": "on_hand < coalesce(min_stock, 0)",
        }, format="json")
        self.client.force_authenticate(self.member)

    def post(self, slug, data):
        return self.client.post(f"/api/pages/{slug}/records/", {"data": data}, format="json")

    def test_rollups_follow_the_ledger(self):
        part = self.post("parts", {"name": "Gasket", "price": "2.5", "min_stock": 5}).data
        self.assertEqual(part["data"]["on_hand"], 0)  # a sum of whole numbers stays whole
        self.assertTrue(part["data"]["low"])
        self.post("moves", {"part": part["id"], "qty": 10})
        move = self.post("moves", {"part": part["id"], "qty": -3}).data
        self.assertEqual(move["data"]["amount"], "-7.5")
        data = Record.objects.get(pk=part["id"]).data
        self.assertEqual((data["on_hand"], data["issues"], data["low"]), (7, 1, False))
        self.client.patch(f"/api/pages/moves/records/{move['id']}/", {"data": {"qty": -6}}, format="json")
        self.assertEqual(Record.objects.get(pk=part["id"]).data["on_hand"], 4)
        self.assertTrue(Record.objects.get(pk=part["id"]).data["low"])  # the formula reads the summary
        self.client.force_authenticate(self.admin)
        self.client.delete(f"/api/pages/moves/records/{move['id']}/")
        self.assertEqual(Record.objects.get(pk=part["id"]).data["on_hand"], 10)
        # a part with moves can still be deleted? no: moves link to it
        self.assertEqual(self.client.delete(f"/api/pages/parts/records/{part['id']}/").status_code, 409)
        # the fields a summary reads can't be deleted
        qty = Field.objects.get(page=self.moves, key="qty")
        self.assertEqual(self.client.delete(f"/api/fields/{qty.pk}/").status_code, 409)

    def test_rollup_definition_is_checked(self):
        self.client.force_authenticate(self.admin)
        add = lambda cfg: self.client.post("/api/pages/parts/fields/", {"key": "x", "label": "X", "type": "rollup", "reference_page": "moves", "rollup": cfg}, format="json")  # noqa: E731
        self.assertIn("rollup", add({"link": "nope", "agg": "count"}).data)
        self.assertIn("rollup", add({"link": "part", "agg": "sum", "field": "part"}).data)  # not a number
        self.assertIn("rollup", add({"link": "part", "agg": "count", "filter": "bogus > 1"}).data)

    def test_files_upload_attach_download(self):
        res = self.client.post("/api/pages/parts/files/", {"field": "photos", "file": SimpleUploadedFile("a.png", PNG)}, format="multipart")
        self.assertEqual(res.status_code, 201, res.data)
        file_id = res.data["id"]
        bad = self.client.post("/api/pages/parts/files/", {"field": "photos", "file": SimpleUploadedFile("x.png", b"<html>")}, format="multipart")
        self.assertEqual(bad.status_code, 400)  # content doesn't match the extension
        bad = self.client.post("/api/pages/parts/files/", {"field": "photos", "file": SimpleUploadedFile("x.svg", b"<svg/>")}, format="multipart")
        self.assertEqual(bad.status_code, 400)

        # someone else can't claim or read a fresh upload
        self.client.force_authenticate(self.other)
        self.assertEqual(self.post("parts", {"name": "B", "photos": [file_id]}).status_code, 400)
        self.assertEqual(self.client.get(f"/api/files/{file_id}/").status_code, 404)

        self.client.force_authenticate(self.member)
        part = self.post("parts", {"name": "A", "photos": [file_id]}).data
        self.assertEqual(part["files"][0]["name"], "a.png")
        self.assertEqual(Attachment.objects.get(pk=file_id).record_id, part["id"])
        res = self.client.get(f"/api/files/{file_id}/")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res["X-Content-Type-Options"], "nosniff")
        self.client.force_authenticate(self.other)
        self.assertEqual(self.client.get(f"/api/files/{file_id}/").status_code, 200)  # saved: visible with the page

        self.client.force_authenticate(self.member)
        self.client.patch(f"/api/pages/parts/records/{part['id']}/", {"data": {"photos": []}}, format="json")
        self.assertFalse(Attachment.objects.filter(pk=file_id).exists())

    def test_person_field_filters_and_people_lookup(self):
        self.post("parts", {"name": "Mine", "owner": self.member.pk})
        self.post("parts", {"name": "Theirs", "owner": self.other.pk})
        res = self.client.get("/api/pages/parts/records/", {"field.owner": "me"})
        self.assertEqual([r["title"] for r in res.data["results"]], ["Mine"])
        self.assertEqual(res.data["results"][0]["people"][self.member.pk]["name"], "mia")
        self.other.is_active = False
        self.other.save()
        self.assertEqual(self.post("parts", {"name": "X", "owner": self.other.pk}).status_code, 400)
        names = [p["name"] for p in self.client.get("/api/people/").data]
        self.assertNotIn("otto", names)
        self.assertNotIn("email", self.client.get("/api/people/").data[0])

    def test_related_records(self):
        part = self.post("parts", {"name": "Gasket", "price": "1"}).data
        self.post("moves", {"part": part["id"], "qty": 4})
        res = self.client.get(f"/api/pages/parts/records/{part['id']}/related/")
        self.assertEqual(res.data[0]["page"]["slug"], "moves")
        self.assertEqual(res.data[0]["count"], 1)

    def test_icons(self):
        self.client.force_authenticate(self.admin)
        upload = SimpleUploadedFile("train.svg", b'<svg viewBox="0 0 24 24"><path d="M0 0h1" onclick="x"/><script>x</script></svg>')
        res = self.client.post("/api/icons/", {"file": upload}, format="multipart")
        self.assertEqual(res.status_code, 201, res.data)
        self.assertNotIn("script", res.data["svg"])
        icon_id = res.data["id"]
        for icon in (f"asset:{icon_id}", "lu:LuTrainFront", "box"):
            self.assertEqual(self.client.patch("/api/pages/parts/", {"icon": icon}, format="json").status_code, 200, icon)
        for icon in ("zz:Nope", "lu:<script>", "asset:00000000-0000-0000-0000-000000000000", "nonexistent"):
            self.assertEqual(self.client.patch("/api/pages/parts/", {"icon": icon}, format="json").status_code, 400, icon)
        self.client.patch("/api/pages/parts/", {"icon": f"asset:{icon_id}"}, format="json")
        self.assertEqual(self.client.delete(f"/api/icons/{icon_id}/").status_code, 409)  # in use
        self.client.force_authenticate(self.member)
        self.assertEqual(self.client.get("/api/icons/").status_code, 200)
        self.assertEqual(self.client.post("/api/icons/", {"svg": "<svg/>"}, format="json").status_code, 403)
        self.assertTrue(IconAsset.objects.exists())
