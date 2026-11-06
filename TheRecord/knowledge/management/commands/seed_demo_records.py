from django.core.management.base import BaseCommand
from django.db import transaction

from knowledge.demo_data import DEMO_PROFILES
from knowledge.models import CareProfile, KnowledgeSource


class Command(BaseCommand):
    help = "Create idempotent, explicitly synthetic care records without editing existing sources."

    @transaction.atomic
    def handle(self, *args, **options):
        for name, documents in DEMO_PROFILES:
            profile, _ = CareProfile.objects.get_or_create(display_name=name)
            for title, reference, content in documents:
                KnowledgeSource.objects.get_or_create(
                    care_profile=profile, title=title, source_reference=reference,
                    defaults={"content": content},
                )
            self.stdout.write(f"Synthetic profile {profile.pk}: {name}")
