from django.core.management.base import BaseCommand, CommandError

from knowledge.rag.embedding import LocalEmbedder, MODEL_ID, MODEL_REVISION
from knowledge.rag.errors import RAGError


class Command(BaseCommand):
    help = "Explicitly download and warm the pinned public embedding model (no document uploads)."

    def handle(self, *args, **options):
        try:
            embedder = LocalEmbedder(download=True)
            embedder.encode_query("Synthetic setup check")
        except RAGError as exc:
            raise CommandError(exc.reason) from None
        self.stdout.write(f"Ready: {MODEL_ID}@{MODEL_REVISION} ({embedder.dimension} dimensions)")
