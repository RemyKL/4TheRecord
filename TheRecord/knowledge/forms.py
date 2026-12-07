from django import forms
from django.core.validators import FileExtensionValidator

from .access import accessible_profiles
from .models import CareProfile
from .uploads import extract_pdf_text


class DocumentUploadForm(forms.Form):
    care_profile = forms.ModelChoiceField(
        queryset=CareProfile.objects.none(),
        label="Care profile",
        empty_label="Select a care profile",
    )
    document = forms.FileField(
        label="PDF document",
        validators=[FileExtensionValidator(allowed_extensions=["pdf"])],
        widget=forms.ClearableFileInput(attrs={"accept": ".pdf,application/pdf"}),
        help_text="Text-based PDF only. Maximum 10 MB and 50 pages.",
    )

    def __init__(self, *args, user, selection=None, **kwargs):
        """``selection`` (a caregiver's ``Selection``) limits uploads to the selected patient."""
        super().__init__(*args, **kwargs)
        profiles = accessible_profiles(user).order_by("display_name", "pk")
        if selection is not None:
            selected = selection.profile
            profiles = profiles.filter(pk=selected.pk) if selected else profiles.none()
            field = self.fields["care_profile"]
            field.empty_label = None
            # No dropdown: the page names the selected patient and the server checks it.
            field.widget = forms.HiddenInput()
            field.error_messages["invalid_choice"] = (
                "Uploads go to the selected patient, and that changed or is no longer shared with you. "
                "Check the patient shown above and upload again."
            )
        self.fields["care_profile"].queryset = profiles
        if profiles.count() == 1:
            self.fields["care_profile"].initial = profiles.get()

    def clean(self):
        cleaned = super().clean()
        if isinstance(self.fields["care_profile"].widget, forms.HiddenInput) and "care_profile" in self._errors:
            # Show a hidden field's error as a form message, not "(Hidden field care_profile) …".
            self.add_error(None, list(self._errors.pop("care_profile")))
        return cleaned

    def clean_document(self):
        document = self.cleaned_data["document"]
        self.extracted_text = extract_pdf_text(document)
        return document


class QuestionForm(forms.Form):
    question = forms.CharField(
        label="Your question", max_length=2000, strip=True,
        error_messages={"required": "Enter a question about the saved information.",
                        "max_length": "Keep your question within 2,000 characters."},
        widget=forms.Textarea(attrs={"rows": 2, "maxlength": 2000, "placeholder": "Ask a question…",
                                    "aria-describedby": "question-help question-errors"}),
    )
