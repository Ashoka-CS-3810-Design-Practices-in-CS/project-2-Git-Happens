"""Photo viewing (F2).

Pages never link to a file in storage. Every photo is sent by this view,
which checks on every request that the person is logged in and allowed to
see the report. So a copied photo address opens nothing in a logged-out or
incognito window: it goes to the log-in page instead. Browsers are told not
to keep a copy (no-store), so the photo isn't left in the cache either.
"""
import logging

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from . import services
from .models import Photo
from .storage import StorageFailed, get_storage

log = logging.getLogger(__name__)


@login_required
@never_cache
def view_photo(request, pk):
    photo = get_object_or_404(Photo.objects.select_related("report"), pk=pk)
    if not services.can_see(request.user, photo):
        raise Http404   # don't even confirm the photo exists
    try:
        data = get_storage().read(photo.s3_key)
    except StorageFailed:
        log.exception("Could not read photo %s", photo.pk)
        raise Http404
    response = HttpResponse(data, content_type=photo.content_type)
    response["Cache-Control"] = "private, no-store, max-age=0"
    response["X-Content-Type-Options"] = "nosniff"
    response["Content-Disposition"] = "inline"
    return response


@login_required
@require_POST
def remove_photo(request, pk):
    photo = get_object_or_404(Photo.objects.select_related("report"), pk=pk)
    report_id = photo.report_id
    try:
        services.remove_photo(request.user, photo)
    except services.PhotoError as e:
        messages.error(request, e.message)
    else:
        messages.success(request, "The photo is removed.")
    return redirect("reports:edit", pk=report_id)
