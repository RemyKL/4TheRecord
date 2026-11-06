from django.core.management.base import BaseCommand
from django.db import transaction

from knowledge.models import CareProfile, KnowledgeSource


class Command(BaseCommand):
    help = "Create idempotent, explicitly synthetic care records without editing existing sources."

    @transaction.atomic
    def handle(self, *args, **options):
        profiles = [
            ("[DEMO] Margaret — synthetic", [
                ("Appointment summary", "appointment-summary.pdf", "Synthetic care record. Follow-up appointment: November 18, 2026 at 10:00 AM with Dr. Rowan. Location: Cedar Clinic. Transportation arrangements are not recorded."),
                ("Care note", "care-note.txt", "Synthetic care record. Emergency contact: Alex, the patient's adult child. Preferred appointment reminder: a phone call. No phone number is recorded."),
            ]),
            ("[DEMO] Jordan — synthetic", [
                ("Appointment summary", "appointment-summary.pdf", "Synthetic care record. Follow-up appointment: December 3, 2026 at 2:00 PM with Dr. Vale. Location: Maple Clinic."),
            ]),
        ]
        for name, documents in profiles:
            profile, _ = CareProfile.objects.get_or_create(display_name=name)
            for title, reference, content in documents:
                KnowledgeSource.objects.get_or_create(
                    care_profile=profile, title=title, source_reference=reference,
                    defaults={"content": content},
                )
            self.stdout.write(f"Synthetic profile {profile.pk}: {name}")
