from django.urls import path

from . import views

app_name = "matching"

urlpatterns = [
    path("report/<int:report_id>/", views.possible_matches, name="possible"),
    path("<int:match_id>/accept/", views.accept, name="accept"),
    path("<int:match_id>/reject/", views.reject, name="reject"),
    path("this-may-be-yours/<int:report_id>/", views.flag_match, name="flag"),
]
