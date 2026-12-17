"""Customer accounts: log in with email or mobile number + password, or create an account, and the My account tabs.

A new customer (or one without delivery details) completes "Account details" before carrying on to wherever
they were going (e.g. checkout). Staff log in to /admin/ with their username and password as before.
"""
import json
import logging
import urllib.error
import urllib.parse
import urllib.request

from django import forms
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import authenticate, get_user_model, login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import PasswordResetForm
from django.contrib.auth.password_validation import validate_password
from django.core.mail import EmailMessage
from django.db.models import Q
from django.template.loader import render_to_string
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme, urlencode

from .models import CustomerProfile, Order, SentMessage, mobile_digits

User = get_user_model()
logger = logging.getLogger(__name__)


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


class LoginForm(forms.Form):
    username = forms.CharField(label="Email or mobile number", max_length=254, widget=forms.TextInput(attrs={"autocomplete": "username"}))
    password = forms.CharField(label="Password", strip=False, widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}))

    def __init__(self, request=None, *args, **kwargs):
        self.request, self.user = request, None
        super().__init__(*args, **kwargs)

    def clean(self):
        username, password = self.cleaned_data.get("username"), self.cleaned_data.get("password")
        if username and password:
            self.user = authenticate(self.request, username=username.strip(), password=password)
            if self.user is None:
                raise forms.ValidationError("Wrong email / mobile number or password. Please try again.")
        return self.cleaned_data


class SignupForm(forms.Form):
    name = forms.CharField(label="Full name", max_length=100, widget=forms.TextInput(attrs={"autocomplete": "name"}))
    phone = forms.CharField(label="Mobile number", max_length=20, widget=forms.TextInput(attrs={"autocomplete": "tel", "inputmode": "tel"}))
    email = forms.EmailField(label="Email address", widget=forms.EmailInput(attrs={"autocomplete": "email"}))
    password1 = forms.CharField(label="Password", strip=False, widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
                                help_text="At least 8 characters; not just numbers.")
    password2 = forms.CharField(label="Confirm password", strip=False, widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}))

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exists() or User.objects.filter(username__iexact=email).exists():
            raise forms.ValidationError("An account with this email already exists – please log in instead.")
        return email

    def clean_phone(self):
        return clean_mobile(self.cleaned_data["phone"])

    def clean(self):
        data = super().clean()
        password1, password2 = data.get("password1"), data.get("password2")
        if password1 and password2 and password1 != password2:
            self.add_error("password2", "The two passwords don't match.")
        elif password1:
            try:
                validate_password(password1, User(username=data.get("email", ""), email=data.get("email", ""), first_name=data.get("name", "")))
            except forms.ValidationError as error:
                self.add_error("password1", error)
        return data

    def save(self):
        data = self.cleaned_data
        user = User.objects.create_user(username=data["email"], email=data["email"], password=data["password1"], first_name=data["name"])
        CustomerProfile.objects.create(user=user, phone=data["phone"])
        return user


def _next_url(request, default):
    url = request.POST.get("next") or request.GET.get("next")
    if url and url_has_allowed_host_and_scheme(url, {request.get_host()}, require_https=request.is_secure()):
        return url
    return default


def _logged_in(request, user, next_url, greeting):
    login(request, user, backend="catalog.auth_backends.EmailOrMobileBackend")
    destination = next_url or reverse("catalog:account")
    if not details_complete(user):
        messages.success(request, f"{greeting} Please add your delivery details – it's only needed once.")
        return redirect(details_url(destination))
    messages.success(request, greeting)
    return redirect(destination)


def login_view(request):
    if request.user.is_authenticated:
        return redirect(_next_url(request, reverse("catalog:account")))
    next_url = _next_url(request, "")
    form = LoginForm(request, request.POST or None)
    if request.method == "POST" and form.is_valid():
        return _logged_in(request, form.user, next_url, f"Welcome back, {form.user.first_name or 'there'}!")
    return render(request, "catalog/login.html", {"form": form, "next": next_url})


def signup(request):
    if request.user.is_authenticated:
        return redirect(_next_url(request, reverse("catalog:account")))
    next_url = _next_url(request, "")
    form = SignupForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        return _logged_in(request, form.save(), next_url, "Your account has been created!")
    return render(request, "catalog/signup.html", {"form": form, "next": next_url})


