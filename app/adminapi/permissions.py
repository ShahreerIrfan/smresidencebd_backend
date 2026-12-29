from rest_framework.permissions import BasePermission


class IsAdminRole(BasePermission):
    """Only active users with the ADMIN role. Everyone else: 403 (or 401 if anonymous)."""

    def has_permission(self, request, view):
        user = request.user
        return bool(
            user and user.is_authenticated and user.is_active and user.role == "ADMIN"
        )
