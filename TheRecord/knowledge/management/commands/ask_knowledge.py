import json
from dataclasses import asdict

from django.core.management.base import BaseCommand, CommandError

from knowledge.rag.service import answer_question


class Command(BaseCommand):
    help = "Developer-only question test. Synthetic data/questions only; not an authorized web endpoint."

    def add_arguments(self, parser):
        parser.add_argument("--profile-id", type=int, required=True)
        parser.add_argument("--question", required=True)

    def handle(self, *args, **options):
        result = answer_question(options["profile_id"], options["question"])
        self.stdout.write(json.dumps({**asdict(result), "answer": result.answer}, ensure_ascii=False, indent=2))
        if result.status not in {"answered", "insufficient_evidence", "conflicting_evidence"}:
            raise CommandError(f"{result.status}: {result.reason_code}")
