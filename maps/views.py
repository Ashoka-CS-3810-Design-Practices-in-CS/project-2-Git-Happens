from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import render

from config.errors import status_for
from reports.models import Category, Report
from reports.services import ACTIVE

from . import services


@login_required
def campus_map(request):
    """The campus map (M2). The list under it works even if the map can't load (M4)."""
    reports = (Report.objects.filter(status__in=ACTIVE, is_hidden=False)
               .select_related("category", "landmark").order_by("-created_at"))
    rtype = request.GET.get("type")
    if rtype in ("LOST", "FOUND"):
        reports = reports.filter(report_type=rtype)
    cat = request.GET.get("category")
    if cat and cat.isdigit():
        reports = reports.filter(category_id=cat)
    return render(request, "maps/map.html", {
        "reports": reports[:50],
        "categories": Category.objects.order_by("name"),
        "selected_type": rtype or "",
        "selected_category": cat or "",
    })


@login_required
def reports_json(request):
    box = None
    if request.GET.get("bbox"):
        try:
            box = services.parse_box(request.GET["bbox"])
        except services.BadBox as e:
            return JsonResponse({"error": str(e)}, status=400)
    cat = request.GET.get("category")
    # The other filters from the browse list (R5): status, dates, landmark, words
    from reports.filters import FilterForm
    extra = {k: v for k, v in FilterForm(request.GET).filters().items()
             if k in ("q", "status", "date_from", "date_to", "landmark")}
    pins = services.reports_for_map(
        request.user, box=box, report_type=request.GET.get("type"),
        category_id=int(cat) if cat and cat.isdigit() else None, **extra)
    return JsonResponse({"reports": pins, "limit": services.MAX_PINS})


@login_required
def campus_json(request):
    return JsonResponse(services.campus_data())


# ---------------------------------------------------------------------------
# Visited path editor (P2) and its small data requests (P3)
import json

from django.http import Http404
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_POST

from reports.services import can_view

from . import path_service
from .models import Landmark


def _path_report(request, report_id):
    report = get_object_or_404(Report, pk=report_id)
    if not can_view(request.user, report) or not path_service.can_view_path(request.user, report):
        raise Http404
    return report


@login_required
def path_editor(request, report_id):
    report = _path_report(request, report_id)
    return render(request, "maps/path_editor.html", {
        "report": report,
        "can_edit": path_service.can_edit_path(request.user, report),
        "landmarks": Landmark.objects.order_by("name"),
        "points": path_service.serialize(report),
    })


@login_required
def path_json(request, report_id):
    report = _path_report(request, report_id)
    return JsonResponse({"points": path_service.serialize(report),
                         "canEdit": path_service.can_edit_path(request.user, report)})


def _body(request):
    try:
        return json.loads(request.body or b"{}")
    except ValueError:
        return {}


def _num(value):
    try:
        return None if value in (None, "") else float(value)
    except (TypeError, ValueError):
        return None


def _apply(request, report_id, change):
    report = _path_report(request, report_id)
    try:
        report = change(report, _body(request))
    except path_service.PathError as e:
        status = status_for(e.code)
        return JsonResponse({"error": e.message, "code": e.code,
                             "points": path_service.serialize(report)}, status=status)
    return JsonResponse({"points": path_service.serialize(report)})


@login_required
@require_POST
def path_add(request, report_id):
    return _apply(request, report_id, lambda r, b: path_service.add_point(
        request.user, r, _num(b.get("lat")), _num(b.get("lng")), b.get("landmark")))


@login_required
@require_POST
def path_move(request, report_id, point_id):
    def change(r, b):
        lat, lng = _num(b.get("lat")), _num(b.get("lng"))
        if lat is None or lng is None:
            raise path_service.PathError("BAD", "A new position is needed.")
        return path_service.move_point(request.user, r, point_id, lat, lng)
    return _apply(request, report_id, change)


@login_required
@require_POST
def path_remove(request, report_id, point_id):
    return _apply(request, report_id,
                  lambda r, b: path_service.remove_point(request.user, r, point_id))


@login_required
@require_POST
def path_reorder(request, report_id):
    return _apply(request, report_id,
                  lambda r, b: path_service.reorder(request.user, r, b.get("ids", [])))
