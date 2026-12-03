"""A fixed, synthetic portal feed, independent of the application's care records."""

from django.http import JsonResponse
from django.views.decorators.http import require_GET


PATIENTS = {
    "demo-jordan": {
        "name": "Jordan (synthetic)",
        "appointment": {
            "id": "jordan-follow-up-001",
            "status": "booked",
            "description": "Routine care follow-up. Bring the current care notebook.",
            "start": "2027-01-12T10:00:00-05:00",
            "end": "2027-01-12T10:30:00-05:00",
            "location": "Maple Community Clinic, room 2",
        },
    },
    "demo-bobby": {
        "name": "Bobby (synthetic)",
        "appointment": {
            "id": "bobby-home-visit-001",
            "status": "booked",
            "description": "Home visit to review the daily routine and the written care plan.",
            "start": "2027-01-14T14:00:00-05:00",
            "end": "2027-01-14T14:45:00-05:00",
            "location": "Bobby's home (synthetic address)",
        },
    },
}


@require_GET
def patient_records(request, patient_id):
    patient = PATIENTS.get(patient_id)
    if patient is None:
        return JsonResponse({"error": "Unknown synthetic patient"}, status=404)
    appointment = patient["appointment"]
    return JsonResponse({
        "resourceType": "Bundle",
        "type": "collection",
        "entry": [
            {"resource": {
                "resourceType": "Patient", "id": patient_id,
                "name": [{"text": patient["name"]}],
            }},
            {"resource": {
                "resourceType": "Appointment",
                **{key: value for key, value in appointment.items() if key != "location"},
                "participant": [
                    {"actor": {"reference": f"Patient/{patient_id}"}, "status": "accepted"},
                    {"actor": {
                        "type": "Location", "display": appointment["location"],
                    }, "status": "accepted"},
                ],
            }},
        ],
    }, content_type="application/fhir+json")
