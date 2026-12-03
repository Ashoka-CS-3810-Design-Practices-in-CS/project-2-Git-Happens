from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import render

from reports.models import Category, Report
from reports.services import ACTIVE

from . import services


@login_required
def campus_map(request):
    """The campus map (M2). The list under it works even if the map can't load (M4)."""
    reports = (Report.objects.filter(status__in=ACTIVE)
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
    pins = services.reports_for_map(
        request.user, box=box, report_type=request.GET.get("type"),
        category_id=int(cat) if cat and cat.isdigit() else None)
    return JsonResponse({"reports": pins, "limit": services.MAX_PINS})


@login_required
def campus_json(request):
    return JsonResponse(services.campus_data())
