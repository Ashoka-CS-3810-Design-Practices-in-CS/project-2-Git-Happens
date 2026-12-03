from django.urls import path

from . import views

app_name = "moderation"

urlpatterns = [
    path("", views.queue, name="queue"),
    path("<int:flag_id>/decide/", views.decide, name="decide"),
    path("flag/report/<int:report_id>/", views.flag_report, name="flag_report"),
    path("flag/chat/<int:chat_id>/", views.flag_chat_message, name="flag_chat"),
]
