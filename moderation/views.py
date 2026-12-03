"""Flag buttons (MO1) and the moderator queue (MO2)."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from accounts.services import is_moderator
from messaging.models import Conversation
from messaging.services import is_participant
from reports.models import Report

from . import services
from .forms import DecisionForm, FlagForm, MessageFlagForm
from .models import Flag


@login_required
def flag_report(request, report_id):
    report = get_object_or_404(Report, pk=report_id)
    form = FlagForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            services.flag_report(request.user, report, form.cleaned_data["reason"],
                                 form.cleaned_data["details"])
        except services.ModerationError as e:
            if e.code == "ER4":
                raise Http404
            messages.error(request, e.message)
        else:
            messages.success(request, "Thanks for telling us. A moderator will take a look.")
        return redirect("reports:detail", pk=report.pk)
    return render(request, "moderation/flag_form.html",
                  {"form": form, "what": f'the report "{report.title}"',
                   "back": f"/reports/{report.pk}/"})


@login_required
def flag_chat_message(request, chat_id):
    chat = get_object_or_404(Conversation, pk=chat_id)
    if not is_participant(request.user, chat):
        raise Http404
    theirs = chat.messages.exclude(sender=request.user).filter(is_hidden=False).order_by("-sent_at")
    form = MessageFlagForm(request.POST or None, messages=theirs)
    if request.method == "POST" and form.is_valid():
        try:
            services.flag_message(request.user, form.cleaned_data["message"],
                                  form.cleaned_data["reason"], form.cleaned_data["details"])
        except services.ModerationError as e:
            messages.error(request, e.message)
        else:
            messages.success(request, "Thanks for telling us. A moderator will take a look.")
        return redirect("messaging:chat", chat_id=chat.pk)
    return render(request, "moderation/flag_form.html",
                  {"form": form, "what": "a message from the other person",
                   "back": f"/chats/{chat.pk}/", "nothing": not theirs.exists()})


@login_required
def queue(request):
    if not is_moderator(request.user):
        raise Http404
    flags = list(services.queue())
    counts = {}
    for row in (Flag.objects.filter(status=Flag.Status.PENDING)
                .values("report_id", "message_id").annotate(n=Count("id"))):
        counts[(row["report_id"], row["message_id"])] = row["n"]
    seen, items = set(), []
    for f in flags:   # one card per flagged thing
        key = (f.report_id, f.message_id)
        if key in seen:
            continue
        seen.add(key)
        items.append({"flag": f, "count": counts.get(key, 1)})
    return render(request, "moderation/queue.html",
                  {"items": items, "decisions": services.recent_decisions()})


@login_required
@require_POST
def decide(request, flag_id):
    if not is_moderator(request.user):
        raise Http404
    form = DecisionForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Choose keep, hide or remove.")
        return redirect("moderation:queue")
    try:
        services.decide(request.user, flag_id, form.cleaned_data["decision"],
                        form.cleaned_data["reason"])
    except services.ModerationError as e:
        messages.error(request, e.message)
    else:
        messages.success(request, "Decision saved.")
    return redirect("moderation:queue")
