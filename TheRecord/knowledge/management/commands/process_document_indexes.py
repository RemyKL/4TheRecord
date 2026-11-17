from time import sleep

from django.core.management.base import BaseCommand, CommandError

from knowledge.document_indexing import process_next_index, queue_backfill
from knowledge.rag.embedding import get_embedder
from knowledge.rag.errors import RAGError


class Command(BaseCommand):
    help = "Process uploaded synthetic documents using Gemini embeddings."

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true", help="Exit when no jobs are due.")
        parser.add_argument("--backfill", action="store_true", help="Queue sources missing a valid index at startup.")

    def handle(self, *args, **options):
        try:
            embedder = get_embedder()
        except RAGError as exc:
            raise CommandError(exc.reason) from None

        if options["backfill"]:
            queue_backfill(embedder)

        while True:
            if not process_next_index(embedder):
                if options["once"]:
                    return
                sleep(2)
