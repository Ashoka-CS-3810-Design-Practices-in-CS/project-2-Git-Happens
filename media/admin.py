from django.contrib import admin
from .models import Photo


@admin.register(Photo)
class PhotoAdmin(admin.ModelAdmin):
    list_display = ["id", "report", "content_type", "size_bytes", "uploaded_at"]
    list_filter = ["content_type"]
