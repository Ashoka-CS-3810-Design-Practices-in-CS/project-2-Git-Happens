from django.urls import path

from . import views

app_name = "media"

urlpatterns = [
    path("<int:pk>/", views.view_photo, name="view"),
    path("<int:pk>/remove/", views.remove_photo, name="remove"),
]
