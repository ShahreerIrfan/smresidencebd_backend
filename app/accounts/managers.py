import re

from django.contrib.auth.models import BaseUserManager


def normalize_mobile(raw: str) -> str:
    digits = re.sub(r"[^\d+]", "", raw.strip())
    if digits.startswith("+880"):
        local = digits[4:]
    elif digits.startswith("880"):
        local = digits[3:]
    elif digits.startswith("0"):
        local = digits[1:]
    else:
        local = digits
    if not re.fullmatch(r"1[3-9]\d{8}", local):
        raise ValueError(f"Invalid Bangladeshi mobile number: {raw}")
    return f"+880{local}"


class UserManager(BaseUserManager):
    def _create_user(self, mobile, password=None, **extra):
        if not mobile:
            raise ValueError("A mobile number is required.")
        mobile = normalize_mobile(mobile)
        user = self.model(mobile=mobile, **extra)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_user(self, mobile, password=None, **extra):
        extra.setdefault("is_staff", False)
        extra.setdefault("is_superuser", False)
        return self._create_user(mobile, password, **extra)

    def create_superuser(self, mobile, password=None, **extra):
        extra.setdefault("is_staff", True)
        extra.setdefault("is_superuser", True)
        extra.setdefault("role", "ADMIN")
        if extra.get("is_staff") is not True:
            raise ValueError("Superuser must have is_staff=True.")
        if extra.get("is_superuser") is not True:
            raise ValueError("Superuser must have is_superuser=True.")
        return self._create_user(mobile, password, **extra)
