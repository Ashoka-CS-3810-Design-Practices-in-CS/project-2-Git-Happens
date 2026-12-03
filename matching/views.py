"""Possible matches page (X5): score, reasons, tick and cross, and the
"This may be your item" button."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from reports.models import Report
from reports.services import can_view, is_owner

from . import services
from .forms import FlagMatchForm
from .models import MatchSuggestion


@login_required
def possible_matches(request, report_id):
    report = get_object_or_404(Report.objects.select_related("category"), pk=report_id)
    if not is_owner(request.user, report):
        raise Http404
    items = []
    for m in services.suggestions_for(report):
        other = m.found_report if report.report_type == Report.Type.LOST else m.lost_report
        items.append({"match": m, "other": other, "percent": round(float(m.score) * 100),
                      "can_review": services.can_review(request.user, m)})
    return render(request, "matching/possible_matches.html", {
        "report": report, "items": items, "accepted": services.accepted_for(report),
    })


def _answer(request, match_id, action, done):
    match = get_object_or_404(MatchSuggestion, pk=match_id)
    report_id = match.lost_report_id
    try:
        action(request.user, match_id)
    except services.MatchError as e:
        messages.error(request, e.message)
        return redirect("matching:possible", report_id=report_id)
    messages.success(request, done)
    return redirect("matching:possible", report_id=report_id)


@login_required
@require_POST
def accept(request, match_id):
    return _answer(request, match_id, services.accept,
                   "Match accepted. You can now message the finder to arrange the handover.")


@login_required
@require_POST
def reject(request, match_id):
    return _answer(request, match_id, services.reject,
                   "Got it. We won't show you that one again.")


@login_required
def flag_match(request, report_id):
    lost = get_object_or_404(Report, pk=report_id, report_type=Report.Type.LOST)
    if not can_view(request.user, lost) or is_owner(request.user, lost):
        raise Http404
    mine = services.open_found_reports(request.user)
    form = FlagMatchForm(request.POST or None, reports=mine)
    if request.method == "POST" and form.is_valid():
        try:
            services.flag_as_possible_match(request.user, lost.pk,
                                            form.cleaned_data["found_report"].pk)
        except services.MatchError as e:
            messages.error(request, e.message)
        else:
            messages.success(request, "Thanks! The owner will see your found report as a possible match.")
        return redirect("reports:detail", pk=lost.pk)
    return render(request, "matching/flag_match.html", {"lost": lost, "form": form, "mine": mine})
