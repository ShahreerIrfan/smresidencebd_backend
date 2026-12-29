from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/v1/auth/", include("app.accounts.urls")),
    path("api/v1/me/", include("app.accounts.me_urls")),
    path("api/v1/me/", include("app.rentals.urls")),
    path("api/v1/properties/", include("app.properties.urls")),
    path("api/v1/admin/", include("app.adminapi.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
