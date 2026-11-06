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


class QuestionForm(forms.Form):
    question = forms.CharField(
        label="Your question", max_length=2000, strip=True,
        error_messages={"required": "Enter a question about the saved information.",
                        "max_length": "Keep your question within 2,000 characters."},
        widget=forms.Textarea(attrs={"rows": 2, "maxlength": 2000, "placeholder": "Ask a question…",
                                    "aria-describedby": "question-help question-errors"}),
    )
