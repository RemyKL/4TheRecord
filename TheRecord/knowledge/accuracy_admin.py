import json
import logging
import tempfile
from pathlib import Path
from subprocess import TimeoutExpired

from django import forms
from django.conf import settings
from django.contrib import admin
from django.shortcuts import render
from django.views.decorators.http import require_http_methods

from .evaluation.runner import load_cases
from .management.commands.evaluate_rag import evaluation_python, run_isolated

logger = logging.getLogger("django.4therecord.accuracy")


class AccuracyCaseForm(forms.Form):
    case = forms.ChoiceField(label="Known question")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.cases = {
            f"{suite}:{case['id']}": case
            for suite in ("acceptance", "regression")
            for case in load_cases(suite)["cases"]
        }
        self.fields["case"].choices = [
            (key, f"{case['question']} ({key.split(':')[0]})")
            for key, case in self.cases.items()
        ]


@require_http_methods(["GET", "POST"])
def response_accuracy(request):
    request.current_app = admin.site.name
    form = AccuracyCaseForm(request.POST if request.method == "POST" else None)
    context = {**admin.site.each_context(request), "title": "Response Accuracy", "form": form}
    if request.method == "POST" and form.is_valid():
        key = form.cleaned_data["case"]
        suite, case_id = key.split(":")
        context["expected"] = form.cases[key]
        if not settings.GEMINI_API_KEY:
            context["error"] = "Gemini is not configured. Set GEMINI_API_KEY on the server."
        else:
            worker = None
            stage = "prepare temporary evaluation files"
            try:
                with tempfile.TemporaryDirectory(prefix="4therecord-accuracy-report-") as directory:
                    path = Path(directory) / "report.json"
                    stage = "start the evaluation worker"
                    worker = run_isolated(path, suite=suite, case_ids=(case_id,), live=True,
                                          timeout=25, capture_output=True)
                    stage = "read the evaluation report"
                    report = json.loads(path.read_text())
                result, = report["results"]
                context["result"] = result
                if result["answer"]["status"] in {
                    "unavailable", "context_limit_exceeded", "knowledge_not_ready",
                }:
                    context["error"] = "The answer could not be evaluated."
            except TimeoutExpired:
                logger.warning("Accuracy evaluation timed out for %s (executable=%s)", key, evaluation_python())
                context["error"] = "The evaluation timed out. Try again."
            except (OSError, ValueError) as exc:
                stderr = (worker.stderr or b"").decode("utf-8", errors="replace") if worker else ""
                stderr = stderr.replace(settings.GEMINI_API_KEY, "[redacted]").strip()
                logger.warning(
                    "Accuracy evaluation failed for %s (executable=%s, exit=%s, error=%s, errno=%s, stderr=%r)",
                    key, evaluation_python(), worker.returncode if worker else None,
                    type(exc).__name__, getattr(exc, "errno", None), stderr[-1500:],
                )
                if worker is not None and isinstance(exc, FileNotFoundError):
                    message = f"The evaluation worker exited with code {worker.returncode} without producing a report."
                else:
                    message = f"The server could not {stage}."
                context["error"] = f"{message} Check the server error log for details."
                context["worker_diagnostics"] = {
                    "executable": Path(evaluation_python()).name or "Unavailable",
                    "error": type(exc).__name__,
                    "errno": getattr(exc, "errno", None),
                }
    return render(request, "knowledge/response_accuracy.html", context)
