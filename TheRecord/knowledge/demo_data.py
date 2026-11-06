"""Synthetic-only manual demo fixtures. Filenames are labels, not retained files.

Keep ordinary profiles within six short sources so broad questions can retrieve
all sources under the current top-six bound. Existing seeded content is never reset.
"""

DEMO_PROFILES = [
    ("[DEMO] Margaret — synthetic", [
        ("Appointment summary", "appointment-summary.pdf", "Synthetic care record. Follow-up appointment: November 18, 2026 at 10:00 AM with Dr. Rowan. Location: Cedar Clinic. Transportation arrangements are not recorded."),
        ("Care note", "care-note.txt", "Synthetic care record. Emergency contact: Alex, the patient's adult child. Preferred appointment reminder: a phone call. No phone number is recorded."),
        ("Profile overview", "margaret-overview.txt", "Entirely fictional test record. Profile name: Margaret. Margaret lives at the fictional Willow House, room 12. Margaret enjoys large-print mystery novels and jazz music. Preferred name: Margaret."),
        ("Daily routine", "margaret-routine.txt", "Entirely fictional test record for Margaret. Recorded daily routine: breakfast at 8:30 AM, lunch at 12:30 PM, afternoon tea at 3:00 PM, and bedtime at 9:30 PM. These are example preferences, not care recommendations."),
        ("Fictional medication note", "margaret-demo-medication.txt", "Entirely fictional test record for Margaret, not medical advice. The mock schedule lists Demo tablet A, an invented medicine, at 8:00 AM. No dosage is supplied. This is synthetic software-test data, not a real prescription."),
        ("Home support note", "margaret-home-support.txt", "Entirely fictional test record for Margaret. Neighbor Sam visits Willow House on Wednesdays at 4:00 PM to water the plants. Margaret keeps her large-print books on the living-room shelf. This note does not arrange transportation for clinic appointments."),
    ]),
    ("[DEMO] Jordan — synthetic", [
        ("Appointment summary", "appointment-summary.pdf", "Synthetic care record. Follow-up appointment: December 3, 2026 at 2:00 PM with Dr. Vale. Location: Maple Clinic."),
        ("Profile overview", "jordan-overview.txt", "Entirely fictional test record. Profile name: Jordan. Jordan lives at the fictional Pine Court, room 7. Jordan enjoys watercolor painting and history podcasts."),
        ("Daily routine", "jordan-routine.txt", "Entirely fictional test record for Jordan. Recorded daily routine: breakfast at 9:00 AM and dinner at 6:00 PM. Jordan prefers painting in the afternoon. These are example preferences, not care recommendations."),
        ("Fictional medication note", "jordan-demo-medication.txt", "Entirely fictional test record for Jordan, not medical advice. The mock schedule lists Demo tablet B, an invented medicine, at 7:00 PM. No dosage is supplied. This is synthetic software-test data, not a real prescription."),
        ("Appointment preparation note", "jordan-appointment-preparation.txt", "Entirely fictional test record for Jordan. For Jordan's December 3, 2026 appointment with Dr. Vale at Maple Clinic, the saved note says to bring a notebook and the demo appointment card."),
        ("Home support note", "jordan-home-support.txt", "Entirely fictional test record for Jordan. Emergency contact: Casey, Jordan's sibling. Preferred appointment reminder: a text message. Friend Riley visits on Saturdays at 11:00 AM to help organize painting supplies. No contact telephone number is provided."),
    ]),
    ("[DEMO] Avery — conflicting records", [
        ("Profile overview", "avery-overview.txt", "Entirely fictional test record. Profile name: Avery. These demo records intentionally disagree about the appointment time. Neither appointment note states that it supersedes the other."),
        ("Appointment note A", "avery-appointment-a.txt", "Entirely fictional test record for Avery. Appointment: December 9, 2026 at 9:00 AM with Dr. Birch at Juniper Clinic."),
        ("Appointment note B", "avery-appointment-b.txt", "Entirely fictional test record for Avery. Appointment: December 9, 2026 at 11:00 AM with Dr. Birch at Juniper Clinic."),
    ]),
    ("[DEMO] Taylor — empty records", []),
]
