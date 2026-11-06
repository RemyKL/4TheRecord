from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import UserCreationForm
from django.db import transaction

from knowledge.models import CareProfile


class RegistrationForm(UserCreationForm):
    """Creates an older adult's account together with the care profile they own."""

    display_name = forms.CharField(
        label="Your name",
        max_length=255,
        strip=True,
        help_text="Shown on your care profile.",
    )

    class Meta(UserCreationForm.Meta):
        fields = ("display_name", "username")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].widget.attrs.pop("autofocus", None)
        self.fields["display_name"].widget.attrs.update(autofocus=True, autocomplete="name")

    @transaction.atomic
    def save(self, commit=True):
        if not commit:
            raise ValueError("RegistrationForm must be saved with commit=True.")
        user = super().save(commit=True)
        CareProfile.objects.create(owner=user, display_name=self.cleaned_data["display_name"])
        return user


class CaregiverGrantForm(forms.Form):
    username = forms.CharField(
        label="Caregiver's username",
        max_length=150,
        strip=True,
        help_text="They need a 4TheRecord account already.",
        widget=forms.TextInput(attrs={"autocapitalize": "none", "autocomplete": "off", "spellcheck": "false"}),
    )

    def __init__(self, *args, profile, **kwargs):
        super().__init__(*args, **kwargs)
        self.profile = profile

    def clean_username(self):
        username = self.cleaned_data["username"]
        caregiver = get_user_model().objects.filter(username=username, is_active=True).first()
        if caregiver is None:
            raise forms.ValidationError("No registered user has that username. Check the spelling.")
        if caregiver.pk == self.profile.owner_id:
            raise forms.ValidationError("That's your own account. You already have access.")
        if self.profile.caregiver_access.filter(caregiver=caregiver).exists():
            raise forms.ValidationError(f"{caregiver.username} already has access.")
        self.caregiver = caregiver
        return username
