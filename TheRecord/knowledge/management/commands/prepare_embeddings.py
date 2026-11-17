from django.core.management.base import BaseCommand, CommandError

from knowledge.rag.embedding import MODEL_ID, get_embedder
from knowledge.rag.errors import RAGError


class Command(BaseCommand):
    help = "Check Gemini embeddings using synthetic passages and a query."

    def handle(self, *args, **options):
        try:
            embedder = get_embedder()
            embedder.encode_documents(["Synthetic transit is available.", "Synthetic office closes at noon."])
            embedder.encode_query("Can I get a ride?")
        except RAGError as exc:
            raise CommandError(exc.reason) from None
        self.stdout.write(f"Ready: {MODEL_ID} ({embedder.dimension} dimensions)")
