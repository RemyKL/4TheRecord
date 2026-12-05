from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import Client, TestCase, TransactionTestCase

from accounts.models import Account, CaregiverAccess
from knowledge.access import accessible_profiles, paused_shared_profiles, shared_profiles
from knowledge.models import CareProfile, KnowledgeSource

from .test_accounts import PASSWORD, register, register_caregiver


class SignupTests(TestCase):
    def test_choice_page_links_both_signups(self):
        page = self.client.get("/accounts/register/")
        self.assertContains(page, 'href="/accounts/register/patient/"')
        self.assertContains(page, 'href="/accounts/register/caregiver/"')
        self.assertEqual(self.client.post("/accounts/register/", {}).status_code, 405)

    def test_patient_signup_creates_profile_and_patient_navigation(self):
        self.assertRedirects(register(self.client, "rosa", "Rosa Synthetic"), "/", fetch_redirect_response=False)
        user = get_user_model().objects.get(username="rosa")
        self.assertEqual(user.account.account_type, Account.PATIENT)
        self.assertEqual(user.care_profile.display_name, "Rosa Synthetic")
        # Home opens the patient's own chat.
        home = self.client.get("/", follow=True)
        self.assertEqual(home.redirect_chain, [(f"/care-profiles/{user.care_profile.pk}/chat/", 302)])
        self.assertContains(home, "Patient account")
        self.assertContains(home, 'href="/accounts/caregivers/"')
        self.assertContains(home, f"/care-profiles/{user.care_profile.pk}/chat/")
        self.assertContains(self.client.get("/accounts/caregivers/"), "Give access")

    def test_caregiver_signup_has_no_profile_and_caregiver_navigation(self):
        page = self.client.get("/accounts/register/caregiver/")
        self.assertNotContains(page, "display_name")
        # A posted name is ignored: caregivers never get a profile at signup.
        self.assertRedirects(register_caregiver(self.client, "carl", display_name="Carl Synthetic"), "/")
        user = get_user_model().objects.get(username="carl")
        self.assertEqual(user.account.account_type, Account.CAREGIVER)
        self.assertFalse(CareProfile.objects.exists())
        home = self.client.get("/")
        self.assertContains(home, "Caregiver account")
        self.assertContains(home, "Shared with you")
        self.assertContains(home, "Give your username, <strong>carl</strong>")
        self.assertNotContains(home, 'href="/accounts/caregivers/"')
        self.assertNotContains(home, "/chat/")
        self.assertNotContains(home, "Upload a document")
        self.assertRedirects(self.client.get("/accounts/caregivers/"), "/")
        self.assertEqual(self.client.post("/accounts/caregivers/", {"username": "x"}).status_code, 403)

    def test_invalid_signups_create_nothing(self):
        self.assertEqual(register_caregiver(self.client, password2="different").status_code, 400)
        self.assertEqual(register(self.client, name="  ").status_code, 400)
        self.assertFalse(get_user_model().objects.exists())
        self.assertFalse(Account.objects.exists())
        self.assertFalse(CareProfile.objects.exists())

    def test_caregiver_signs_in_again(self):
        register_caregiver(self.client)
        self.client.post("/accounts/logout/")
        self.assertRedirects(self.client.post("/accounts/login/", {"username": "carl", "password": PASSWORD}), "/")
        self.assertContains(self.client.get("/"), "Caregiver account")


class GrantRevokeTests(TestCase):
    def setUp(self):
        self.patient, self.carer, self.other_patient = Client(), Client(), Client()
        register(self.patient, "rosa", "Rosa Synthetic")
        register_caregiver(self.carer, "carl")
        register(self.other_patient, "walt", "Walt Synthetic")
        self.profile = CareProfile.objects.get(owner__username="rosa")

    def test_grant_shows_profile_on_caregiver_home_and_revoke_removes_it(self):
        self.assertNotContains(self.carer.get("/"), "Rosa Synthetic")
        self.assertRedirects(self.patient.post("/accounts/caregivers/", {"username": "carl"}),
                             "/accounts/caregivers/", fetch_redirect_response=False)
        # One shared profile: Home opens it directly.
        home = self.carer.get("/", follow=True)
        self.assertEqual(home.redirect_chain, [(f"/care-profiles/{self.profile.pk}/chat/", 302)])
        self.assertContains(home, "Patient: <strong>Rosa Synthetic</strong>", html=False)
        self.assertEqual(self.carer.get(f"/care-profiles/{self.profile.pk}/chat/").status_code, 200)

        access = CaregiverAccess.objects.get()
        self.patient.post(f"/accounts/caregivers/{access.pk}/revoke/")
        self.assertFalse(CaregiverAccess.objects.exists())
        self.assertNotContains(self.carer.get("/"), "Rosa Synthetic")
        self.assertEqual(self.carer.get(f"/care-profiles/{self.profile.pk}/chat/").status_code, 403)

    def test_patients_cannot_be_granted_access(self):
        response = self.patient.post("/accounts/caregivers/", {"username": "walt"})
        self.assertContains(response, "walt isn&#x27;t a caregiver account", status_code=400)
        self.assertFalse(CaregiverAccess.objects.exists())

    def test_grant_row_to_non_caregiver_opens_nothing(self):
        # Even a row written directly (admin, old data) can't let a patient into another profile.
        walt = get_user_model().objects.get(username="walt")
        CaregiverAccess.objects.create(care_profile=self.profile, caregiver=walt)
        self.assertNotIn(self.profile, accessible_profiles(walt))
        self.assertEqual(self.other_patient.get(f"/care-profiles/{self.profile.pk}/chat/").status_code, 403)


