from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import override_settings
from django.core.cache import cache
from rest_framework.test import APITestCase

User = get_user_model()
PASSWORD = "Str0ng-pass-123"


def make_user(username, role="member", password=PASSWORD):
    user = User(username=username, role=role)
    user.set_password(password)
    user.save()
    return user


class AuthTests(APITestCase):
    def setUp(self):
        cache.clear()  # login is throttled per IP
        self.ann = make_user("ann")

    def login(self, password=PASSWORD, username="ann"):
        return self.client.post("/api/auth/login/", {"username": username, "password": password}, format="json")

    def test_login_and_me(self):
        res = self.login()
        self.assertEqual(res.status_code, 200)
        self.assertNotIn("password", res.data["user"])
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {res.data['token']}")
        self.assertEqual(self.client.get("/api/auth/me/").data["username"], "ann")

    def test_wrong_password_and_inactive(self):
        self.assertEqual(self.login("nope").status_code, 400)
        self.ann.is_active = False
        self.ann.save()
        self.assertEqual(self.login().status_code, 400)

    def test_api_needs_token(self):
        self.assertEqual(self.client.get("/api/auth/me/").status_code, 401)
        self.client.credentials(HTTP_AUTHORIZATION="Bearer forged")
        self.assertEqual(self.client.get("/api/auth/me/").status_code, 401)

    def test_deactivation_kills_token(self):
        token = self.login().data["token"]
        self.ann.is_active = False
        self.ann.save()
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
        self.assertEqual(self.client.get("/api/auth/me/").status_code, 401)

    def test_change_password_kills_old_token(self):
        old = self.login().data["token"]
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {old}")
        res = self.client.post(
            "/api/auth/change-password/", {"old_password": PASSWORD, "new_password": "a-much-better-one-9"}, format="json"
        )
        self.assertEqual(res.status_code, 200)
        self.assertEqual(self.client.get("/api/auth/me/").status_code, 401)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {res.data['token']}")
        self.assertEqual(self.client.get("/api/auth/me/").status_code, 200)

    def test_login_is_throttled(self):
        for _ in range(10):
            self.login("wrong")
        self.assertEqual(self.login().status_code, 429)


class UserAdminTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.admin = make_user("boss", role="admin")
        self.member = make_user("mia")

    def test_only_admins_manage_users(self):
        self.client.force_authenticate(self.member)
        self.assertEqual(self.client.get("/api/users/").status_code, 403)
        self.client.force_authenticate(self.admin)
        self.assertEqual(self.client.get("/api/users/").data["count"], 2)

    @override_settings(AUTH_PASSWORD_VALIDATORS=settings.STRICT_PASSWORD_VALIDATORS)
    def test_create_validates_password(self):
        self.client.force_authenticate(self.admin)
        res = self.client.post("/api/users/", {"username": "new", "password": "123", "role": "viewer"}, format="json")
        self.assertEqual(res.status_code, 400)
        self.assertIn("password", res.data)
        res = self.client.post("/api/users/", {"username": "new", "password": "Good-pass-2026", "role": "viewer"}, format="json")
        self.assertEqual(res.status_code, 201)
        self.assertTrue(User.objects.get(username="new").check_password("Good-pass-2026"))

    @override_settings(AUTH_PASSWORD_VALIDATORS=[])  # SIMPLE_PASSWORDS=True
    def test_simple_passwords_accept_anything(self):
        self.client.force_authenticate(self.admin)
        res = self.client.post("/api/users/", {"username": "easy", "password": "1", "role": "viewer"}, format="json")
        self.assertEqual(res.status_code, 201)
        self.assertTrue(User.objects.get(username="easy").check_password("1"))

    def test_admin_cannot_lock_self_out(self):
        self.client.force_authenticate(self.admin)
        res = self.client.patch(f"/api/users/{self.admin.pk}/", {"role": "viewer"}, format="json")
        self.assertEqual(res.status_code, 400)
        res = self.client.patch(f"/api/users/{self.admin.pk}/", {"is_active": False}, format="json")
        self.assertEqual(res.status_code, 400)

    def test_admin_role_grants_django_admin(self):
        self.assertTrue(self.admin.is_staff)
        self.assertFalse(self.member.is_staff)
