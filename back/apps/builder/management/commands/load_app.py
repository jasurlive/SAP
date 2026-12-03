# python manage.py load_app repair_lab             -> install a shipped template (apps/builder/app_templates/)
# python manage.py load_app path/to/my_app.json    -> install your own template file
# Existing pages and workflows (same slug / key) are left alone, so running it twice is safe.
import json
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from apps.builder import packages


class Command(BaseCommand):
    help = "Install an app template (workflows, pages, fields, rules) from a JSON file or a shipped template key."

    def add_arguments(self, parser):
        parser.add_argument("template", help="Template key (e.g. repair_lab) or path to a .json file")

    def handle(self, *args, template, **opts):
        user = get_user_model().objects.filter(role="admin", is_active=True).order_by("pk").first()
        try:
            path = Path(template)
            package = json.loads(path.read_text(encoding="utf-8")) if path.suffix == ".json" else packages.read_template(template)
            result = packages.install(package, user)
        except (OSError, ValueError, packages.PackageError) as exc:
            raise CommandError(str(exc)) from exc
        for line in result["created"]:
            self.stdout.write(self.style.SUCCESS(f"created {line}"))
        for line in result["skipped"]:
            self.stdout.write(f"skipped {line} (exists)")
