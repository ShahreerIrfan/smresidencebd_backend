import posixpath

from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.http import Http404
from django.urls import include, path, re_path
from django.views.decorators.cache import cache_control
from django.views.static import serve

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/v1/auth/", include("app.accounts.urls")),
    path("api/v1/me/", include("app.accounts.me_urls")),
    path("api/v1/me/", include("app.rentals.urls")),
    path("api/v1/properties/", include("app.properties.urls")),
    path("api/v1/admin/", include("app.adminapi.urls")),
]

@cache_control(public=True, max_age=86400)
def public_photo(request, path):
    """Serve a property photo; refuses anything that resolves outside properties/."""
    clean = posixpath.normpath(path)
    if not clean.startswith("properties/") or clean != path:
        raise Http404
    return serve(request, clean, document_root=settings.MEDIA_ROOT)


if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
else:
    # Production: serve only the public property photos. Other uploads (avatars,
    # anything private) are deliberately not reachable by URL.
    urlpatterns += [
        re_path(r"^media/(?P<path>properties/.+)$", public_photo)
    ]
