"""The repair-lab template installs through the builder's own checks and works end to end through the API."""

from rest_framework.test import APITestCase

from apps.accounts.tests import make_user
from apps.builder.models import Page
from apps.records.models import Record


class RepairLabTemplateTests(APITestCase):
    def setUp(self):
        self.admin = make_user("boss", role="admin")
        self.tech = make_user("tim", role="manager")
        self.client.force_authenticate(self.admin)
        res = self.client.post("/api/builder/templates/repair_lab/install/")
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual(self.client.post("/api/builder/templates/repair_lab/install/").data["created"], [])  # twice is safe

    def post(self, slug, data, expect=201):
        res = self.client.post(f"/api/pages/{slug}/records/", {"data": data}, format="json")
        self.assertEqual(res.status_code, expect, res.data)
        return res.data

    def move(self, slug, rec, key, note="", expect=200):
        res = self.client.post(f"/api/pages/{slug}/records/{rec['id']}/transition/", {"transition": key, "note": note}, format="json")
        self.assertEqual(res.status_code, expect, res.data)
        return res.data

    def data(self, rec):
        return Record.objects.get(pk=rec["id"]).data

    def test_listed(self):
        listed = self.client.get("/api/builder/templates/").data
        self.assertEqual(listed[0]["key"], "repair_lab")
        self.assertEqual(len(listed[0]["installed"]), Page.objects.count())

    def test_repair_lifecycle_cost_and_savings(self):
        model = self.post("train-models", {"name": "Talgo 250"})
        pn = self.post("part-numbers", {"part_number": "TLG-CONV-01", "name": "Auxiliary converter", "train_model": model["id"],
                                        "replacement_price": "10000000", "max_repairs": 3})
        unit = self.post("units", {"serial": "SN-001", "part": pn["id"], "received_on": "2026-10-01"})
        self.assertEqual(unit["status"], "received")
        self.assertEqual(unit["data"]["replacement_price"], "10000000.00")

        gasket = self.post("spare-parts", {"code": "G-1", "name": "Gasket", "unit_price": "25000", "min_stock": 5})
        self.post("stock-moves", {"part": gasket["id"], "reason": "receipt", "qty": "10", "document_no": "IN-1"})
        self.assertEqual(self.data(gasket)["on_hand"], "10")

        self.client.force_authenticate(self.tech)
        case = self.post("repair-cases", {"unit": unit["id"], "opened_on": "2026-10-02", "technician": self.tech.pk, "defect_short": "No output"})
        self.post("stock-moves", {"part": gasket["id"], "reason": "issue_repair", "qty": "4", "repair_case": case["id"]})
        self.post("stock-moves", {"part": gasket["id"], "reason": "issue_repair", "qty": "40", "repair_case": case["id"]}, expect=400)  # not in stock
        self.post("stock-moves", {"part": gasket["id"], "reason": "issue_other", "qty": "1"}, expect=400)  # needs a note
        self.assertEqual(self.data(gasket)["on_hand"], "6")
        self.assertFalse(self.data(gasket)["low_stock"])

        self.client.patch(f"/api/pages/repair-cases/records/{case['id']}/", {"data": {"work_hours": "5", "finished_on": "2026-10-05"}}, format="json")
        c = self.data(case)
        self.assertEqual((c["parts_cost"], c["labor_cost"], c["cost"], c["savings"]), ("100000.00", "300000.00", "400000.00", "9600000.00"))
        self.move("repair-cases", case, "to_testing")
        self.move("repair-cases", case, "testing_ok")
        u = self.data(unit)
        self.assertEqual((u["repairs"], u["total_repair_cost"], u["total_savings"]), (1, "400000.00", "9600000.00"))
        self.assertEqual(self.data(pn)["total_savings"], "9600000.00")  # summary of a summary

        # through the unit lifecycle; required fields per move
        for key in ("start_diagnosis", "start_repair", "to_qc", "qc_pass"):
            self.move("units", unit, key)
        self.move("units", unit, "start_trial", expect=400)  # trial date and train missing
        self.client.patch(f"/api/pages/units/records/{unit['id']}/", {"data": {"trial_start": "2026-10-06", "trial_train": "T250-04 / car 3"}}, format="json")
        self.move("units", unit, "start_trial")
        self.assertEqual(self.data(unit)["trial_end"], "2026-11-05")
        self.client.patch(f"/api/pages/units/records/{unit['id']}/", {"data": {"in_service_since": "2026-11-05"}}, format="json")
        self.move("units", unit, "trial_passed")

        # it fails again within 90 days: repeat failure, the earlier repair didn't hold
        self.move("units", unit, "back_to_lab", "Converter dead again")
        again = self.post("repair-cases", {"unit": unit["id"], "opened_on": "2026-11-20", "technician": self.tech.pk, "defect_short": "Again"})
        self.assertTrue(again["data"]["is_repeat"])
        self.move("repair-cases", case, "didnt_hold", "Failed after 14 days")
        u = self.data(unit)
        self.assertEqual((u["repairs"], u["repeat_failures"], u["total_savings"]), (2, 1, "0.00"))

        # ledger rows can't be edited
        move = Record.objects.filter(page__slug="stock-moves").first()
        res = self.client.patch(f"/api/pages/stock-moves/records/{move.pk}/", {"data": {"qty": "1"}}, format="json")
        self.assertEqual(res.status_code, 403)
