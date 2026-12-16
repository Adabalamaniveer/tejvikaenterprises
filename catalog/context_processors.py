from django.conf import settings

from .accounts import LoginForm, SignupForm
from .cart import Cart
from .favourites import Favourites
from .models import Category, PolicyPage, SiteSettings


def site(request):
    favourites = Favourites(request)
    anonymous = not request.user.is_authenticated
    return {
        # Blank forms for the log in / create account pop-up shown to visitors who aren't logged in.
        "popup_login_form": LoginForm(auto_id="popup_login_%s") if anonymous else None,
        "popup_signup_form": SignupForm(auto_id="popup_signup_%s") if anonymous else None,
        "google_client_id": settings.GOOGLE_CLIENT_ID if anonymous else "",
        "nav_categories": Category.objects.filter(is_active=True),
        "policy_pages": PolicyPage.objects.filter(is_published=True).only("title", "slug"),
        "site": SiteSettings.load(),
        "cart_count": Cart(request).count,
        "favourite_ids": set(favourites.ids),
        "favourites_count": favourites.count,
    }
