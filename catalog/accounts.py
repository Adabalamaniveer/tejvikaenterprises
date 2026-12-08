"""Customer accounts: sign up, log in (email or mobile), log out and the "My account" page."""
from django import forms
from django.contrib import messages
from django.contrib.auth import get_user_model, login, password_validation
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.views import LoginView
from django.db import transaction
from django.shortcuts import redirect, render
from django.utils.http import url_has_allowed_host_and_scheme

from .models import CustomerProfile, mobile_digits

User = get_user_model()


def profile_for(user):
    return CustomerProfile.objects.get_or_create(user=user)[0]


def clean_mobile(phone, exclude_user=None):
    digits = mobile_digits(phone)
    if len(digits) != 10:
        raise forms.ValidationError("Please enter a valid 10-digit mobile number.")
    taken = CustomerProfile.objects.filter(phone_digits=digits)
    if exclude_user:
        taken = taken.exclude(user=exclude_user)
    if taken.exists():
        raise forms.ValidationError("An account with this mobile number already exists – please log in.")
    return phone.strip()


class LoginForm(AuthenticationForm):
    username = forms.CharField(label="Email or mobile number", max_length=254,
                               widget=forms.TextInput(attrs={"autofocus": True, "autocomplete": "username"}))
    error_messages = {
        **AuthenticationForm.error_messages,
        "invalid_login": "Incorrect email/mobile number or password. Please try again.",
    }


class SignupForm(forms.Form):
    name = forms.CharField(label="Full name", max_length=100)
    email = forms.EmailField()
    phone = forms.CharField(label="Mobile number", max_length=20)
    password1 = forms.CharField(label="Password", strip=False, widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
                                help_text="At least 8 characters, not too common and not only numbers.")
    password2 = forms.CharField(label="Confirm password", strip=False, widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}))

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exists() or User.objects.filter(username__iexact=email).exists():
            raise forms.ValidationError("An account with this email already exists – please log in.")
        return email

    def clean_phone(self):
        return clean_mobile(self.cleaned_data["phone"])

    def clean(self):
        cleaned = super().clean()
        p1, p2 = cleaned.get("password1"), cleaned.get("password2")
        if p1 and p2 and p1 != p2:
            self.add_error("password2", "The two passwords don't match.")
        elif p1:
            user = User(username=cleaned.get("email", ""), email=cleaned.get("email", ""), first_name=cleaned.get("name", ""))
            try:
                password_validation.validate_password(p1, user)
            except forms.ValidationError as error:
                self.add_error("password1", error)
        return cleaned

    @transaction.atomic
    def save(self):
        data = self.cleaned_data
        user = User.objects.create_user(username=data["email"], email=data["email"], password=data["password1"], first_name=data["name"])
        CustomerProfile.objects.create(user=user, phone=data["phone"])
        return user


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
        self.order_fields(["name", "phone", "address", "city", "pincode"])

    def clean_phone(self):
        return clean_mobile(self.cleaned_data["phone"], exclude_user=self.instance.user)

    def save(self, commit=True):
        self.instance.user.first_name = self.cleaned_data["name"]
        self.instance.user.save(update_fields=["first_name"])
        return super().save(commit)


def _next_url(request, default):
    url = request.POST.get("next") or request.GET.get("next")
    if url and url_has_allowed_host_and_scheme(url, {request.get_host()}, require_https=request.is_secure()):
        return url
    return default


class CustomerLoginView(LoginView):
    template_name = "catalog/login.html"
    authentication_form = LoginForm
    redirect_authenticated_user = True


def signup(request):
    if request.user.is_authenticated:
        return redirect("catalog:account")
    form = SignupForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        login(request, user, backend="catalog.auth_backends.EmailOrPhoneBackend")
        messages.success(request, f"Welcome to Tejvika, {user.first_name}! Your account is ready.")
        return redirect(_next_url(request, "catalog:account"))
    return render(request, "catalog/signup.html", {"form": form, "next": _next_url(request, "")})


@login_required
def account(request):
    form = ProfileForm(request.POST or None, instance=profile_for(request.user))
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Your details have been saved.")
        return redirect("catalog:account")
    orders = request.user.orders.prefetch_related("items")
    return render(request, "catalog/account.html", {"form": form, "orders": orders})
