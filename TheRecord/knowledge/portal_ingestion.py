"""Fetch a small synthetic FHIR-modeled feed and import it into existing sources."""

import json
import re
from datetime import datetime
from http.client import HTTPException
from types import SimpleNamespace
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from .document_indexing import MAX_ATTEMPTS, has_valid_index
from .models import CareProfile, KnowledgeSource
from .rag import embedding
from .rag.indexing import prepare_index, write_chunks


MAX_RESPONSE_BYTES = 1024 * 1024
MAX_APPOINTMENTS = 50
FHIR_ID = re.compile(r"[A-Za-z0-9.-]{1,64}\Z")
APPOINTMENT_STATUSES = {
    "proposed", "pending", "booked", "arrived", "fulfilled", "cancelled",
    "noshow", "entered-in-error", "checked-in", "waitlist",
}
SOURCE_STATE_FIELDS = (
    "pk", "care_profile_id", "title", "content", "source_reference", "updated_at",
    "indexed_digest", "index_signature", "indexed_chunk_count", "index_due_at", "index_attempts",
)


class PortalIngestionError(Exception):
    """A descriptive failure safe to display in the developer command."""


def _identifier(value):
    if not isinstance(value, str) or not FHIR_ID.fullmatch(value):
        raise PortalIngestionError("Patient and appointment IDs must be 1–64 letters, digits, dots, or hyphens.")
    return value


def fetch_patient_records(base_url, patient_id):
    _identifier(patient_id)
    try:
        url = urlsplit(base_url)
        if url.scheme not in {"http", "https"} or not url.hostname or url.username or url.password or url.query or url.fragment:
            raise ValueError
        url.port  # Validate a supplied port before opening a connection.
    except ValueError:
        raise PortalIngestionError("Base URL must be an HTTP(S) portal URL without credentials, a query, or a fragment.") from None
    request = Request(
        f"{base_url.rstrip('/')}/patients/{patient_id}/records/",
        headers={"Accept": "application/fhir+json, application/json"},
    )
    try:
        with urlopen(request, timeout=10) as response:
            body = response.read(MAX_RESPONSE_BYTES + 1)
    except HTTPError as exc:
        raise PortalIngestionError(f"Portal returned HTTP {exc.code}.") from None
    except (URLError, OSError, HTTPException, ValueError):
        raise PortalIngestionError("Could not fetch portal records. Check the URL, server, and connection (10-second timeout).") from None
    if len(body) > MAX_RESPONSE_BYTES:
        raise PortalIngestionError("Portal response exceeds the 1 MiB limit.")
    try:
        return json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise PortalIngestionError("Portal response is not valid UTF-8 JSON.") from None


def _text(value, field):
    if not isinstance(value, str) or "\x00" in value or not value.strip():
        raise PortalIngestionError(f"{field} must contain nonblank text without null characters.")
    return " ".join(value.split())


def _timestamp(value, field):
    value = _text(value, field)
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if "T" not in value or parsed.utcoffset() is None:
            raise ValueError
    except ValueError:
        raise PortalIngestionError(f"{field} must be an ISO timestamp with a timezone.") from None
    return parsed


def normalize_portal_records(payload, patient_id):
    """Validate the complete feed before returning deterministic source dictionaries."""
    _identifier(patient_id)
    if not isinstance(payload, dict) or payload.get("resourceType") != "Bundle" or payload.get("type") != "collection":
        raise PortalIngestionError("Expected a collection Bundle.")
    entries = payload.get("entry")
    if not isinstance(entries, list) or len(entries) > MAX_APPOINTMENTS + 1:
        raise PortalIngestionError("Expected a Patient and at most 50 appointments.")
    patients, appointments = [], []
    for entry in entries:
        resource = entry.get("resource") if isinstance(entry, dict) else None
        if not isinstance(resource, dict):
            raise PortalIngestionError("Each Bundle entry must contain a resource.")
        if resource.get("resourceType") == "Patient":
            patients.append(resource)
        elif resource.get("resourceType") == "Appointment":
            appointments.append(resource)
        else:
            raise PortalIngestionError("Only Patient and Appointment resources are supported.")
    if len(patients) != 1 or patients[0].get("id") != patient_id:
        raise PortalIngestionError("The response must contain exactly the requested patient.")
    names = patients[0].get("name")
    if not isinstance(names, list) or not names or not isinstance(names[0], dict):
        raise PortalIngestionError("The Patient must have a display name.")
    patient_name = _text(names[0].get("text"), "Patient name")
    records, seen = [], set()
    for appointment in appointments:
        record_id = _identifier(appointment.get("id"))
        if record_id in seen:
            raise PortalIngestionError("Duplicate appointment IDs in the response.")
        seen.add(record_id)
        status = appointment.get("status")
        if not isinstance(status, str) or status not in APPOINTMENT_STATUSES:
            raise PortalIngestionError("Unsupported appointment status.")
        description = _text(appointment.get("description"), "Appointment description")
        start = _timestamp(appointment.get("start"), "Appointment start")
        end = _timestamp(appointment.get("end"), "Appointment end")
        if end <= start:
            raise PortalIngestionError("Appointment end must be after its start.")
        participants = appointment.get("participant")
        if not isinstance(participants, list) or not participants:
            raise PortalIngestionError("An appointment must reference the requested Patient.")
        patient_references, locations = [], []
        for participant in participants:
            actor = participant.get("actor") if isinstance(participant, dict) else None
            if not isinstance(actor, dict):
                raise PortalIngestionError("Each appointment participant must have an actor.")
            reference = actor.get("reference")
            if isinstance(reference, str) and reference.startswith("Patient/"):
                patient_references.append(reference)
            elif actor.get("type") == "Location" and not reference:
                locations.append(_text(actor.get("display"), "Appointment location"))
            else:
                raise PortalIngestionError("This mock feed supports only relative Patient references and displayed Locations.")
        if patient_references != [f"Patient/{patient_id}"] or len(locations) != 1:
            raise PortalIngestionError("Each appointment needs exactly the requested Patient and one location.")
        title = f"Portal appointment — {patient_name} — {record_id}"
        reference = f"mock-portal:Patient/{patient_id}/Appointment/{record_id}"
        if len(title) > KnowledgeSource._meta.get_field("title").max_length or len(reference) > KnowledgeSource._meta.get_field("source_reference").max_length:
            raise PortalIngestionError("Portal title or reference exceeds the source field limit.")
        records.append({
            "title": title,
            "source_reference": reference,
            "content": (
                f"Patient: {patient_name}\nPatient ID: {patient_id}\n\n"
                f"Appointment\n{description}\n\nStatus: {status}\n"
                f"Start: {start.isoformat()}\nEnd: {end.isoformat()}\n"
                f"Location: {locations[0]}\nAppointment ID: {record_id}"
            ),
        })
    return sorted(records, key=lambda record: record["source_reference"])


