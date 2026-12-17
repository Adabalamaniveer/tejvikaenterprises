from django.contrib.auth import views as auth_views
from django.contrib.auth.views import LogoutView
from django.urls import path, reverse_lazy

from . import accounts, views

app_name = "catalog"

urlpatterns = [
    path("", views.home, name="home"),
    path("products/", views.product_list, name="product_list"),
    path("category/<slug:slug>/", views.product_list, name="category"),
    path("products/<slug:slug>/", views.product_detail, name="product_detail"),
    path("about/", views.about, name="about"),
    path("contact/", views.contact, name="contact"),
    path("policies/<slug:slug>/", views.policy, name="policy"),
    path("cart/", views.cart_detail, name="cart"),
    path("cart/add/<int:product_id>/", views.cart_add, name="cart_add"),
    path("cart/update/<int:product_id>/", views.cart_update, name="cart_update"),
    path("cart/remove/<int:product_id>/", views.cart_remove, name="cart_remove"),
    path("favourites/", views.favourites, name="favourites"),
    path("favourites/toggle/<int:product_id>/", views.favourite_toggle, name="favourite_toggle"),
    path("checkout/", views.checkout, name="checkout"),
    path("checkout/pay/", views.payment, name="payment"),
    path("checkout/pay/done/", views.payment_done, name="payment_done"),
    path("checkout/pay/cod/", views.payment_cod, name="payment_cod"),
    path("payments/razorpay/webhook/", views.razorpay_webhook, name="razorpay_webhook"),
    path("order-placed/", views.order_success, name="order_success"),
    path("pay/<str:token>/", views.upi_pay, name="upi_pay"),
    path("pay/<str:token>/qr.png", views.upi_qr, name="upi_qr"),
    path("pay/<str:token>/tap/", views.upi_app_tap, name="upi_app_tap"),
    path("account/", accounts.account, name="account"),
    path("account/details/", accounts.account_details, name="account_details"),
    path("account/login/", accounts.login_view, name="login"),
    path("account/signup/", accounts.signup, name="signup"),
    path("account/logout/", LogoutView.as_view(), name="logout"),
    path("account/google/", accounts.google_login, name="google_login"),
    # Forgot password: email a link to set a new password (Django's built-in, secure reset links).
    path("account/password-reset/", auth_views.PasswordResetView.as_view(
        template_name="catalog/password_reset.html", form_class=accounts.LoggedPasswordResetForm, email_template_name="catalog/emails/password_reset.txt",
        subject_template_name="catalog/emails/password_reset_subject.txt",
        success_url=reverse_lazy("catalog:password_reset_done")), name="password_reset"),
    path("account/password-reset/sent/", auth_views.PasswordResetDoneView.as_view(
        template_name="catalog/password_reset_done.html"), name="password_reset_done"),
    path("account/password-reset/<uidb64>/<token>/", auth_views.PasswordResetConfirmView.as_view(
        template_name="catalog/password_reset_confirm.html", post_reset_login=True,
        post_reset_login_backend="catalog.auth_backends.EmailOrMobileBackend",
        success_url=reverse_lazy("catalog:password_reset_complete")), name="password_reset_confirm"),
    path("account/password-reset/done/", auth_views.PasswordResetCompleteView.as_view(
        template_name="catalog/password_reset_complete.html"), name="password_reset_complete"),
]
