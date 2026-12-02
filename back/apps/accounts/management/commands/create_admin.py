# python manage.py create_admin   -> administrator from ADMIN_USERNAME / ADMIN_PASSWORD / ADMIN_EMAIL (env)
# safe to run on every deploy: does nothing when the user exists (add --reset-password to change it)
import os

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Create the first administrator from ADMIN_USERNAME / ADMIN_PASSWORD / ADMIN_EMAIL."

    def add_arguments(self, parser):
        parser.add_argument("--reset-password", action="store_true")

    def handle(self, *args, **opts):
        username = os.getenv("ADMIN_USERNAME")
        password = os.getenv("ADMIN_PASSWORD")
        if not username or not password:
            raise CommandError("Set ADMIN_USERNAME and ADMIN_PASSWORD.")
        User = get_user_model()
        user = User.objects.filter(username=username).first()
        if user and not opts["reset_password"]:
            self.stdout.write(f"User {username!r} exists, nothing to do.")
            return
        if user is None:
            user = User(username=username, email=os.getenv("ADMIN_EMAIL", ""), is_superuser=True)
        user.set_password(password)
        user.save()
        self.stdout.write(self.style.SUCCESS(f"Administrator {username!r} is ready."))
