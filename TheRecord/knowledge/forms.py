from django import forms
from django.core.validators import FileExtensionValidator

from .models import CareProfile
from .uploads import extract_pdf_text


class DocumentUploadForm(forms.Form):
    care_profile = forms.ModelChoiceField(
        queryset=CareProfile.objects.order_by("display_name", "pk"),
        label="Care profile",
        empty_label="Select a care profile",
    )
    document = forms.FileField(
        label="PDF document",
        validators=[FileExtensionValidator(allowed_extensions=["pdf"])],
        widget=forms.ClearableFileInput(attrs={"accept": ".pdf,application/pdf"}),
        help_text="Text-based PDF only. Maximum 10 MB and 50 pages.",
    )

    def clean_document(self):
        document = self.cleaned_data["document"]
        self.extracted_text = extract_pdf_text(document)
        return document
