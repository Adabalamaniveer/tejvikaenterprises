from .cart import Cart
from .favourites import Favourites
from .models import Category, SiteSettings


def site(request):
    favourites = Favourites(request)
    return {
        "nav_categories": Category.objects.filter(is_active=True),
        "site": SiteSettings.load(),
        "cart_count": Cart(request).count,
        "favourite_ids": set(favourites.ids),
        "favourites_count": favourites.count,
    }
