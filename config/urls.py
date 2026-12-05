from django.contrib import admin
from django.urls import include, path

from accounts.views import home

urlpatterns = [
    path("", home, name="home"),
    path("accounts/", include("accounts.urls")),
    path("reports/", include("reports.urls")),
    path("map/", include("maps.urls")),
    path("matches/", include("matching.urls")),
    path("chats/", include("messaging.urls")),
    path("moderation/", include("moderation.urls")),
    path("recovery/", include("recovery.urls")),
    path("photos/", include("media.urls")),
    path("admin/", admin.site.urls),
]

# U2: our own error pages instead of Django's plain ones
handler400 = "config.errors.bad_request"
handler403 = "config.errors.forbidden"
handler404 = "config.errors.not_found"
handler500 = "config.errors.server_error"
