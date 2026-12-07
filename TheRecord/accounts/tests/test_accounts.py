from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db.models import ProtectedError
from django.test import TestCase, override_settings

from knowledge.models import CareProfile
from knowledge.rag.contracts import AnswerResult
from knowledge.tests.test_uploads import synthetic_pdf
from django.core.files.uploadedfile import SimpleUploadedFile

PASSWORD = "a-Long-synthetic-passphrase-91"


def register(client, username="rosa", name="Rosa Synthetic", kind="patient", **extra):
    data = {"username": username, "password1": PASSWORD, "password2": PASSWORD}
    if kind == "patient":
        data["display_name"] = name
    data.update(extra)
    return client.post(f"/accounts/register/{kind}/", data)


def register_caregiver(client, username="carl", **extra):
    return register(client, username, kind="caregiver", **extra)


class RegistrationTests(TestCase):
    def test_register_creates_owned_profile_and_signs_in(self):
        response = register(self.client)
        self.assertRedirects(response, "/", fetch_redirect_response=False)
        user = get_user_model().objects.get(username="rosa")
        self.assertFalse(user.is_staff)
        self.assertEqual(user.care_profile.display_name, "Rosa Synthetic")
        self.assertEqual(int(self.client.session["_auth_user_id"]), user.pk)
        home = self.client.get("/", follow=True)
        self.assertContains(home, "Rosa Synthetic")
        self.assertContains(home, f"/care-profiles/{user.care_profile.pk}/chat/")

    def test_invalid_registration_creates_nothing(self):
        response = register(self.client, password2="different")
        self.assertEqual(response.status_code, 400)
        self.assertFalse(get_user_model().objects.exists())
        self.assertFalse(CareProfile.objects.exists())
        response = register(self.client, name="   ")
        self.assertEqual(response.status_code, 400)
        self.assertFalse(CareProfile.objects.exists())

    def test_duplicate_username_rejected(self):
        register(self.client)
        self.client.logout()
        response = register(self.client, name="Someone else")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(CareProfile.objects.count(), 1)

    def test_signed_in_user_is_sent_home(self):
        register(self.client)
        for url in ("/accounts/register/", "/accounts/register/patient/", "/accounts/register/caregiver/"):
            self.assertRedirects(self.client.get(url), "/", fetch_redirect_response=False)
        self.assertRedirects(self.client.get("/accounts/login/"), "/", fetch_redirect_response=False)


class LoginLogoutTests(TestCase):
    def setUp(self):
        register(self.client)
        self.client.logout()

    def test_login_and_logout(self):
        self.assertEqual(self.client.get("/accounts/login/").status_code, 200)
        response = self.client.post("/accounts/login/", {"username": "rosa", "password": PASSWORD})
        self.assertRedirects(response, "/", fetch_redirect_response=False)
        self.assertContains(self.client.get("/", follow=True), "Sign out")
        response = self.client.post("/accounts/logout/")
        self.assertRedirects(response, "/", fetch_redirect_response=False)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_login_honours_safe_next(self):
        profile = CareProfile.objects.get()
        url = f"/care-profiles/{profile.pk}/chat/"
        response = self.client.post(f"/accounts/login/?next={url}",
                                    {"username": "rosa", "password": PASSWORD, "next": url})
        self.assertRedirects(response, url)
        response = self.client.post("/accounts/login/", {"username": "rosa", "password": PASSWORD,
                                                         "next": "https://evil.example/"})
        self.assertRedirects(response, "/", fetch_redirect_response=False)

    def test_wrong_password(self):
        response = self.client.post("/accounts/login/", {"username": "rosa", "password": "nope"})
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_logout_requires_post(self):
        self.client.post("/accounts/login/", {"username": "rosa", "password": PASSWORD})
        self.assertEqual(self.client.get("/accounts/logout/").status_code, 405)
        self.assertIn("_auth_user_id", self.client.session)


@override_settings(DOCUMENT_INDEXING_MODE="queued")
class OwnershipTests(TestCase):
    def setUp(self):
        register(self.client, "rosa", "Rosa Synthetic")
        self.client.logout()
        register(self.client, "walt", "Walt Synthetic")
        self.rosa = CareProfile.objects.get(owner__username="rosa")
        self.walt = CareProfile.objects.get(owner__username="walt")
        self.demo = CareProfile.objects.create(display_name="[DEMO] Example")

    @patch("knowledge.chat_views.answer_question")
    def test_owner_reaches_only_own_profile(self, service):
        service.return_value = AnswerResult("insufficient_evidence")
        self.assertEqual(self.client.get(f"/care-profiles/{self.walt.pk}/chat/").status_code, 200)
        self.client.post(f"/care-profiles/{self.walt.pk}/chat/", {"question": "When?"})
        service.assert_called_once_with(self.walt.pk, "When?")
        service.reset_mock()
        for profile_id in (self.rosa.pk, self.demo.pk, 999999):
            for method in (self.client.get, self.client.post):
                response = method(f"/care-profiles/{profile_id}/chat/", {"question": "When?"})
                self.assertEqual(response.status_code, 403)
                self.assertNotContains(response, "Rosa Synthetic", status_code=403)
        service.assert_not_called()

    def test_home_shows_own_profile_not_demo(self):
        response = self.client.get("/", follow=True)
        self.assertContains(response, "Walt Synthetic")
        self.assertNotContains(response, "Rosa Synthetic")
        self.assertNotContains(response, "Staff demo")
        self.assertNotContains(response, f"/care-profiles/{self.demo.pk}/")

    def test_upload_limited_to_own_profile(self):
        page = self.client.get("/documents/")
        self.assertContains(page, "Walt Synthetic")
        self.assertNotContains(page, "Rosa Synthetic")
        self.assertNotContains(page, "[DEMO] Example")
        document = SimpleUploadedFile("note.pdf", synthetic_pdf(), content_type="application/pdf")
        response = self.client.post("/upload/", {"care_profile": self.rosa.pk, "document": document})
        self.assertEqual(response.status_code, 400)
        self.assertFalse(self.rosa.sources.exists())
        document = SimpleUploadedFile("note.pdf", synthetic_pdf(), content_type="application/pdf")
        response = self.client.post("/upload/", {"care_profile": self.walt.pk, "document": document})
        self.assertRedirects(response, "/documents/")
        self.assertTrue(self.walt.sources.exists())

    def test_anonymous_upload_requires_login(self):
        self.client.logout()
        self.assertRedirects(self.client.post("/upload/", {}), "/accounts/login/?next=/upload/",
                             fetch_redirect_response=False)
        self.assertRedirects(self.client.get("/documents/"), "/accounts/login/?next=/documents/")

    def test_deleting_owner_does_not_orphan_records(self):
        with self.assertRaises(ProtectedError):
            self.walt.owner.delete()
