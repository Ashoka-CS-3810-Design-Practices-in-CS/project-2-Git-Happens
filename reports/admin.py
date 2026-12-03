# reports/admin.py
from django.contrib import admin
from .models import Category, Report, ReportStatusHistory

admin.site.register(Category)

@admin.register(Report)
class ReportAdmin(admin.ModelAdmin):
    list_display = ["title", "report_type", "status", "category", "owner", "created_at"]
    list_filter = ["report_type", "status", "category"]


@admin.register(ReportStatusHistory)
class ReportStatusHistoryAdmin(admin.ModelAdmin):
    list_display = ["report", "from_status", "to_status", "changed_by", "changed_at"]
    list_filter = ["to_status"]
