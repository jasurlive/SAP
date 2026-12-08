# ACCOUNTS: who people are and what they may do.
#   models.py          User with one role: admin > manager > member > viewer
#   tokens.py          signed login tokens (no table) that die when the password changes or the user is deactivated
#   authentication.py  Authorization: Bearer <token>
#   permissions.py     HasRole("manager"), IsAdminRole ...
#
#   POST /api/auth/login/            {"username", "password"} -> {"token", "expires_in", "user"}
#   GET  /api/auth/me/
#   POST /api/auth/change-password/  {"old_password", "new_password"} -> {"token", ...}
#   /api/users/                      admins only: list, create, update (no delete: deactivate instead)
from django.apps import AppConfig


class AccountsConfig(AppConfig):
    name = "apps.accounts"

    def api_meta(self):
        from django.conf import settings

        from .models import User

        return {
            "roles": [{"value": v, "label": str(label)} for v, label in User.Role.choices],
            "password_min_length": settings.PASSWORD_MIN_LENGTH,
            "simple_passwords": settings.SIMPLE_PASSWORDS,
        }