def _source_state(source):
    return tuple(getattr(source, field) for field in SOURCE_STATE_FIELDS)


def _matching_sources(profile, records):
    references = [record["source_reference"] for record in records]
    sources = {}
    for source in KnowledgeSource.objects.filter(source_reference__in=references).prefetch_related("chunks"):
        if source.care_profile_id != profile.pk:
            raise PortalIngestionError("A portal record is already assigned to another care profile. Resolve the mapping before importing.")
        if source.source_reference in sources:
            raise PortalIngestionError("Multiple saved sources have the same portal reference. Resolve duplicates before importing.")
        sources[source.source_reference] = source
    return sources


def plan_portal_import(profile, records):
    """Read-only preview; no embedder is instantiated and nothing is saved."""
    sources = _matching_sources(profile, records)
    index_format = SimpleNamespace(signature=embedding.INDEX_SIGNATURE, dimension=embedding.DIMENSION)
    changes = []
    for record in records:
        source = sources.get(record["source_reference"])
        changed_content = source is None or source.content != record["content"]
        action = "created" if source is None else (
            "updated" if changed_content or source.title != record["title"] else "unchanged"
        )
        changes.append({
            "record": record, "source": source, "action": action,
            "snapshot": _source_state(source) if source else None,
            "needs_index": changed_content or not has_valid_index(source, index_format),
            "changed_content": changed_content,
        })
    return changes


def apply_portal_import(profile, changes):
    """Publish a validated batch atomically, preserving old sources on failure."""
    inline = settings.DOCUMENT_INDEXING_MODE == "inline"
    prepared = {}
    if inline and any(change["needs_index"] for change in changes):
        embedder = embedding.get_embedder()
        for change in changes:
            if change["needs_index"]:
                prepared[change["record"]["source_reference"]] = prepare_index(change["record"]["content"], embedder)

    with transaction.atomic():
        # PostgreSQL locks this profile; SQLite serializes competing writes and
        # rejects stale read-to-write upgrades rather than committing duplicates.
        current_profile = CareProfile.objects.select_for_update().filter(pk=profile.pk).first()
        if current_profile is None or (current_profile.display_name, current_profile.owner_id) != (profile.display_name, profile.owner_id):
            raise PortalIngestionError("The target profile changed. Preview the import again.")
        current = _matching_sources(profile, [change["record"] for change in changes])
        for change in changes:
            source = current.get(change["record"]["source_reference"])
            if (_source_state(source) if source else None) != change["snapshot"]:
                raise PortalIngestionError("A source changed during import. Preview the import again.")
        counts = {"created": 0, "updated": 0, "unchanged": 0, "ready": 0, "queued": 0}
        for change in changes:
            record = change["record"]
            source = current.get(record["source_reference"])
            counts[change["action"]] += 1
            # An unchanged pending job keeps its current lease and retry count.
            reindex = change["needs_index"] and (
                inline or change["changed_content"] or source.index_due_at is None
                or (source.index_attempts >= MAX_ATTEMPTS and source.index_due_at <= timezone.now())
            )
            if change["action"] != "unchanged" or reindex:
                if source is None:
                    source = KnowledgeSource(care_profile=profile)
                for field, value in record.items():
                    setattr(source, field, value)
                if reindex:
                    if inline:
                        metadata, passages = prepared[record["source_reference"]]
                        for field, value in metadata.items():
                            setattr(source, field, value)
                        source.index_due_at = None
                    else:
                        source.indexed_digest = ""
                        source.index_signature = ""
                        source.indexed_chunk_count = 0
                        source.index_due_at = timezone.now()
                    source.index_attempts = 0
                source.save()
                if reindex:
                    source.chunks.all().delete()
                    if inline:
                        write_chunks(source.pk, passages)
            counts["queued" if change["needs_index"] and not inline else "ready"] += 1
    return counts
