from django.contrib import admin
from .models import CampusBoundary, Landmark, PathPoint


@admin.register(Landmark)
class LandmarkAdmin(admin.ModelAdmin):
    list_display = ["name", "kind", "latitude", "longitude"]
    list_filter = ["kind"]
    search_fields = ["name"]


@admin.register(PathPoint)
class PathPointAdmin(admin.ModelAdmin):
    list_display = ["report", "position", "landmark", "latitude", "longitude", "visited_at"]
    list_filter = ["landmark"]


admin.site.register(CampusBoundary)
