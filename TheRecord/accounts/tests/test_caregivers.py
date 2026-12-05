from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings

from accounts.models import Account, CaregiverAccess
from knowledge.models import CareProfile, KnowledgeSource
from knowledge.rag.contracts import AnswerClaim, AnswerResult
from knowledge.tests.test_uploads import synthetic_pdf

from .test_accounts import register, register_caregiver


def pdf(name="visit.pdf"):
    return SimpleUploadedFile(name, synthetic_pdf(), content_type="application/pdf")


@override_settings(DOCUMENT_INDEXING_MODE="queued")
class CaregiverFlowTests(TestCase):
    """Owner grants, caregiver uses chat/uploads/previews, owner revokes, caregiver is blocked."""

    def setUp(self):
        self.owner = Client()
        self.caregiver = Client()
        self.stranger = Client()
        register(self.owner, "rosa", "Rosa Synthetic")
        register_caregiver(self.caregiver, "carl")
        register(self.stranger, "sam", "Sam Synthetic")
        self.profile = CareProfile.objects.get(owner__username="rosa")
        self.chat_url = f"/care-profiles/{self.profile.pk}/chat/"

    def grant(self, username="carl"):
        return self.owner.post("/accounts/caregivers/", {"username": username})

    @patch("knowledge.chat_views.answer_question")
    def test_complete_grant_use_revoke_flow(self, service):
        service.return_value = AnswerResult("answered", claims=(AnswerClaim("Synthetic answer.", ()),))

        # Before any grant the caregiver is refused and the chatbot is never called.
        self.assertEqual(self.caregiver.get(self.chat_url).status_code, 403)
        service.assert_not_called()

        # Owner grants access by username and sees the caregiver listed.
        self.assertRedirects(self.grant(), "/accounts/caregivers/", fetch_redirect_response=False)
        page = self.owner.get("/accounts/caregivers/")
        self.assertContains(page, "carl can now use your care profile.")
        self.assertContains(page, "Remove access for carl")

        # With one shared profile, the caregiver's Home opens it, and they can chat about it.
        shared = self.caregiver.get("/", follow=True)
        self.assertEqual(shared.redirect_chain, [(self.chat_url, 302)])
        self.assertContains(shared, "Rosa Synthetic")
        self.assertContains(self.caregiver.get(self.chat_url), "Rosa Synthetic")
        response = self.caregiver.post(self.chat_url, {"question": "When is the visit?"},
                                       HTTP_X_RECORD_FRAGMENT="turn")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Synthetic answer.")
        service.assert_called_once_with(self.profile.pk, "When is the visit?")

        # Caregiver can upload to the shared profile and preview the upload.
        documents = self.caregiver.get("/documents/")
        self.assertContains(documents, "Rosa Synthetic")
        self.assertEqual(list(documents.context["form"].fields["care_profile"].queryset), [self.profile])
        response = self.caregiver.post("/upload/", {"care_profile": self.profile.pk, "document": pdf()})
        self.assertRedirects(response, "/documents/", fetch_redirect_response=False)
        source = KnowledgeSource.objects.get(care_profile=self.profile)
        preview = self.caregiver.get("/documents/")
        self.assertContains(preview, "November 18 at 10 AM")
        self.assertContains(preview, self.chat_url)

        # Owner revokes while the caregiver is still signed in.
        access = CaregiverAccess.objects.get()
        self.assertRedirects(self.owner.post(f"/accounts/caregivers/{access.pk}/revoke/"),
                             "/accounts/caregivers/", fetch_redirect_response=False)
        page = self.owner.get("/accounts/caregivers/")
        self.assertContains(page, "carl no longer has access to your care profile.")
        self.assertContains(page, "No one else has access")
        service.reset_mock()

        # The caregiver's very next requests are refused.
        response = self.caregiver.get(self.chat_url)
        self.assertEqual(response.status_code, 403)
        self.assertNotContains(response, "Rosa Synthetic", status_code=403)
        response = self.caregiver.post(self.chat_url, {"question": "And now?"}, HTTP_X_RECORD_FRAGMENT="turn")
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response["X-Record-Fragment"], "turn")
        self.assertContains(response, 'data-success="false"', status_code=403)
        self.assertContains(response, "You no longer have access", status_code=403)
        service.assert_not_called()

        # A still-pending preview of the upload is not shown once access is gone.
        session = self.caregiver.session
        session["uploaded_source_id"] = source.pk
        session.save()
        preview = self.caregiver.get("/documents/")
        self.assertNotContains(preview, "November 18 at 10 AM")
        self.assertNotContains(preview, "Rosa Synthetic")
        response = self.caregiver.post("/upload/", {"care_profile": self.profile.pk, "document": pdf()})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.profile.sources.count(), 1)
        self.assertContains(self.caregiver.get("/documents/"), "No one has shared a care profile with you")
        self.assertNotContains(self.caregiver.get("/"), "Rosa Synthetic")

        # The owner's own chatbot and records are untouched.
        service.return_value = AnswerResult("answered", claims=(AnswerClaim("Still here.", ()),))
        self.assertContains(self.owner.post(self.chat_url, {"question": "When?"}), "Still here.")
        self.assertTrue(KnowledgeSource.objects.filter(pk=source.pk).exists())

    def test_access_is_per_profile(self):
        self.grant()
        # Carl's access to Rosa's profile does not open Sam's, nor give Sam anything.
        sam = CareProfile.objects.get(owner__username="sam")
        self.assertEqual(self.caregiver.get(f"/care-profiles/{sam.pk}/chat/").status_code, 403)
        self.assertEqual(self.stranger.get(self.chat_url).status_code, 403)
        self.assertNotContains(self.stranger.get("/", follow=True), "Rosa Synthetic")

    def test_grant_validation(self):
        get_user_model().objects.create_user("inactive", password="x", is_active=False)
        get_user_model().objects.create_user("staffless")  # created outside signup: no account type
        for username, error in [("nobody", "No registered user has that username"),
                                ("inactive", "No registered user has that username"),
                                ("rosa", "your own account"),
                                ("sam", "sam isn&#x27;t a caregiver account"),
                                ("staffless", "staffless isn&#x27;t a caregiver account"),
                                ("", "This field is required")]:
            response = self.grant(username)
            self.assertEqual(response.status_code, 400)
            self.assertContains(response, error, status_code=400)
        self.assertFalse(CaregiverAccess.objects.exists())
        self.grant()
        response = self.grant()
        self.assertContains(response, "carl already has access.", status_code=400)
        self.assertEqual(CaregiverAccess.objects.count(), 1)

    def test_only_owner_can_revoke(self):
        self.grant()
        access = CaregiverAccess.objects.get()
        url = f"/accounts/caregivers/{access.pk}/revoke/"
        self.assertEqual(self.caregiver.post(url).status_code, 404)
        self.assertEqual(self.stranger.post(url).status_code, 404)
        self.assertEqual(self.owner.get(url).status_code, 405)
        self.assertRedirects(Client().post(url), f"/accounts/login/?next={url}")
        self.assertTrue(CaregiverAccess.objects.filter(pk=access.pk).exists())

    def test_caregiver_cannot_manage_owners_profile(self):
        self.grant()
        # Caregivers can't grant anyone access, not even to a profile shared with them.
        response = self.caregiver.post("/accounts/caregivers/", {"username": "sam"})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(CaregiverAccess.objects.count(), 1)
        self.assertEqual(self.stranger.get(self.chat_url).status_code, 403)
        self.assertRedirects(self.caregiver.get("/accounts/caregivers/"), "/", fetch_redirect_response=False)
        access = CaregiverAccess.objects.get()
        self.assertEqual(self.caregiver.post(f"/accounts/caregivers/{access.pk}/revoke/").status_code, 404)

    def test_users_without_profile_cannot_grant(self):
        staff = Client()
        staff.force_login(get_user_model().objects.create_user("staff", is_staff=True))
        response = staff.get("/accounts/caregivers/")
        self.assertContains(response, "Only the owner of a care profile can manage its caregivers")
        self.assertNotContains(response, "Give access")
        self.assertEqual(staff.post("/accounts/caregivers/", {"username": "carl"}).status_code, 403)
        self.assertFalse(CaregiverAccess.objects.exists())

    def test_anonymous_is_sent_to_login(self):
        self.assertRedirects(Client().get("/accounts/caregivers/"),
                             "/accounts/login/?next=/accounts/caregivers/")

    def test_deactivated_or_deleted_caregiver_loses_access(self):
        self.grant()
        carl = get_user_model().objects.get(username="carl")
        carl.is_active = False
        carl.save()
        self.assertEqual(self.caregiver.get(self.chat_url).status_code, 403)
        carl.delete()
        self.assertFalse(CaregiverAccess.objects.exists())

    def test_signed_out_fragment_request_explains_itself(self):
        self.grant()
        self.caregiver.post("/accounts/logout/")
        response = self.caregiver.post(self.chat_url, {"question": "When?"}, HTTP_X_RECORD_FRAGMENT="turn")
        self.assertEqual(response.status_code, 403)
        self.assertContains(response, "Sign in again", status_code=403)
        self.assertNotContains(response, "Rosa Synthetic", status_code=403)


