"""Report pages (R3) connected to the report rules (R4)."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from . import services
from .forms import ReportForm
from matching.services import suggestions_for

from .models import Report


def _get_visible(request, pk):
    report = get_object_or_404(
        Report.objects.select_related("owner", "category", "landmark"), pk=pk)
    if not services.can_view(request.user, report):
        raise Http404
    return report


def _chat_links(user, report):
    """The owner's chats about this report, named by the other person (clear link text, U3)."""
    if not services.is_owner(user, report):
        return []
    from messaging.services import display_name, other_person
    links = []
    for chat in report.conversations.prefetch_related("memberships__user"):
        other = other_person(user, chat)
        links.append({"pk": chat.pk, "name": display_name(other) if other else "someone"})
    return links


@login_required
def my_reports(request):
    reports = (Report.objects.filter(owner=request.user)
               .select_related("category", "landmark"))
    status = request.GET.get("show", "active")
    if status == "active":
        reports = reports.filter(status__in=services.ACTIVE)
    elif status == "finished":
        reports = reports.filter(status__in=services.FINISHED)
    return render(request, "reports/my_reports.html",
                  {"reports": reports, "show": status})


@login_required
def report_detail(request, pk):
    report = _get_visible(request, pk)
    user = request.user
    context = {
        "report": report,
        "location": services.visible_location(user, report),
        "is_owner": services.is_owner(user, report),
        "can_edit": services.can_edit(user, report),
        "can_close": services.can_close(user, report),
        "can_mark_recovered": services.can_mark_recovered(user, report),
        "photos": report.photos.all(),
        "can_contact": (not services.is_owner(user, report)
                        and report.status in services.ACTIVE),
        "chats": _chat_links(user, report),
        "match_count": len(suggestions_for(report)) if services.is_owner(user, report) else 0,
        "can_flag_match": (not services.is_owner(user, report)
                           and report.report_type == Report.Type.LOST
                           and report.status in services.EDITABLE),
        "history": report.status_history.all() if services.is_owner(user, report) else [],
    }
    return render(request, "reports/report_detail.html", context)


@login_required
def report_create(request):
    form = ReportForm(request.POST or None,
                      initial={"report_type": request.GET.get("type", "LOST")})
    if request.method == "POST" and form.is_valid():
        try:
            report = services.create_report(request.user, form.cleaned_data)
        except services.ReportError as e:
            form.add_error(None, e.message)
        else:
            messages.success(request, "Your report is posted.")
            return redirect("reports:detail", pk=report.pk)
    return render(request, "reports/report_form.html", {"form": form, "editing": False})


@login_required
def report_edit(request, pk):
    report = _get_visible(request, pk)
    if not services.can_edit(request.user, report):
        messages.error(request, "You can't edit this report.")
        return redirect("reports:detail", pk=pk)
    form = ReportForm(request.POST or None, instance=report, editing=True)
    if request.method == "POST" and form.is_valid():
        try:
            services.edit_report(request.user, report, form.cleaned_data)
        except services.ReportError as e:
            form.add_error(None, e.message)
        else:
            messages.success(request, "Your changes are saved.")
            return redirect("reports:detail", pk=pk)
    return render(request, "reports/report_form.html",
                  {"form": form, "editing": True, "report": report})


def _action(request, pk, action, done_message):
    report = _get_visible(request, pk)
    try:
        action(request.user, report)
    except services.ReportError as e:
        messages.error(request, e.message)
    else:
        messages.success(request, done_message)
    return redirect("reports:detail", pk=pk)


@login_required
@require_POST
def report_close(request, pk):
    return _action(request, pk, services.close_report, "The report is closed.")


@login_required
@require_POST
def report_mark_recovered(request, pk):
    return _action(request, pk, services.mark_recovered,
                   "Great, the item is marked as recovered.")
