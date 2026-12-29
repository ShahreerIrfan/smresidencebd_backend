from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend

from .managers import normalize_mobile

User = get_user_model()


class MobileBackend(ModelBackend):
    def authenticate(self, request, mobile=None, password=None, **kwargs):
        if mobile is None:
            mobile = kwargs.get("username")
        if mobile is None:
            return None
        try:
            mobile = normalize_mobile(mobile)
        except ValueError:
            return None
        try:
            user = User.objects.get(mobile=mobile)
        except User.DoesNotExist:
            User().set_password(password)
            return None
        if user.check_password(password) and self.user_can_authenticate(user):
            return user
        return None
