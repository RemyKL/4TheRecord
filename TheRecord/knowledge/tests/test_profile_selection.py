"""US14: a caregiver switches between the patients who shared their care profile."""
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings

from accounts.models import CaregiverAccess
from accounts.tests.test_accounts import register, register_caregiver
from knowledge.models import CareProfile, KnowledgeSource
from knowledge.rag.contracts import AnswerClaim, AnswerResult
from knowledge.selection import SESSION_KEY

from .test_uploads import synthetic_pdf


def pdf(name="visit.pdf"):
    return SimpleUploadedFile(name, synthetic_pdf(), content_type="application/pdf")


@override_settings(DOCUMENT_INDEXING_MODE="queued")
class ProfileSelectionTests(TestCase):
    def setUp(self):
        self.rosa_client, self.walt_client, self.sam_client, self.carer = Client(), Client(), Client(), Client()
        register(self.rosa_client, "rosa", "Rosa Synthetic")
        register(self.walt_client, "walt", "Walt Synthetic")
        register(self.sam_client, "sam", "Sam Synthetic")
        register_caregiver(self.carer, "carl")
        self.rosa = CareProfile.objects.get(owner__username="rosa")
        self.walt = CareProfile.objects.get(owner__username="walt")
        self.sam = CareProfile.objects.get(owner__username="sam")
        KnowledgeSource.objects.create(care_profile=self.rosa, title="Rosa cardiology note", content="Rosa only")
        KnowledgeSource.objects.create(care_profile=self.walt, title="Walt pharmacy list", content="Walt only")
        KnowledgeSource.objects.create(care_profile=self.sam, title="Sam private note", content="Sam only")
        for client in (self.rosa_client, self.walt_client):
            client.post("/accounts/caregivers/", {"username": "carl"})

    def chat(self, profile):
        return f"/care-profiles/{profile.pk}/chat/"

    def switch(self, profile, next_url="/documents/"):
        """The Home list's "Documents" button for a patient."""
        return self.carer.post("/care-profiles/select/", {"profile": profile.pk, "next": next_url})

    def revoke(self, owner_client, profile):
        access = CaregiverAccess.objects.get(care_profile=profile)
        owner_client.post(f"/accounts/caregivers/{access.pk}/revoke/")

    def test_selector_lists_only_patients_who_granted_access(self):
        home = self.carer.get("/")
        self.assertEqual([p.pk for p in home.context["care_selection"].profiles], [self.rosa.pk, self.walt.pk])
        # Patients are chosen from the Home list, not a dropdown.
        self.assertNotContains(home, "<select")
        for profile in (self.rosa, self.walt):
            self.assertContains(home, f'href="{self.chat(profile)}"')
            self.assertContains(home, f'name="profile" value="{profile.pk}"')
        self.assertNotContains(home, "Sam Synthetic")
        self.assertNotContains(home, f'value="{self.sam.pk}"')
        # With two patients nothing is chosen for the caregiver.
        self.assertContains(home, "No patient selected")
        documents = self.carer.get("/documents/")
        self.assertContains(documents, "Choose a patient on the")
        self.assertContains(documents, 'href="/">Choose a patient</a>')
        self.assertNotContains(documents, "Rosa cardiology note")
        self.assertNotContains(documents, "Walt pharmacy list")

    @patch("knowledge.chat_views.answer_question")
    def test_switching_between_two_patients_never_mixes_records(self, service):
        service.return_value = AnswerResult("answered", claims=(AnswerClaim("Synthetic answer.", ()),))

        # Select Rosa: documents, uploads and the Chat link follow her.
        self.assertRedirects(self.switch(self.rosa), "/documents/")
        page = self.carer.get("/documents/")
        self.assertContains(page, "Patient: <strong>Rosa Synthetic</strong>", html=False)
        self.assertContains(page, "Rosa cardiology note")
        self.assertNotContains(page, "Walt pharmacy list")
        self.assertEqual(list(page.context["form"].fields["care_profile"].queryset), [self.rosa])
        self.assertContains(page, "Uploading to <strong>Rosa Synthetic</strong>", html=False)
        self.assertContains(page, f'type="hidden" name="care_profile" value="{self.rosa.pk}"')
        self.assertNotContains(page, "<select")
        self.assertContains(page, f'href="{self.chat(self.rosa)}"')
        self.assertNotContains(page, f'href="{self.chat(self.walt)}"')
        self.assertRedirects(self.carer.post("/upload/", {"care_profile": self.rosa.pk, "document": pdf("rosa.pdf")}),
                             "/documents/", fetch_redirect_response=False)
        self.carer.post(self.chat(self.rosa), {"question": "Rosa's visit?"})
        service.assert_called_once_with(self.rosa.pk, "Rosa's visit?")

        # Rosa's chat names her and links back Home to change patient.
        chat = self.carer.get(self.chat(self.rosa))
        self.assertContains(chat, "Patient: <strong>Rosa Synthetic</strong>", html=False)
        self.assertContains(chat, 'href="/">Change patient</a>', html=False)
        self.assertNotContains(chat, "<select")

        # Switch the way a caregiver would: Home, then Walt's "Ask a question".
        home = self.carer.get("/")
        self.assertContains(home, "Selected patient")
        chat = self.carer.get(self.chat(self.walt))
        self.assertEqual(self.carer.session[SESSION_KEY], self.walt.pk)
        self.assertContains(chat, "Patient: <strong>Walt Synthetic</strong>", html=False)
        self.assertNotContains(chat, "Rosa's visit?")
        self.assertNotContains(chat, "Synthetic answer.")
        service.reset_mock()
        self.carer.post(self.chat(self.walt), {"question": "Walt's pills?"})
        service.assert_called_once_with(self.walt.pk, "Walt's pills?")

        page = self.carer.get("/documents/")
        self.assertContains(page, "Walt pharmacy list")
        self.assertNotContains(page, "Rosa cardiology note")
        self.assertNotContains(page, "rosa")  # Rosa's upload stays with Rosa.
        # A stale form still naming Rosa is refused while Walt is selected.
        response = self.carer.post("/upload/", {"care_profile": self.rosa.pk, "document": pdf("late.pdf")})
        self.assertContains(response, "Uploads go to the selected patient", status_code=400)
        self.assertNotContains(response, "Hidden field", status_code=400)
        self.assertFalse(KnowledgeSource.objects.filter(source_reference="late.pdf").exists())
        self.carer.post("/upload/", {"care_profile": self.walt.pk, "document": pdf("walt.pdf")})
        self.assertEqual(set(self.rosa.sources.values_list("source_reference", flat=True)), {"", "rosa.pdf"})
        self.assertEqual(set(self.walt.sources.values_list("source_reference", flat=True)), {"", "walt.pdf"})

    def test_opening_a_chat_selects_that_patient(self):
        self.carer.get(self.chat(self.walt))
        self.assertEqual(self.carer.session[SESSION_KEY], self.walt.pk)
        self.assertContains(self.carer.get("/documents/"), "Walt pharmacy list")

    def test_pending_upload_preview_follows_the_selection(self):
        self.switch(self.rosa)
        self.carer.post("/upload/", {"care_profile": self.rosa.pk, "document": pdf("rosa.pdf")})
        self.switch(self.walt)
        # The preview queued for Rosa is not shown while Walt is selected.
        self.assertNotContains(self.carer.get("/documents/"), "November 18 at 10 AM")

    def test_cannot_select_a_profile_not_shared(self):
        self.switch(self.rosa)
        for value in (self.sam.pk, 999999, "abc", ""):
            response = self.carer.post("/care-profiles/select/", {"profile": value, "next": "/documents/"})
            self.assertEqual(response.status_code, 403)
            self.assertNotContains(response, "Sam Synthetic", status_code=403)
        self.assertEqual(self.carer.session[SESSION_KEY], self.rosa.pk)
        # Patients have no selector; signed-out users must sign in; GET is not allowed.
        self.assertEqual(self.sam_client.post("/care-profiles/select/", {"profile": self.rosa.pk}).status_code, 403)
        self.assertEqual(Client().post("/care-profiles/select/", {"profile": self.rosa.pk}).status_code, 302)
        self.assertEqual(self.carer.get("/care-profiles/select/").status_code, 405)

    def test_switch_never_redirects_off_site(self):
        self.assertRedirects(self.switch(self.rosa, "/"), "/")
        for next_url in ("https://evil.example/", "//evil.example/", "/admin/", "/nowhere/", self.chat(self.rosa)):
            self.assertRedirects(self.switch(self.rosa, next_url), "/", fetch_redirect_response=False)

    def test_tampered_session_is_ignored(self):
        session = self.carer.session
        session[SESSION_KEY] = self.sam.pk
        session.save()
        page = self.carer.get("/documents/")
        self.assertNotContains(page, "Sam Synthetic")
        self.assertNotContains(page, "Sam private note")
        self.assertNotIn(SESSION_KEY, self.carer.session)

    @patch("knowledge.chat_views.answer_question")
    def test_revoking_the_selected_profile(self, service):
        service.return_value = AnswerResult("answered", claims=(AnswerClaim("Synthetic answer.", ()),))
        self.switch(self.walt)
        self.assertContains(self.carer.get("/documents/"), "Walt pharmacy list")

        self.revoke(self.walt_client, self.walt)

        # Next request: the selection is dropped, the notice doesn't name Walt, and
        # the only remaining patient (Rosa) is shown instead.
        page = self.carer.get("/documents/")
        self.assertContains(page, "Your access to the patient you had selected was removed.")
        self.assertNotContains(page, "Walt")
        self.assertContains(page, "Patient: <strong>Rosa Synthetic</strong>", html=False)
        self.assertContains(page, "Rosa cardiology note")
        # The notice is shown once.
        self.assertNotContains(self.carer.get("/documents/"), "was removed")

        # Walt's chat and uploads are refused; the model is never asked.
        self.assertEqual(self.carer.get(self.chat(self.walt)).status_code, 403)
        response = self.carer.post(self.chat(self.walt), {"question": "Walt?"}, HTTP_X_RECORD_FRAGMENT="turn")
        self.assertContains(response, "You no longer have access", status_code=403)
        service.assert_not_called()
        response = self.carer.post("/upload/", {"care_profile": self.walt.pk, "document": pdf()})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.walt.sources.count(), 1)
        self.assertEqual(self.switch(self.walt).status_code, 403)

        # Revoking the last shared profile leaves a clear empty state.
        self.revoke(self.rosa_client, self.rosa)
        home = self.carer.get("/")
        self.assertContains(home, "Your access to the patient you had selected was removed.")
        self.assertContains(home, "No one has shared a care profile with you yet.")
        self.assertNotContains(home, "Rosa")
        documents = self.carer.get("/documents/")
        self.assertContains(documents, "No one has shared a care profile with you")
        self.assertNotContains(documents, "cardiology")
        self.assertNotIn(SESSION_KEY, self.carer.session)

    def test_revoking_selection_with_several_left_asks_to_choose(self):
        self.sam_client.post("/accounts/caregivers/", {"username": "carl"})
        self.switch(self.walt)
        self.revoke(self.walt_client, self.walt)
        page = self.carer.get("/documents/")
        self.assertContains(page, "Your access to the patient you had selected was removed.")
        self.assertContains(page, "No patient selected")
        self.assertContains(page, "Choose a patient on the")
        for title in ("Rosa cardiology note", "Walt pharmacy list", "Sam private note"):
            self.assertNotContains(page, title)

    def test_revoking_a_patient_not_selected_keeps_the_selection(self):
        self.switch(self.rosa)
        self.revoke(self.walt_client, self.walt)
        page = self.carer.get("/documents/")
        self.assertNotContains(page, "was removed")
        self.assertContains(page, "Patient: <strong>Rosa Synthetic</strong>", html=False)

    def test_patients_have_no_selector(self):
        page = self.rosa_client.get("/documents/")
        self.assertNotContains(page, "patient-bar")
        self.assertContains(page, "Rosa cardiology note")
        self.assertNotContains(page, "Walt pharmacy list")
