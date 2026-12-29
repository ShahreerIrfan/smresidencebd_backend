from rest_framework.permissions import BasePermission


class IsCustomer(BasePermission):
    """Resident-only endpoints (/me/*): admins get 403, anonymous gets 401."""

    def has_permission(self, request, view):
        user = request.user
        return bool(
            user and user.is_authenticated and user.is_active and user.role == "CUSTOMER"
        )
