from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend

from .models import mobile_digits


class EmailOrMobileBackend(ModelBackend):
    """Lets customers log in with their email address or 10-digit mobile number (staff usernames still work too)."""

    def authenticate(self, request, username=None, password=None, **kwargs):
        if not username or password is None:
            return None
        User = get_user_model()
        user = User.objects.filter(username__iexact=username).first() or User.objects.filter(email__iexact=username).order_by("id").first()
        if user is None and "@" not in username and len(digits := mobile_digits(username)) == 10:
            user = User.objects.filter(profile__phone_digits=digits).first()
        if user is None:
            User().set_password(password)  # same work as a real check, so timing doesn't reveal which accounts exist
            return None
        if user.check_password(password) and self.user_can_authenticate(user):
            return user
        return None
