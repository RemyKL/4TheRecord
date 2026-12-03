from django.core.management.base import BaseCommand, CommandError
from django.db import DatabaseError

from knowledge.models import CareProfile
from knowledge.portal_ingestion import (
    PortalIngestionError, apply_portal_import, fetch_patient_records,
    normalize_portal_records, plan_portal_import,
)
from knowledge.rag.errors import RAGError


class Command(BaseCommand):
    help = "Preview or import synthetic patient portal appointments over HTTP."

    def add_arguments(self, parser):
        parser.add_argument("--base-url", required=True, help="Portal root, e.g. http://127.0.0.1:8000/mock-portal")
        parser.add_argument("--patient-id", required=True)
        parser.add_argument("--profile-id", required=True, type=int)
        parser.add_argument("--apply", action="store_true", help="Save and index the previewed records.")

    def handle(self, *args, **options):
        try:
            if not 0 < options["profile_id"] <= 9223372036854775807:
                raise PortalIngestionError("Care profile ID must be a positive database ID.")
            profile = CareProfile.objects.filter(pk=options["profile_id"]).first()
            if profile is None:
                raise PortalIngestionError("Care profile not found. Select an existing profile ID.")
            payload = fetch_patient_records(options["base_url"], options["patient_id"])
            records = normalize_portal_records(payload, options["patient_id"])
            changes = plan_portal_import(profile, records)
            self.stdout.write(f'Patient {options["patient_id"]} -> care profile {profile.pk}: {profile.display_name}')
            for change in changes:
                self.stdout.write(f'\n{change["action"].upper()}: {change["record"]["title"]}')
                self.stdout.write(change["record"]["source_reference"])
                self.stdout.write(change["record"]["content"])
                if change["needs_index"]:
                    self.stdout.write("Indexing required.")
            if not options["apply"]:
                for action in ("created", "updated", "unchanged"):
                    self.stdout.write(f'{action}: {sum(change["action"] == action for change in changes)}')
                self.stdout.write("Preview only: nothing saved. Review the patient/profile mapping, then rerun with --apply.")
                return
            counts = apply_portal_import(profile, changes)
        except PortalIngestionError as exc:
            raise CommandError(str(exc)) from None
        except RAGError as exc:
            raise CommandError(f"Portal import was not saved: indexing failed ({exc.reason}).") from None
        except DatabaseError:
            raise CommandError("Portal import was not saved: database write failed or records changed concurrently. Preview and retry.") from None
        self.stdout.write(self.style.SUCCESS(
            "Import complete: " + ", ".join(f"{key}: {value}" for key, value in counts.items())
        ))
