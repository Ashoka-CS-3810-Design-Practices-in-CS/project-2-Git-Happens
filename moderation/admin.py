from django.contrib import admin
from .models import Flag


@admin.register(Flag)
class FlagAdmin(admin.ModelAdmin):
    list_display = ["id", "report", "message", "reason", "status", "reporter", "created_at"]
    list_filter = ["status", "reason"]
