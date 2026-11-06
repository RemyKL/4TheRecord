from django.core.management.base import BaseCommand, CommandError

from knowledge.models import KnowledgeSource
from knowledge.rag.embedding import get_embedder
from knowledge.rag.errors import RAGError
from knowledge.rag.indexing import index_source


class Command(BaseCommand):
    help = "Build local passage/embedding indexes for saved sources. No Gemini calls."

    def add_arguments(self, parser):
        parser.add_argument("--source-id", type=int)

    def handle(self, *args, **options):
        sources = KnowledgeSource.objects.order_by("pk")
        if options["source_id"] is not None:
            sources = sources.filter(pk=options["source_id"])
            if not sources.exists():
                raise CommandError("Source not found")
        ids = list(sources.values_list("pk", flat=True))
        if not ids:
            self.stdout.write("No sources to index.")
            return
        try:
            embedder = get_embedder()
            for source_id in ids:
                count = index_source(source_id, embedder)
                self.stdout.write(f"Source {source_id}: {count} passages ready")
        except RAGError as exc:
            raise CommandError(exc.reason) from None
