from django.contrib import admin
from .models import MatchSuggestion


@admin.register(MatchSuggestion)
class MatchSuggestionAdmin(admin.ModelAdmin):
    list_display = ["lost_report", "found_report", "score", "source", "status", "created_at"]
    list_filter = ["status", "source"]
