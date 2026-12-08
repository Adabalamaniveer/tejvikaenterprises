from .accounts import EmailLoginForm
from .cart import Cart
from .favourites import Favourites
from .models import Category, SiteSettings


def site(request):
    favourites = Favourites(request)
    anonymous = not request.user.is_authenticated
    return {
        # Blank form for the login pop-up shown to visitors who aren't logged in.
        "popup_login_form": EmailLoginForm(auto_id="popup_%s") if anonymous else None,
        "nav_categories": Category.objects.filter(is_active=True),
        "site": SiteSettings.load(),
        "cart_count": Cart(request).count,
        "favourite_ids": set(favourites.ids),
        "favourites_count": favourites.count,
    }
