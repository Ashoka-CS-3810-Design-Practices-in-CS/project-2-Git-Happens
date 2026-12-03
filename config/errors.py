"""One place that turns errors into the right page or message (U2).

Every rule in the services raises an AppError with a short code. Views can
catch it and show the message next to the form; anything they don't catch
ends up here, so the person always sees a clear page (or a JSON answer for
the map, path editor and chat), never a crash screen.

    code          what it means                        HTTP
    BAD, TIME,    wrong input                          400 Bad request
    ER1-ER3
    ER4           not allowed                          403 Forbidden
    ER6, ER7,     clashes with what is already there   409 Conflict
    ER8, DUP
    (anything     a problem on our side                500 Server error
    else)
"""
import logging

from django.core.exceptions import PermissionDenied
from django.http import Http404, JsonResponse
from django.shortcuts import render

log = logging.getLogger(__name__)


class AppError(Exception):
    """Base for every service error. `code` says which rule; `message` is for people."""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


STATUS_FOR_CODE = {
    "BAD": 400, "TIME": 400, "ER1": 400, "ER2": 400, "ER3": 400,
    "ER4": 403,
    "ER6": 409, "ER7": 409, "ER8": 409, "DUP": 409,
}

TITLES = {
    400: "Something in the form needs fixing",
    403: "You can't do that",
    404: "We can't find that page",
    409: "That has already changed",
    500: "Something went wrong on our side",
}

HINTS = {
    400: "Go back, check what you typed and try again.",
    403: "Only the person who posted it, or a moderator, can do this.",
    404: "It may have been closed, hidden by a moderator, or the link is wrong.",
    409: "Someone else may have acted on it first. Reload the page to see where it stands now.",
    500: "It's not something you did. Please try again in a minute.",
}


def status_for(code):
    return STATUS_FOR_CODE.get(code, 400)


def wants_json(request):
    return (request.path.endswith(".json")
            or "application/json" in request.headers.get("Accept", "")
            or request.content_type == "application/json")


def error_response(request, status, message=None, code=None):
    message = message or HINTS[status]
    if wants_json(request):
        body = {"error": message}
        if code:
            body["code"] = code
        return JsonResponse(body, status=status)
    template = "500.html" if status == 500 else "error.html"
    return render(request, template, {"status": status, "title": TITLES[status],
                                      "message": message, "hint": HINTS[status]},
                  status=status)


class AppErrorMiddleware:
    """Catches what the views didn't, and answers in the right shape."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_exception(self, request, exc):
        if isinstance(exc, AppError):
            return error_response(request, status_for(exc.code), exc.message, exc.code)
        if wants_json(request):
            if isinstance(exc, Http404):
                return error_response(request, 404)
            if isinstance(exc, PermissionDenied):
                return error_response(request, 403)
            from django.conf import settings
            if not settings.DEBUG:
                log.error("Unhandled error on %s", request.path, exc_info=exc)
                return error_response(request, 500)
        return None   # let Django's own 404/403/500 handlers below take it


# Django's page handlers (wired up in config/urls.py) ------------------------

def bad_request(request, exception=None):
    return error_response(request, 400)


def forbidden(request, exception=None):
    return error_response(request, 403)


def not_found(request, exception=None):
    return error_response(request, 404)


def server_error(request):
    # Kept very plain: the database may be the thing that broke
    if wants_json(request):
        return JsonResponse({"error": HINTS[500]}, status=500)
    return render(request, "500.html", {"title": TITLES[500], "hint": HINTS[500]}, status=500)


def csrf_failure(request, reason=""):
    return error_response(request, 403, "This page was open too long, or you were logged out, "
                                        "so it expired for safety. Reload the page (log in again "
                                        "if asked) and try again.")
