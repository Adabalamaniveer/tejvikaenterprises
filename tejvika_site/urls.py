from django.conf import settings
from django.contrib import admin
from django.contrib.sitemaps.views import sitemap
from django.http import HttpResponse, HttpResponsePermanentRedirect
from django.templatetags.static import static
from django.urls import include, path, re_path
from django.views.static import serve

from catalog.sitemaps import SITEMAPS

urlpatterns = [
    # Lightweight ping target for uptime monitors; deliberately doesn't touch the database,
    # so keeping the web service awake doesn't keep the (separately billed) database awake.
    path("healthz/", lambda request: HttpResponse("ok", content_type="text/plain")),
    # Browsers and Google ask for /favicon.ico directly, whatever the page says.
    path("favicon.ico", lambda request: HttpResponsePermanentRedirect(static("img/favicon.ico"))),
    # For search engines: the list of pages to index, and which parts of the site to leave out.
    path("sitemap.xml", sitemap, {"sitemaps": SITEMAPS}, name="django.contrib.sitemaps.views.sitemap"),
    path("robots.txt", lambda request: HttpResponse(
        "User-agent: *\n"
        "Disallow: /admin/\nDisallow: /account/\nDisallow: /cart/\nDisallow: /checkout/\n"
        "Disallow: /favourites/\nDisallow: /pay/\nDisallow: /order-placed/\n\n"
        f"Sitemap: https://{request.get_host()}/sitemap.xml\n", content_type="text/plain")),
    path("admin/", admin.site.urls),
    path("", include("catalog.urls")),
]

# Uploaded product photos. Served by Django itself (there is no separate web server on Render);
# fine for a small catalogue.
urlpatterns += [
    re_path(rf"^{settings.MEDIA_URL.lstrip('/')}(?P<path>.*)$", serve, {"document_root": settings.MEDIA_ROOT}),
]
