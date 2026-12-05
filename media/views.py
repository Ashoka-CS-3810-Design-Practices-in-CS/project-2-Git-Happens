"""Photo viewing (F2). Pages never link to a file directly: they link here,
we check who is asking, then send them to a link that works for 15 minutes."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from . import services
from .models import Photo
from .storage import LocalStorage, check_token, get_storage


@login_required
@never_cache
def view_photo(request, pk):
    photo = get_object_or_404(Photo.objects.select_related("report"), pk=pk)
    if not services.can_see(request.user, photo):
        raise Http404   # don't even confirm the photo exists
    return redirect(services.link_for(request.user, photo))


@never_cache
def photo_file(request, pk):
    """Only used on laptops (no S3 bucket): serves the file if the link is
    real and less than 15 minutes old, like an S3 pre-signed link."""
    storage = get_storage()
    if not isinstance(storage, LocalStorage) or not check_token(pk, request.GET.get("t")):
        raise Http404
    photo = get_object_or_404(Photo, pk=pk)
    try:
        fh = storage.open(photo.s3_key)
    except OSError:
        raise Http404
    response = FileResponse(fh, content_type=photo.content_type)
    response["X-Content-Type-Options"] = "nosniff"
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
