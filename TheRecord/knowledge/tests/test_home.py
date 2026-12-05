from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from accounts.models import Account, CaregiverAccess
from knowledge.models import CareProfile


class HomeTests(TestCase):
    def setUp(self):
        self.lookalike = CareProfile.objects.create(display_name='[demo] Unexpected')
        self.demo = CareProfile.objects.create(display_name='[DEMO] Example — synthetic')
        self.staff = get_user_model().objects.create_user('home-staff', is_staff=True)

    def test_public_home_offers_sign_in_without_disclosing_profiles(self):
        response = self.client.get('/', follow=True)
        self.assertEqual(response.redirect_chain, [('/accounts/login/', 302)])
        self.assertContains(response, '/accounts/register/')
        self.assertNotContains(response, self.demo.display_name)
        self.assertNotContains(response, 'multipart/form-data')

    @override_settings(DEMO_CARE_PROFILE_ID='')
    def test_staff_home_links_only_to_demo_and_existing_uploads(self):
        CareProfile.objects.create(display_name='Other private profile')
        self.client.force_login(self.staff)
        response = self.client.get('/', follow=True)
        self.assertEqual(response.redirect_chain, [(f'/care-profiles/{self.demo.pk}/chat/', 302)])
        self.assertContains(response, '/documents/')
        self.assertNotContains(response, 'Other private profile')
        self.assertContains(self.client.get('/documents/'), 'multipart/form-data')

    @override_settings(DEMO_CARE_PROFILE_ID='99999')
    def test_missing_configured_profile_has_no_broken_chat_link(self):
        self.client.force_login(self.staff)
        response = self.client.get('/')
        self.assertContains(response, 'No demo profile is available')
        self.assertNotContains(response, '/care-profiles/')

    def test_configured_non_demo_profile_is_not_a_testing_default(self):
        private = CareProfile.objects.create(display_name='Private profile')
        self.client.force_login(self.staff)
        with self.settings(DEMO_CARE_PROFILE_ID=str(private.pk)):
            response = self.client.get('/')
        self.assertNotContains(response, 'Private profile')
        self.assertNotContains(response, f'/care-profiles/{private.pk}/chat/')

    def test_lowercase_demo_marker_is_not_selected(self):
        self.client.force_login(self.staff)
        with self.settings(DEMO_CARE_PROFILE_ID=str(self.lookalike.pk)):
            response = self.client.get('/')
        self.assertContains(response, 'No demo profile is available')
        self.assertNotContains(response, self.lookalike.display_name)

    def test_invalid_upload_keeps_staff_chat_navigation(self):
        self.client.force_login(self.staff)
        response = self.client.post('/upload/', {})
        self.assertEqual(response.status_code, 400)
        self.assertContains(response, f'/care-profiles/{self.demo.pk}/chat/', status_code=400)

    def test_shared_profile_is_a_default_only_when_unambiguous(self):
        user_model = get_user_model()
        caregiver = user_model.objects.create_user('caregiver')
        Account.objects.create(user=caregiver, account_type=Account.CAREGIVER)
        self.client.force_login(caregiver)
        for index in range(2):
            owner = user_model.objects.create_user(f'owner-{index}')
            profile = CareProfile.objects.create(owner=owner, display_name=f'Shared record {index}')
            CaregiverAccess.objects.create(care_profile=profile, caregiver=caregiver)
            if index == 0:
                self.assertRedirects(self.client.get('/'), f'/care-profiles/{profile.pk}/chat/')
        # With two, Home lists both so the caregiver chooses (US14).
        response = self.client.get('/')
        self.assertContains(response, 'Shared record 0')
        self.assertContains(response, 'Shared record 1')
        # The chat opened while only one was shared stays selected.
        self.assertContains(response, 'Patient: <strong>Shared record 0</strong>', html=False)

    def test_large_valid_profile_id_and_out_of_range_configuration(self):
        maximum = CareProfile.objects.create(pk=9223372036854775807, display_name='[DEMO] Large ID')
        self.client.force_login(self.staff)
        with self.settings(DEMO_CARE_PROFILE_ID=str(maximum.pk)):
            self.assertRedirects(self.client.get('/'), f'/care-profiles/{maximum.pk}/chat/')
        with self.settings(DEMO_CARE_PROFILE_ID='9223372036854775808'):
            self.assertContains(self.client.get('/'), 'No demo profile is available')
