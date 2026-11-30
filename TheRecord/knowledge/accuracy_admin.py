import json
import tempfile
from pathlib import Path
from subprocess import TimeoutExpired

from django import forms
from django.conf import settings
from django.contrib import admin
from django.shortcuts import render
from django.views.decorators.http import require_http_methods

from .evaluation.runner import load_cases
from .management.commands.evaluate_rag import run_isolated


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
            try:
                with tempfile.TemporaryDirectory(prefix="4therecord-accuracy-report-") as directory:
                    path = Path(directory) / "report.json"
                    run_isolated(path, suite=suite, case_ids=(case_id,), live=True,
                                 timeout=25, capture_output=True)
                    report = json.loads(path.read_text())
                result, = report["results"]
                context["result"] = result
                if result["answer"]["status"] in {
                    "unavailable", "context_limit_exceeded", "knowledge_not_ready",
                }:
                    context["error"] = "The answer could not be evaluated."
            except TimeoutExpired:
                context["error"] = "The evaluation timed out. Try again."
            except (OSError, ValueError):
                context["error"] = "The evaluation could not complete. Check the server's Gemini access and try again."
    return render(request, "knowledge/response_accuracy.html", context)
