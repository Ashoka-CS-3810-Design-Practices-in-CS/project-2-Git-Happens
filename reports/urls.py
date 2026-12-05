from django.urls import path

from . import views

app_name = "reports"

urlpatterns = [
    path("", views.my_reports, name="mine"),
    path("new/", views.report_create, name="create"),
    path("browse/", views.browse, name="browse"),
    path("<int:pk>/", views.report_detail, name="detail"),
    path("<int:pk>/edit/", views.report_edit, name="edit"),
    path("<int:pk>/close/", views.report_close, name="close"),
    path("<int:pk>/recovered/", views.report_mark_recovered, name="mark_recovered"),
    path("<int:pk>/reopen/", views.report_reopen, name="reopen"),
]
