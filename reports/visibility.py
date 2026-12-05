"""Who can see what (V1, FR11, NFR5): one place for every privacy rule.

The map, the browse list, report pages, the path editor, photos and chats
all ask here, so a privacy rule only has to be right once.

    report     owner and moderators always; others while it is not hidden
               by a moderator and not closed or expired
    location   owner always; others see the exact pin, the landmark only,
               or nothing, as the owner chose
    path       owner always; others only when the owner made it public
    photos     whoever can see the report
    chat       only its two members
"""
from .models import Report

V = Report.LocationVisibility
_GONE = {Report.Status.CLOSED, Report.Status.EXPIRED}


def _is_owner(user, report):
    return user.is_authenticated and report.owner_id == user.pk


def _is_moderator(user):
    from accounts.services import is_moderator
    return is_moderator(user)


def can_see_report(user, report):
    if _is_owner(user, report) or _is_moderator(user):
        return True
    return not report.is_hidden and report.status not in _GONE


def location_for(user, report):
    """What this person may see of the location.

    A dict with lat/lng (or None) and the landmark name (or None). A report
    set to "Landmark only" without a landmark shows nothing, never the pin.
    """
    exact = {"lat": report.latitude, "lng": report.longitude,
             "landmark": report.landmark.name if report.landmark else None}
    if _is_owner(user, report):
        return exact
    vis = report.location_visibility
    if vis == V.EXACT:
        return exact
    if vis == V.LANDMARK and report.landmark:
        return {"lat": report.landmark.latitude, "lng": report.landmark.longitude,
                "landmark": report.landmark.name}
    return {"lat": None, "lng": None, "landmark": None}


def can_see_path(user, report):
    return _is_owner(user, report) or (
        report.report_type == Report.Type.LOST
        and report.path_visibility == Report.PathVisibility.PUBLIC)


def can_see_photos(user, report):
    return can_see_report(user, report)


def can_read_chat(user, chat):
    return user.is_authenticated and chat.memberships.filter(user=user).exists()


def located_in_box_q(user, s, w, n, e):
    """A filter for reports whose *visible* location is inside the box.

    Used by the map and the browse list so a search by area can never reveal
    where a hidden report is: other people's hidden reports are left out,
    and "Landmark only" reports are placed at their landmark.
    """
    from django.db.models import Q
    exact = Q(latitude__range=(s, n), longitude__range=(w, e))
    at_landmark = Q(landmark__latitude__range=(s, n), landmark__longitude__range=(w, e))
    mine = Q(owner_id=user.pk) & exact if user.is_authenticated else Q(pk__in=[])
    return (mine
            | (Q(location_visibility=V.EXACT) & exact)
            | (Q(location_visibility=V.LANDMARK, landmark__isnull=False) & at_landmark))


def near_landmark_q(user, landmark_id):
    """Reports tied to a landmark, without revealing hidden locations."""
    from django.db.models import Q
    q = Q(landmark_id=landmark_id) & ~Q(location_visibility=V.HIDDEN)
    if user.is_authenticated:
        q |= Q(landmark_id=landmark_id, owner_id=user.pk)
    return q
