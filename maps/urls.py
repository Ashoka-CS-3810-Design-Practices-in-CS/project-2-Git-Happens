from django.urls import path

from . import views

app_name = "maps"

urlpatterns = [
    path("", views.campus_map, name="map"),
    path("reports.json", views.reports_json, name="reports_json"),
    path("campus.json", views.campus_json, name="campus_json"),
    # Visited path of a lost report (P2, P3)
    path("path/<int:report_id>/", views.path_editor, name="path_editor"),
    path("path/<int:report_id>/points.json", views.path_json, name="path_json"),
    path("path/<int:report_id>/add/", views.path_add, name="path_add"),
    path("path/<int:report_id>/<int:point_id>/move/", views.path_move, name="path_move"),
    path("path/<int:report_id>/<int:point_id>/remove/", views.path_remove, name="path_remove"),
    path("path/<int:report_id>/reorder/", views.path_reorder, name="path_reorder"),
]
