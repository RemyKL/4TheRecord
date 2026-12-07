import logging
from dataclasses import replace
from datetime import datetime
from time import perf_counter_ns
from uuid import uuid4

from django.db import DatabaseError
from django.http import HttpResponseNotAllowed
from django.shortcuts import render
from django.views.decorators.cache import never_cache

from log.models import QueryLog

from .access import accessible_profiles, is_signed_in
from .document_indexing import FAILED, PROCESSING, UNQUEUED, index_status
from .forms import QuestionForm
from .rag.intents import STRATEGY_BY_INTENT
from .rag.service import answer_question
from .selection import current_selection, select

logger = logging.getLogger(__name__)

STATUS_CODES = {
    "answered": 200, "insufficient_evidence": 200, "conflicting_evidence": 200,
    "invalid_input": 400, "knowledge_not_ready": 409,
    "context_limit_exceeded": 422, "unavailable": 503, "invalid_response": 502,
}
LABELS = {
    "answered": "Answer", "insufficient_evidence": "Information not found",
    "conflicting_evidence": "Conflicting records", "invalid_input": "Check your question",
    "knowledge_not_ready": "Documents not ready", "context_limit_exceeded": "Question could not be processed",
    "unavailable": "Service unavailable", "invalid_response": "Answer could not be verified",
}


def denied(request, message, forbidden=False):
    """403 page, or a failed conversation turn when the chat script asked for one.

    Access can be revoked mid-conversation; the turn explains why the question
    was refused instead of surfacing as a generic connection error.
    """
    if request.method == "POST" and request.headers.get("X-Record-Fragment") == "turn":
        context = {"turn_id": uuid4().hex, "question": request.POST.get("question", "")[:2000],
                   "answer": message, "label": "Access removed", "success": False}
        response = render(request, "knowledge/chat_turn.html", context, status=403)
        response["X-Record-Fragment"] = "turn"
        return response
    return render(request, "knowledge/chat_access.html", {"forbidden": forbidden}, status=403)


@never_cache
def profile_chat(request, profile_id):
    # Do not disclose profile existence to unauthorized visitors.
    if not is_signed_in(request.user):
        return denied(request, "Sign in again to keep asking questions.")
    if request.method not in ("GET", "POST"):
        return HttpResponseNotAllowed(["GET", "POST"])
    profile = accessible_profiles(request.user).filter(pk=profile_id).first()
    if profile is None:
        # Staff see "not found" and everyone else "forbidden", in both cases
        # whether or not the profile exists, so neither response reveals it.
        if request.user.is_staff:
            return render(request, "knowledge/chat_access.html", {"missing": True}, status=404)
        return denied(request, "You no longer have access to this care profile.", forbidden=True)
    selection = current_selection(request)
    if selection is not None:
        # Opening a patient's chat selects that patient. A question posted from
        # an older tab still goes only to the profile in its URL, and the page
        # shows that profile as selected.
        if request.method == "GET" and any(item.pk == profile.pk for item in selection.profiles):
            select(request, profile)
        selection = replace(current_selection(request), profile=profile)
    form = QuestionForm(request.POST if request.method == "POST" else None)
    context = {"profile": profile, "form": form, "active_page": "chat", "can_chat": True}
    if selection is not None:
        context["care_selection"] = selection
    code = 200
    if request.method == "POST":
        if form.is_valid():
            question = form.cleaned_data["question"]
            started_ns = perf_counter_ns()
            status = "error"
            sources_cited = 0
            try:
                result = answer_question(profile.pk, question)
                status = result.status
                sources_cited = len(result.citations)
            finally:
                try:
                    QueryLog.objects.create(
                        care_profile_id=profile.pk,
                        response_time_ms=max(0, (perf_counter_ns() - started_ns) // 1_000_000),
                        sources_cited=sources_cited,
                        status=status,
                    )
                except DatabaseError:
                    logger.exception("Unable to save chatbot usage log")
            code = STATUS_CODES[result.status]
            message = result.answer
            if result.status == "knowledge_not_ready":
                lines = []
                for source in profile.sources.prefetch_related("chunks"):
                    status = index_status(source)
                    if status == PROCESSING:
                        lines.append(f"{source.title} is still processing.")
                    elif status == FAILED:
                        lines.append(f"Indexing failed for {source.title}.")
                    elif status == UNQUEUED:
                        lines.append(f"{source.title} needs indexing.")
                message = "\n".join(lines) or "The documents changed during search. Try asking again."
                context["show_document_status"] = True
            elif result.status == "invalid_input":
                message = "Your question is too long to process. Try a shorter, self-contained question."
            if result.status == "invalid_input":
                form.add_error("question", message)
            strategy = STRATEGY_BY_INTENT.get(result.intent)
            intent_label = "Saved response" if result.response_text else strategy.label if strategy else ""
            context.update(result=result, answer_generated_at=datetime.fromisoformat(result.generated_at),
                           intent_label=intent_label if code == 200 else "",
                           turn_id=result.turn_id, question=question,
                           answer=message, label=LABELS[result.status], success=code == 200)
        else:
            code = 400
            context.update(turn_id=uuid4().hex, question=request.POST.get("question", ""),
                           answer=" ".join(form.errors["question"]), label="Check your question", success=False)
        if request.headers.get("X-Record-Fragment") == "turn":
            response = render(request, "knowledge/chat_turn.html", context, status=code)
            response["X-Record-Fragment"] = "turn"
            return response
    return render(request, "knowledge/chat.html", context, status=code)
