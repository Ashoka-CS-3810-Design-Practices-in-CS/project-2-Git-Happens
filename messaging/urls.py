from django.urls import path

from . import views

app_name = "messaging"

urlpatterns = [
    path("", views.inbox, name="inbox"),
    path("<int:chat_id>/", views.chat_page, name="chat"),
    path("<int:chat_id>/messages.json", views.new_messages, name="new_messages"),
    path("<int:chat_id>/send/", views.send_message, name="send"),
    path("start/<int:report_id>/", views.start, name="start"),
]
