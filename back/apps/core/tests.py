from rest_framework.test import APITestCase


class CoreApiTests(APITestCase):
    def test_health_is_public(self):
        res = self.client.get("/api/health/")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["database"], "ok")

    def test_meta_is_public_and_lists_roles(self):
        res = self.client.get("/api/meta/")
        self.assertEqual(res.status_code, 200)
        self.assertIn("app_name", res.data)
        self.assertEqual([r["value"] for r in res.data["accounts"]["roles"]], ["admin", "manager", "member", "viewer"])