class AccountRuleTests(TestCase):
    def test_caregiver_cannot_own_a_profile(self):
        carer = get_user_model().objects.create_user("carl")
        Account.objects.create(user=carer, account_type=Account.CAREGIVER)
        with self.assertRaises(ValidationError):
            CareProfile.objects.create(owner=carer, display_name="Not allowed")
        demo = CareProfile.objects.create(display_name="[DEMO] Example")
        demo.owner = carer
        with self.assertRaises(ValidationError):
            demo.save()
        self.assertFalse(CareProfile.objects.filter(owner=carer).exists())

    def test_profile_owner_cannot_become_caregiver(self):
        register(self.client)
        account = Account.objects.get()
        account.account_type = Account.CAREGIVER
        with self.assertRaises(ValidationError):
            account.save()
        self.assertEqual(Account.objects.get().account_type, Account.PATIENT)


class AccountTypeMigrationTests(TransactionTestCase):
    """0002 classifies existing users without deleting any user, profile, record or grant."""

    before = [("accounts", "0001_initial")]
    after = [("accounts", "0002_account")]

    def migrate(self, targets):
        executor = MigrationExecutor(connection)
        executor.loader.build_graph()
        executor.migrate(targets)

    def setUp(self):
        self.migrate(self.before)
        users = get_user_model().objects
        self.owner = users.create_user("owner")            # patient only
        self.dual = users.create_user("dual")              # owns a profile and cares for owner
        self.helper = users.create_user("helper")          # caregiver only
        self.admin = users.create_user("admin", is_staff=True)  # neither
        # bulk_create skips the save signal, which needs the account table 0002 adds.
        self.owned, self.dual_profile = CareProfile.objects.bulk_create([
            CareProfile(owner=self.owner, display_name="Owner Synthetic"),
            CareProfile(owner=self.dual, display_name="Dual Synthetic"),
        ])
        KnowledgeSource.objects.create(care_profile=self.dual_profile, title="Note", content="Synthetic note")
        for profile, user in [(self.owned, self.dual), (self.owned, self.helper), (self.dual_profile, self.helper)]:
            CaregiverAccess.objects.create(care_profile=profile, caregiver=user)

    def tearDown(self):
        executor = MigrationExecutor(connection)
        executor.migrate(executor.loader.graph.leaf_nodes())

    def test_forward_classifies_and_keeps_everything(self):
        self.migrate(self.after)
        types = dict(Account.objects.values_list("user__username", "account_type"))
        self.assertEqual(types, {"owner": "patient", "dual": "patient", "helper": "caregiver", "admin": "caregiver"})

        # Nothing was deleted.
        self.assertEqual(get_user_model().objects.count(), 4)
        self.assertEqual(CareProfile.objects.count(), 2)
        self.assertEqual(KnowledgeSource.objects.filter(care_profile=self.dual_profile).count(), 1)
        self.assertEqual(CaregiverAccess.objects.count(), 3)

        # The caregiver keeps both grants; the dual account keeps its own profile.
        self.assertCountEqual(shared_profiles(self.helper), [self.owned, self.dual_profile])
        self.assertEqual(list(accessible_profiles(self.dual)), [self.dual_profile])
        # The dual account's grant to someone else's profile is kept but paused.
        paused = CaregiverAccess.objects.paused().get()
        self.assertEqual((paused.caregiver, paused.care_profile), (self.dual, self.owned))
        self.assertEqual(list(paused_shared_profiles(self.dual)), [self.owned])

        owner_client = Client()
        owner_client.force_login(self.owner)
        page = owner_client.get("/accounts/caregivers/")
        self.assertContains(page, "Access paused")
        self.assertContains(page, "Remove access for dual")
        dual_client = Client()
        dual_client.force_login(self.dual)
        self.assertContains(dual_client.get("/accounts/caregivers/"), "that access is paused")

    def test_reverse_restores_previous_access(self):
        self.migrate(self.after)
        self.migrate(self.before)
        with connection.cursor() as cursor:
            cursor.execute("SELECT COUNT(*) FROM accounts_caregiveraccess")
            self.assertEqual(cursor.fetchone()[0], 3)
        self.assertNotIn("accounts_account", connection.introspection.table_names())
