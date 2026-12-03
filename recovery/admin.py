from django.contrib import admin
from .models import RecoveryRecord


@admin.register(RecoveryRecord)
class RecoveryRecordAdmin(admin.ModelAdmin):
    list_display = ["lost_report", "found_report", "owner_confirmed_at",
                    "finder_confirmed_at", "created_at"]
