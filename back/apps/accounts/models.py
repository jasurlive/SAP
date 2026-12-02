from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    class Role(models.TextChoices):
        ADMIN = "admin", "Administrator"  # everything: page builder, users
        MANAGER = "manager", "Manager"  # all records: edit, delete, approve
        MEMBER = "member", "Member"  # create records, edit own open records
        VIEWER = "viewer", "Viewer"  # read only

    RANK = {"viewer": 0, "member": 1, "manager": 2, "admin": 3}

    role = models.CharField(max_length=10, choices=Role.choices, default=Role.MEMBER)

    class Meta:
        ordering = ["username"]

    def save(self, *args, **kwargs):
        # superusers (createsuperuser) are admins; admins may open /admin/
        if self.is_superuser:
            self.role = self.Role.ADMIN
        self.is_staff = self.role == self.Role.ADMIN
        super().save(*args, **kwargs)

    def has_role(self, minimum):
        return self.is_active and self.RANK[self.role] >= self.RANK[minimum]

    @property
    def is_admin(self):
        return self.has_role("admin")

    @property
    def is_manager(self):
        return self.has_role("manager")

    @property
    def display_name(self):
        return self.get_full_name() or self.username
