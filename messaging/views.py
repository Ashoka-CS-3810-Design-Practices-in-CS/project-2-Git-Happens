"""Chat pages (C2). The page asks for new messages every 10 to 15 seconds."""
from django.contrib import messages as flash
from django.contrib.auth.decorators import login_required
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from reports.models import Report
from reports.services import can_view

from . import services
from .models import Conversation


def _chat(request, chat_id):
    chat = get_object_or_404(Conversation.objects.select_related("report"), pk=chat_id)
    if not services.is_participant(request.user, chat):
        raise Http404  # don't even confirm the chat exists
    return chat


@login_required
def inbox(request):
    rows = []
    for chat in services.chats_for(request.user):
        other = services.other_person(request.user, chat)
        last = chat.messages.order_by("-sent_at").first()
        rows.append({"chat": chat, "other": services.display_name(other) if other else "—",
                     "last": last, "unread": services.unread_count(request.user, chat),
                     "read_only": services.is_read_only(chat)})
    return render(request, "messaging/inbox.html", {"rows": rows})


@login_required
def chat_page(request, chat_id):
    chat = _chat(request, chat_id)
    msgs = list(services.messages_after(chat))
    services.mark_read(request.user, chat)
    other = services.other_person(request.user, chat)
    return render(request, "messaging/chat.html", {
        "chat": chat, "report": chat.report,
        "other_name": services.display_name(other) if other else "the other person",
        "messages_data": [services.serialize(request.user, m) for m in msgs],
        "read_only": services.is_read_only(chat),
        "max_length": services.MAX_LENGTH,
    })


@login_required
def new_messages(request, chat_id):
    chat = _chat(request, chat_id)
    try:
        after = int(request.GET.get("after", 0))
    except ValueError:
        after = 0
    msgs = [services.serialize(request.user, m) for m in services.messages_after(chat, after)]
    if msgs:
        services.mark_read(request.user, chat)
    return JsonResponse({"messages": msgs, "readOnly": services.is_read_only(chat)})


@login_required
@require_POST
def send_message(request, chat_id):
    chat = _chat(request, chat_id)
    wants_json = request.headers.get("Accept", "").startswith("application/json")
    try:
        msg = services.send(request.user, chat, request.POST.get("body"))
    except services.ChatError as e:
        if wants_json:
            return JsonResponse({"error": e.message, "code": e.code},
                                status=409 if e.code == "ER7" else 400)
        flash.error(request, e.message)
        return redirect("messaging:chat", chat_id=chat.pk)
    if wants_json:
        return JsonResponse({"message": services.serialize(request.user, msg)})
    return redirect("messaging:chat", chat_id=chat.pk)


@login_required
@require_POST
def start(request, report_id):
    report = get_object_or_404(Report, pk=report_id)
    if not can_view(request.user, report):
        raise Http404
    try:
        chat = services.start_chat(request.user, report)
    except services.ChatError as e:
        flash.error(request, e.message)
        return redirect("reports:detail", pk=report.pk)
    return redirect("messaging:chat", chat_id=chat.pk)
