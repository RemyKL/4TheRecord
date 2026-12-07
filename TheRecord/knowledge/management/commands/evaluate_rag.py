import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

if sys.platform != "win32":
    import resource

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError

from knowledge.evaluation.runner import run_cases, selected_cases_passed
from knowledge.rag.embedding import get_embedder, INDEX_SIGNATURE, MODEL_ID
from knowledge.rag.errors import RAGError


def evaluation_python():
    if settings.RAG_EVALUATION_PYTHON:
        return settings.RAG_EVALUATION_PYTHON
    if Path(sys.executable).name.startswith("uwsgi"):
        # Embedded Python reports the web server binary as sys.executable.
        return str(Path(sys.prefix) / "bin" / "python")
    return sys.executable


def run_isolated(report_path, *, suite, case_ids, live, delay=13, timeout=None, capture_output=False):
    # The worker uses a fresh database and receives only synthetic fixtures.
    with tempfile.TemporaryDirectory(prefix="4therecord-eval-") as directory:
        env = {**os.environ, "RAG_EVALUATION_DB": str(Path(directory) / "evaluation.sqlite3")}
        command = [evaluation_python(), str(settings.BASE_DIR / "manage.py"), "evaluate_rag",
                   "--isolated-worker", "--suite", suite, "--delay", str(delay), "--report", str(report_path)]
        if live:
            command.append("--live")
        for case_id in case_ids:
            command.extend(["--case", case_id])
        return subprocess.run(command, env=env, check=False, timeout=timeout, capture_output=capture_output)


class Command(BaseCommand):
    help = "Evaluate Gemini retrieval with synthetic data in disposable SQLite. --live also checks generated answers."

    def add_arguments(self, parser):
        parser.add_argument("--live", action="store_true")
        parser.add_argument("--suite", choices=("acceptance", "regression"), default="acceptance")
        parser.add_argument("--case", action="append", default=[], dest="case_ids")
        parser.add_argument("--delay", type=float, default=13, help="Seconds between cases (no retries).")
        parser.add_argument("--report", default="")
        parser.add_argument("--isolated-worker", action="store_true", help="Internal subprocess flag.")

    def handle(self, *args, **options):
        if options["delay"] < 0:
            raise CommandError("Delay must be nonnegative")
        if not settings.GEMINI_API_KEY:
            raise CommandError("Set GEMINI_API_KEY in the ignored root .env before running the evaluation")
        report_prefix = "us3-regression" if options["suite"] == "regression" else "us3"
        report_name = report_prefix + ("-live.json" if options["live"] else "-retrieval.json")
        report_path = Path(options["report"] or settings.BASE_DIR.parent / ".cache" / report_name).resolve()
        if not options["isolated_worker"]:
            result = run_isolated(
                report_path, suite=options["suite"], case_ids=options["case_ids"],
                live=options["live"], delay=options["delay"],
            )
            if result.returncode:
                raise CommandError("Evaluation did not pass; inspect the report (no automatic retry).")
            return
        database_path = os.environ.get("RAG_EVALUATION_DB", "")
        if (not database_path or Path(database_path).name != "evaluation.sqlite3"
                or not Path(database_path).parent.name.startswith("4therecord-eval-")):
            raise CommandError("Isolated worker requires a disposable evaluation database")
        if str(settings.DATABASES["default"]["NAME"]) != database_path:
            raise CommandError("Evaluation database was not selected")
        call_command("migrate", verbosity=0)
        try:
            start = time.perf_counter()
            embedder = get_embedder()
            embedder.encode_query("Synthetic warm-up")
            probe_seconds = time.perf_counter() - start
            report = run_cases(embedder, live=options["live"], case_ids=options["case_ids"],
                               delay=options["delay"], emit=self.stdout.write, suite=options["suite"])
        except (RAGError, ValueError) as exc:
            raise CommandError(exc.reason if isinstance(exc, RAGError) else str(exc)) from None
        # Windows has no resource module; report an unavailable metric as null.
        peak_memory_mib = None
        if sys.platform != "win32":
            memory = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
            peak_memory_mib = round(memory / (1024 ** 2 if sys.platform == "darwin" else 1024), 1)
        report.update(embedding_model=MODEL_ID, index_signature=INDEX_SIGNATURE,
                      gemini_model=settings.GEMINI_MODEL if options["live"] else None,
                      embedding_probe_seconds=round(probe_seconds, 3),
                      peak_memory_mib=peak_memory_mib)
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False))
        self.stdout.write(f"Report: {report_path}")
        failed = (not report["retrieval_passed"] or (options["live"] and not report["live_passed"]))
        if options["case_ids"]:
            failed = not selected_cases_passed(report, live=options["live"])
        if failed:
            raise CommandError("Acceptance gate incomplete or failed")