class LoggedPasswordResetForm(PasswordResetForm):
    """Forgot password, with every attempt listed in the admin's Sent messages (the page never says if the email exists)."""

    def get_users(self, email):
        email = email.strip()
        users = list(User.objects.filter(Q(email__iexact=email) | Q(email="", username__iexact=email), is_active=True))
        for user in users:
            if not user.email:  # older accounts kept the email only as their username – save it so the link can be sent
                user.email = user.username
                user.save(update_fields=["email"])
        # Unlike Django's default, accounts created with Google (no password yet) can set one this way too.
        return [user for user in users if not user.is_staff or user.has_usable_password()]

    def save(self, *args, **kwargs):
        if not self.get_users(self.cleaned_data["email"]):
            SentMessage.objects.create(channel="Email", recipient=self.cleaned_data["email"], content="Password reset link",
                                       ok=False, error="Not sent – no customer account uses this email address.")
        return super().save(*args, **kwargs)

    def send_mail(self, subject_template_name, email_template_name, context, from_email, to_email, html_email_template_name=None):
        # Sent here rather than by Django, which hides failures – so a Brevo error shows up in Sent messages.
        subject = "".join(render_to_string(subject_template_name, context).splitlines())
        message = EmailMessage(subject, render_to_string(email_template_name, context), from_email, [to_email])
        try:
            message.send()
        except Exception as error:
            logger.exception("Password reset email to %s failed", to_email)
            SentMessage.objects.create(channel="Email", recipient=to_email, content=subject, ok=False, error=str(error))
        else:
            SentMessage.objects.create(channel="Email", recipient=to_email, content=subject, ok=True)


def verify_google_credential(credential):
    """Checks a "Sign in with Google" ID token with Google and returns its details, or None if it isn't valid for us."""
    try:
        url = "https://oauth2.googleapis.com/tokeninfo?" + urllib.parse.urlencode({"id_token": credential})
        with urllib.request.urlopen(url, timeout=10) as response:  # Google rejects expired or forged tokens
            info = json.load(response)
    except (urllib.error.URLError, ValueError) as error:
        logger.warning("Google sign-in token rejected: %s", error)
        return None
    if (info.get("aud") != settings.GOOGLE_CLIENT_ID or info.get("iss") not in ("accounts.google.com", "https://accounts.google.com")
            or info.get("email_verified") not in ("true", True) or not info.get("email")):
        logger.warning("Google sign-in token not for this site or email not verified")
        return None
    return info


def google_login(request):
    """Sign in with Google: logs in the account with that Google email, or creates one (then asks for phone and address)."""
    login_page = reverse("catalog:login")
    if request.method != "POST" or not settings.GOOGLE_CLIENT_ID:
        return redirect(login_page)
    next_url = _next_url(request, "")
    info = verify_google_credential(request.POST.get("credential", ""))
    if not info:
        messages.error(request, "Google sign-in didn't work. Please try again, or log in with your password.")
        return redirect(login_page)
    email = info["email"].strip().lower()
    user = User.objects.filter(email__iexact=email).first() or User.objects.filter(username__iexact=email).first()
    if user and (user.is_staff or not user.is_active):
        # Staff accounts can open the admin, so they keep using their password only.
        messages.error(request, "Please log in to this account with your password.")
        return redirect(login_page)
    if user:
        return _logged_in(request, user, next_url, f"Welcome back, {user.first_name or 'there'}!")
    user = User.objects.create_user(username=email, email=email, first_name=info.get("name", "")[:100])  # no password
    CustomerProfile.objects.create(user=user)
    return _logged_in(request, user, next_url, "Your account has been created with Google!")


class ProfileForm(forms.ModelForm):
    name = forms.CharField(label="Full name", max_length=100, widget=forms.TextInput(attrs={"autocomplete": "name"}))

    class Meta:
        model = CustomerProfile
        fields = ["phone", "address", "city", "pincode"]
        labels = {"phone": "Mobile number"}
        widgets = {"phone": forms.TextInput(attrs={"autocomplete": "tel", "inputmode": "tel"}),
                   "address": forms.Textarea(attrs={"rows": 3, "autocomplete": "street-address"}),
                   "city": forms.TextInput(attrs={"autocomplete": "address-level2"}),
                   "pincode": forms.TextInput(attrs={"autocomplete": "postal-code", "inputmode": "numeric"})}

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
