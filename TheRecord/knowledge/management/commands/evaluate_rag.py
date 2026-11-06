import json
import os
import resource
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError

from knowledge.evaluation.runner import run_cases, selected_cases_passed
from knowledge.rag.embedding import get_embedder, MODEL_ID, MODEL_REVISION
from knowledge.rag.errors import RAGError


class Command(BaseCommand):
    help = "Opt-in synthetic evaluation in a disposable SQLite database. --live sends synthetic questions to Gemini."

    def add_arguments(self, parser):
        parser.add_argument("--live", action="store_true")
        parser.add_argument("--suite", choices=("acceptance", "regression"), default="acceptance")
        parser.add_argument("--case", action="append", default=[], dest="case_ids")
        parser.add_argument("--delay", type=float, default=13, help="Seconds between live cases (no retries).")
        parser.add_argument("--report", default="")
        parser.add_argument("--isolated-worker", action="store_true", help="Internal subprocess flag.")

    def handle(self, *args, **options):
        if options["delay"] < 0:
            raise CommandError("Delay must be nonnegative")
        if options["live"] and not settings.GEMINI_API_KEY:
            raise CommandError("Set GEMINI_API_KEY in the ignored root .env before using --live")
        report_prefix = "us3-regression" if options["suite"] == "regression" else "us3"
        report_name = report_prefix + ("-live.json" if options["live"] else "-retrieval.json")
        report_path = Path(options["report"] or settings.BASE_DIR.parent / ".cache" / report_name).resolve()
        if not options["isolated_worker"]:
            # Separate process/database avoids touching existing records or holding
            # a transaction open while a provider request is in flight.
            with tempfile.TemporaryDirectory(prefix="4therecord-eval-") as directory:
                env = {**os.environ, "RAG_EVALUATION_DB": str(Path(directory) / "evaluation.sqlite3")}
                command = [sys.executable, str(settings.BASE_DIR / "manage.py"), "evaluate_rag",
                           "--isolated-worker", "--suite", options["suite"], "--delay", str(options["delay"]), "--report", str(report_path)]
                if options["live"]:
                    command.append("--live")
                for case_id in options["case_ids"]:
                    command.extend(["--case", case_id])
                result = subprocess.run(command, env=env, check=False)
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
            warmup = time.perf_counter() - start
            report = run_cases(embedder, live=options["live"], case_ids=options["case_ids"],
                               delay=options["delay"], emit=self.stdout.write, suite=options["suite"])
        except (RAGError, ValueError) as exc:
            raise CommandError(exc.reason if isinstance(exc, RAGError) else str(exc)) from None
        memory = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        report.update(embedding_model=MODEL_ID, embedding_revision=MODEL_REVISION,
                      gemini_model=settings.GEMINI_MODEL if options["live"] else None,
                      model_warmup_seconds=round(warmup, 3),
                      peak_memory_mib=round(memory / (1024 ** 2 if sys.platform == "darwin" else 1024), 1))
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False))
        self.stdout.write(f"Report: {report_path}")
        failed = (not report["retrieval_passed"] or (options["live"] and not report["live_passed"]))
        if options["case_ids"]:
            failed = not selected_cases_passed(report, live=options["live"])
        if failed:
            raise CommandError("Acceptance gate incomplete or failed")
