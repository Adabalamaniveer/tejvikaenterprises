from django.contrib.auth.views import LogoutView
from django.urls import path
from django.views.generic import RedirectView

from . import accounts, views

app_name = "catalog"

urlpatterns = [
    path("", views.home, name="home"),
    path("products/", views.product_list, name="product_list"),
    path("products/<slug:slug>/", views.product_detail, name="product_detail"),
    path("about/", views.about, name="about"),
    path("contact/", views.contact, name="contact"),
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
    path("account/", accounts.account, name="account"),
    path("account/details/", accounts.account_details, name="account_details"),
    path("account/login/", accounts.login_start, name="login"),
    path("account/login/code/", accounts.login_verify, name="login_verify"),
    path("account/login/resend/", accounts.login_resend, name="login_resend"),
    path("account/signup/", RedirectView.as_view(pattern_name="catalog:login", query_string=True)),
    path("account/logout/", LogoutView.as_view(), name="logout"),
]
