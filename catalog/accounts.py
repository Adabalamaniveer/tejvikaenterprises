"""Customer accounts: log in with a one-time code sent to their email (no passwords), and the My account tabs.

The same step works for new and returning customers: enter email → receive a 6-digit code → enter it.
A new customer (or one without delivery details) then completes "Account details" before carrying on
to wherever they were going (e.g. checkout). Staff still log in to /admin/ with their username and password.
"""
import logging
import secrets
from datetime import timedelta

from django import forms
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model, login
from django.contrib.auth.decorators import login_required
from django.core.mail import EmailMessage
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac
from django.utils.http import url_has_allowed_host_and_scheme, urlencode
from django.views.decorators.http import require_POST

from .models import CustomerProfile, LoginCode, Order, SiteSettings, mobile_digits

logger = logging.getLogger(__name__)
User = get_user_model()

CODE_VALID_FOR = timedelta(minutes=10)
MAX_ATTEMPTS = 5            # wrong guesses allowed per code
RESEND_AFTER = timedelta(seconds=30)
MAX_CODES_PER_HOUR = 5      # per email address, so nobody can flood someone's inbox
SESSION_EMAIL = "login_email"


def profile_for(user):
    return CustomerProfile.objects.get_or_create(user=user)[0]


def details_complete(user):
    profile = profile_for(user)
    return bool(user.first_name and profile.phone and profile.address and profile.city and profile.pincode)


def details_url(next_url):
    """The "complete your details" step, continuing to next_url afterwards."""
    return f"{reverse('catalog:account_details')}?{urlencode({'next': next_url, 'welcome': 1})}"


def clean_mobile(phone, exclude_user=None):
    digits = mobile_digits(phone)
    if len(digits) != 10:
        raise forms.ValidationError("Please enter a valid 10-digit mobile number.")
    taken = CustomerProfile.objects.filter(phone_digits=digits)
    if exclude_user:
        taken = taken.exclude(user=exclude_user)
    if taken.exists():
        raise forms.ValidationError("This mobile number is already used by another account.")
    return phone.strip()


def _hash(email, code):
    return salted_hmac("tejvika.login-code", f"{email}:{code}").hexdigest()


class EmailLoginForm(forms.Form):
    email = forms.EmailField(label="Email address", widget=forms.EmailInput(attrs={"autocomplete": "email", "placeholder": "you@example.com"}))

    def clean_email(self):
        return self.cleaned_data["email"].strip().lower()


class CodeForm(forms.Form):
    code = forms.CharField(label="6-digit code", max_length=6, min_length=6, widget=forms.TextInput(attrs={
        "inputmode": "numeric", "autocomplete": "one-time-code", "pattern": "[0-9]{6}", "autofocus": True}))


def send_login_code(email):
    """Email a new code. Returns an error message for the customer, or None when it was sent."""
    now = timezone.now()
    recent = LoginCode.objects.filter(email=email, created_at__gte=now - timedelta(hours=1))
    if recent.count() >= MAX_CODES_PER_HOUR:
        return "Too many codes requested for this email. Please try again in an hour."
    latest = recent.first()
    if latest and now - latest.created_at < RESEND_AFTER:
        return "A code was just sent – please wait a few seconds before asking for another."
    code = f"{secrets.randbelow(1_000_000):06d}"
    LoginCode.objects.filter(email=email, used=False).update(used=True)  # only the newest code works
    record = LoginCode.objects.create(email=email, code_hash=_hash(email, code))
    company = SiteSettings.load().company_name
    body = (f"Your {company} login code is {code}\n\nIt expires in {CODE_VALID_FOR.seconds // 60} minutes. "
            f"If you didn't try to log in, you can ignore this email.")
    try:
        EmailMessage(f"{code} is your {company} login code", body, settings.DEFAULT_FROM_EMAIL, [email]).send()
    except Exception:
        logger.exception("Could not email a login code to %s", email)
        record.delete()
        return "We couldn't send the code right now. Please try again in a minute, or contact us."
    return None


def check_login_code(email, code):
    """True if code is the latest valid code for email (each code works once, with limited attempts)."""
    record = LoginCode.objects.filter(email=email, used=False, created_at__gte=timezone.now() - CODE_VALID_FOR).first()
    if not record or record.attempts >= MAX_ATTEMPTS:
        return False
    if constant_time_compare(record.code_hash, _hash(email, code)):
        record.used = True
        record.save(update_fields=["used"])
        return True
    record.attempts += 1
    record.save(update_fields=["attempts"])
    return False


