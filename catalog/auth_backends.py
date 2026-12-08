from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend

from .models import mobile_digits


class EmailOrPhoneBackend(ModelBackend):
    """Lets customers log in with their email address or their 10-digit mobile number."""

    def authenticate(self, request, username=None, password=None, **kwargs):
        if not username or not password:
            return None
        User = get_user_model()
        username = username.strip()
        if "@" in username:
            users = User.objects.filter(email__iexact=username)
        elif len(digits := mobile_digits(username)) == 10:
            users = User.objects.filter(profile__phone_digits=digits)
        else:
            return None
        for user in users:
            if user.check_password(password) and self.user_can_authenticate(user):
                return user
        User().set_password(password)  # same work as a real check, so timing doesn't reveal unknown accounts
        return None
