from django.urls import path

from . import views

app_name = "recovery"

urlpatterns = [
    path("<int:report_id>/got-it-back/", views.owner_confirms, name="owner_confirms"),
    path("<int:report_id>/handed-over/", views.finder_confirms, name="finder_confirms"),
    path("<int:report_id>/cancel/", views.cancel, name="cancel"),
]
