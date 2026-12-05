"""Report pages (R3) connected to the report rules (R4), plus photos (F1-F3),
the handover panel (L3), reopening (L1) and the browse list (R6)."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from . import services
from .filters import FilterForm, search
from .forms import ReportForm
from matching.services import suggestions_for
from media import services as photos
from recovery.services import panel_for

from .visibility import can_see_photos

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
        "photos": report.photos.all() if can_see_photos(user, report) else [],
        "handover": panel_for(user, report),
        "can_reopen": services.can_reopen(user, report),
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


PHOTO_RETRY = "Please choose your photos again (browsers can't keep them after an error)."


@login_required
def report_create(request):
    form = ReportForm(request.POST or None, request.FILES or None,
                      initial={"report_type": request.GET.get("type", "LOST")})
    if request.method == "POST" and form.is_valid():
        try:
            # The report and its photos are saved together: if a photo is
            # wrong (ER1) or the upload fails (ER2), nothing is saved.
            with transaction.atomic():
                report = services.create_report(request.user, form.cleaned_data)
                photos.add_photos(request.user, report, form.cleaned_data.get("photos"))
        except (services.ReportError, photos.PhotoError) as e:
            had_photos = bool(form.cleaned_data.get("photos"))
            form.add_error("photos" if isinstance(e, photos.PhotoError) else None, e.message)
            if had_photos:
                messages.info(request, PHOTO_RETRY)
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
    form = ReportForm(request.POST or None, request.FILES or None, instance=report, editing=True)
    if request.method == "POST" and form.is_valid():
        try:
            with transaction.atomic():
                services.edit_report(request.user, report, form.cleaned_data)
                photos.add_photos(request.user, report, form.cleaned_data.get("photos"))
        except (services.ReportError, photos.PhotoError) as e:
            had_photos = bool(form.cleaned_data.get("photos"))
            form.add_error("photos" if isinstance(e, photos.PhotoError) else None, e.message)
            if had_photos:
                messages.info(request, PHOTO_RETRY)
        else:
            messages.success(request, "Your changes are saved.")
            return redirect("reports:detail", pk=pk)
    return render(request, "reports/report_form.html",
                  {"form": form, "editing": True, "report": report,
                   "existing_photos": report.photos.all()})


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
    report = _get_visible(request, pk)
    try:
        report = services.mark_recovered(request.user, report)
    except services.ReportError as e:
        messages.error(request, e.message)
    else:
        if report.status == Report.Status.RECOVERED:
            messages.success(request, "Great, the item is marked as recovered.")
        else:
            messages.success(request, "Thanks! We've asked the finder to confirm the handover too.")
    return redirect("reports:detail", pk=pk)


@login_required
@require_POST
def report_reopen(request, pk):
    return _action(request, pk, services.reopen_report,
                   "Your report is open again and back on the map.")


@login_required
def browse(request):
    """All reports still in play, with filters (R6, FR5)."""
    form = FilterForm(request.GET or None)
    results = search(request.user, **form.filters())
    page = Paginator(results, 20).get_page(request.GET.get("page"))
    query = request.GET.copy()
    query.pop("page", None)
    return render(request, "reports/browse.html", {
        "form": form, "page": page, "query": query.urlencode(),
        "filtered": any(v for k, v in request.GET.items() if k != "page"),
    })
