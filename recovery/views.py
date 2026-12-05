"""Handover buttons on the report page (L3): "I got it back", "I handed it
over" and "Cancel the handover"."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.http import require_POST

from reports.models import Report

from . import services


def _do(request, report_id, action, done, waiting):
    get_object_or_404(Report, pk=report_id)
    try:
        finished = action()
    except services.RecoveryError as e:
        messages.error(request, e.message)
    else:
        messages.success(request, done if finished else waiting)
    return redirect("reports:detail", pk=report_id)


@login_required
@require_POST
def owner_confirms(request, report_id):
    return _do(request, report_id, lambda: services.owner_confirms(request.user, report_id),
               "Great, the item is marked as recovered. The chat is now read-only.",
               "Thanks! We've asked the finder to confirm the handover too.")


@login_required
@require_POST
def finder_confirms(request, report_id):
    return _do(request, report_id,
               lambda: services.finder_confirms(request.user, report_id,
                                                request.POST.get("handover_place", "")),
               "Thanks for handing it back! Both reports are now marked recovered.",
               "Thanks! We've asked the owner to confirm they got it back.")


@login_required
@require_POST
def cancel(request, report_id):
    get_object_or_404(Report, pk=report_id)
    try:
        services.cancel(request.user, report_id)
    except services.RecoveryError as e:
        messages.error(request, e.message)
    else:
        messages.success(request, "The handover is cancelled. Both reports are open again.")
    return redirect("reports:detail", pk=report_id)
