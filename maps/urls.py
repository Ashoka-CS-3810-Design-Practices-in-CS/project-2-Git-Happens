from django.urls import path

from . import views

app_name = "maps"

urlpatterns = [
    path("", views.campus_map, name="map"),
    path("reports.json", views.reports_json, name="reports_json"),
    path("campus.json", views.campus_json, name="campus_json"),
]