@override_settings(DOCUMENT_INDEXING_MODE="queued")
class StaffBypassTests(TestCase):
    """Staff keep the synthetic demo but never reach a user's profile without a grant."""

    def setUp(self):
        self.owner = Client()
        register(self.owner, "rosa", "[DEMO] Rosa Synthetic")
        self.owned = CareProfile.objects.get(owner__username="rosa")
        self.demo = CareProfile.objects.create(display_name="[DEMO] Example")
        self.staff_user = get_user_model().objects.create_user("staff", is_staff=True, is_superuser=True)
        Account.objects.create(user=self.staff_user, account_type=Account.CAREGIVER)
        self.staff = Client()
        self.staff.force_login(self.staff_user)

    @patch("knowledge.chat_views.answer_question")
    def test_staff_blocked_from_owned_profile_chat(self, service):
        url = f"/care-profiles/{self.owned.pk}/chat/"
        for method in (self.staff.get, self.staff.post):
            response = method(url, {"question": "When?"})
            self.assertEqual(response.status_code, 404)
            self.assertNotContains(response, "Rosa", status_code=404)
        service.assert_not_called()
        self.assertEqual(self.staff.get(f"/care-profiles/{self.demo.pk}/chat/").status_code, 200)

    def test_staff_home_ignores_user_named_demo_profile(self):
        with self.settings(DEMO_CARE_PROFILE_ID=""):
            response = self.staff.get("/", follow=True)
        self.assertContains(response, f"/care-profiles/{self.demo.pk}/chat/")
        self.assertNotContains(response, "Rosa")
        with self.settings(DEMO_CARE_PROFILE_ID=str(self.owned.pk)):
            self.assertContains(self.staff.get("/", follow=True), "No demo profile is available")

    def test_staff_cannot_upload_to_or_preview_owned_profile(self):
        source = KnowledgeSource.objects.create(care_profile=self.owned, title="Private", content="Private note")
        session = self.staff.session
        session["uploaded_source_id"] = source.pk
        session.save()
        page = self.staff.get("/documents/")
        self.assertContains(page, "[DEMO] Example")
        self.assertNotContains(page, "Rosa")
        self.assertNotContains(page, "Private note")
        response = self.staff.post("/upload/", {"care_profile": self.owned.pk, "document": pdf()})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.owned.sources.count(), 1)

    def test_staff_with_grant_gets_access_and_loses_it_on_revoke(self):
        self.owner.post("/accounts/caregivers/", {"username": "staff"})
        url = f"/care-profiles/{self.owned.pk}/chat/"
        self.assertEqual(self.staff.get(url).status_code, 200)
        CaregiverAccess.objects.get().delete()
        self.assertEqual(self.staff.get(url).status_code, 404)
