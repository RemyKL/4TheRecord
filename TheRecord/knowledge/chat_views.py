from datetime import datetime
from uuid import uuid4

from django.http import HttpResponseNotAllowed
from django.shortcuts import render
from django.views.decorators.cache import never_cache

from .access import can_access_chat
from .forms import QuestionForm
from .models import CareProfile
from .rag.service import answer_question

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


@never_cache
def profile_chat(request, profile_id):
    # Do not disclose profile existence to unauthorized visitors.
    if not can_access_chat(request.user):
        return render(request, "knowledge/chat_access.html", status=403)
    if request.method not in ("GET", "POST"):
        return HttpResponseNotAllowed(["GET", "POST"])
    profile = CareProfile.objects.filter(pk=profile_id).first()
    if profile is None:
        return render(request, "knowledge/chat_access.html", {"missing": True}, status=404)
    form = QuestionForm(request.POST if request.method == "POST" else None)
    context = {"profile": profile, "form": form, "active_page": "chat"}
    code = 200
    if request.method == "POST":
        if form.is_valid():
            question = form.cleaned_data["question"]
            result = answer_question(profile.pk, question)
            code = STATUS_CODES[result.status]
            message = result.answer
            if result.status == "knowledge_not_ready":
                message = "The documents aren't ready to search. Ask an administrator to prepare them."
            elif result.status == "invalid_input":
                message = "Your question is too long to process. Try a shorter, self-contained question."
            if result.status == "invalid_input":
                form.add_error("question", message)
            context.update(result=result, answer_generated_at=datetime.fromisoformat(result.generated_at),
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