def _next_url(request, default):
    url = request.POST.get("next") or request.GET.get("next")
    if url and url_has_allowed_host_and_scheme(url, {request.get_host()}, require_https=request.is_secure()):
        return url
    return default


def login_start(request):
    """Step 1: the customer enters their email and we send a code."""
    if request.user.is_authenticated:
        return redirect(_next_url(request, reverse("catalog:account")))
    next_url = _next_url(request, "")
    form = EmailLoginForm(request.POST or None, initial={"email": request.session.get(SESSION_EMAIL, "")})
    if request.method == "POST" and form.is_valid():
        email = form.cleaned_data["email"]
        error = send_login_code(email)
        if error:
            form.add_error("email", error)
        else:
            request.session[SESSION_EMAIL] = email
            return redirect(f"{reverse('catalog:login_verify')}?{urlencode({'next': next_url})}")
    return render(request, "catalog/login.html", {"form": form, "next": next_url})


def login_verify(request):
    """Step 2: the customer enters the code from their email and is logged in (a new account is made if needed)."""
    email = request.session.get(SESSION_EMAIL)
    next_url = _next_url(request, "")
    if not email:
        return redirect("catalog:login")
    form = CodeForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        if check_login_code(email, form.cleaned_data["code"].strip()):
            user = User.objects.filter(email__iexact=email).order_by("id").first()
            if user is None:
                user = User.objects.create_user(username=email, email=email)  # no password: they log in by code
            if not user.is_active:
                form.add_error("code", "This account has been disabled. Please contact us.")
            else:
                login(request, user, backend="django.contrib.auth.backends.ModelBackend")
                request.session.pop(SESSION_EMAIL, None)
                destination = next_url or reverse("catalog:account")
                if not details_complete(user):
                    messages.success(request, "You're logged in! Please add your details – it's only needed once.")
                    return redirect(details_url(destination))
                messages.success(request, f"Welcome back, {user.first_name}!")
                return redirect(destination)
        else:
            form.add_error("code", "That code is wrong or has expired. Check the latest email, or send a new code.")
    return render(request, "catalog/login_verify.html", {"form": form, "email": email, "next": next_url})


@require_POST
def login_resend(request):
    email = request.session.get(SESSION_EMAIL)
    if not email:
        return redirect("catalog:login")
    error = send_login_code(email)
    if error:
        messages.error(request, error)
    else:
        messages.success(request, f"A new code has been sent to {email}.")
    return redirect(f"{reverse('catalog:login_verify')}?{urlencode({'next': _next_url(request, '')})}")


class ProfileForm(forms.ModelForm):
    name = forms.CharField(label="Full name", max_length=100)

    class Meta:
        model = CustomerProfile
        fields = ["phone", "address", "city", "pincode"]
        labels = {"phone": "Mobile number"}
        widgets = {"address": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["name"].initial = self.instance.user.first_name
        for name in ["address", "city", "pincode"]:
            self.fields[name].required = True
        self.fields["address"].label = "Delivery address"
        self.order_fields(["name", "phone", "address", "city", "pincode"])

    def clean_phone(self):
        return clean_mobile(self.cleaned_data["phone"], exclude_user=self.instance.user)

    def clean_pincode(self):
        pincode = self.cleaned_data["pincode"].strip()
        if not (pincode.isdigit() and len(pincode) == 6):
            raise forms.ValidationError("Please enter a 6-digit pincode.")
        return pincode

    def save(self, commit=True):
        self.instance.user.first_name = self.cleaned_data["name"]
        self.instance.user.save(update_fields=["first_name"])
        return super().save(commit)


@login_required
def account(request):
    """My account → My orders tab."""
    orders = request.user.orders.exclude(payment_status=Order.Payment.PENDING).prefetch_related("items")
    return render(request, "catalog/account.html", {"orders": orders, "tab": "orders"})


@login_required
def account_details(request):
    """My account → Account details tab (also the "complete your details" step after signing up)."""
    form = ProfileForm(request.POST or None, instance=profile_for(request.user))
    next_url = _next_url(request, "")
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Your details have been saved.")
        return redirect(next_url or "catalog:account_details")
    welcome = bool(request.GET.get("welcome") or request.POST.get("welcome"))
    # Details are shown read-only until the customer clicks Edit (or a save needs correcting).
    editing = welcome or request.method == "POST" or "edit" in request.GET
    return render(request, "catalog/account_details.html", {"form": form, "profile": form.instance, "tab": "details",
                                                            "next": next_url, "welcome": welcome, "editing": editing})
