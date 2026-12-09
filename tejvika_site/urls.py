from django.conf import settings
from django.contrib import admin
from django.http import HttpResponse, HttpResponsePermanentRedirect
from django.templatetags.static import static
from django.urls import include, path, re_path
from django.views.static import serve

urlpatterns = [
    # Lightweight ping target for uptime monitors; deliberately doesn't touch the database,
    # so keeping the web service awake doesn't keep the (separately billed) database awake.
    path("healthz/", lambda request: HttpResponse("ok", content_type="text/plain")),
    # Browsers and Google ask for /favicon.ico directly, whatever the page says.
    path("favicon.ico", lambda request: HttpResponsePermanentRedirect(static("img/favicon.ico"))),
    path("admin/", admin.site.urls),
    path("", include("catalog.urls")),
]

# Uploaded product photos. Served by Django itself (there is no separate web server on Render);
# fine for a small catalogue.
urlpatterns += [
    re_path(rf"^{settings.MEDIA_URL.lstrip('/')}(?P<path>.*)$", serve, {"document_root": settings.MEDIA_ROOT}),
]
