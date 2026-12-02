# permission_classes = [HasRole("manager")]  -> managers and admins
# permission_classes = [IsAdminRole]          -> admins only
# permission_classes = [IsAdminOrReadOnly]    -> everyone logged in may read, admins may change
from rest_framework.permissions import SAFE_METHODS, BasePermission


def HasRole(minimum):  # noqa: N802 (used like a class in permission_classes)
    class _HasRole(BasePermission):
        message = f"This needs the {minimum} role or higher."

        def has_permission(self, request, view):
            user = request.user
            return bool(user and user.is_authenticated and user.has_role(minimum))

    _HasRole.__name__ = f"HasRole_{minimum}"
    return _HasRole


IsAdminRole = HasRole("admin")


class IsAdminOrReadOnly(BasePermission):
    message = "Only administrators can change this."

    def has_permission(self, request, view):
        user = request.user
        if not (user and user.is_authenticated):
            return False
        return request.method in SAFE_METHODS or user.is_admin
