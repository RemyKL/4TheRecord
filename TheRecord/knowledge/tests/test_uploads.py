from io import BytesIO

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from pypdf import PdfWriter
from pypdf.generic import DictionaryObject, NameObject, DecodedStreamObject

from knowledge.models import CareProfile, KnowledgeSource


def synthetic_pdf():
    writer = PdfWriter()
    page = writer.add_blank_page(width=612, height=792)
    font = DictionaryObject({NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"), NameObject("/BaseFont"): NameObject("/Helvetica")})
    page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})})
    stream = DecodedStreamObject()
    stream.set_data(b"BT /F1 12 Tf 72 720 Td (Synthetic follow-up: November 18 at 10 AM.) Tj ET")
    page[NameObject("/Contents")] = stream
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


@override_settings(DOCUMENT_INDEXING_MODE="queued")
class UploadRegressionTests(TestCase):
    def setUp(self):
        self.client.force_login(get_user_model().objects.create_user("upload-staff", is_staff=True))

    def test_real_pdf_upload_keeps_extracted_text_and_preview(self):
        profile = CareProfile.objects.create(display_name="Synthetic upload")
        document = SimpleUploadedFile("appointment.pdf", synthetic_pdf(), content_type="application/pdf")
        response = self.client.post("/upload/", {"care_profile": profile.pk, "document": document}, follow=True)
        self.assertEqual(response.status_code, 200)
        source = KnowledgeSource.objects.get()
        self.assertEqual(source.care_profile, profile)
        self.assertIn("November 18 at 10 AM", source.content)
        self.assertContains(response, "November 18 at 10 AM")
        self.assertFalse(source.chunks.exists())

    def test_invalid_pdf_is_not_saved(self):
        profile = CareProfile.objects.create(display_name="Synthetic upload")
        document = SimpleUploadedFile("bad.pdf", b"not pdf", content_type="application/pdf")
        response = self.client.post("/upload/", {"care_profile": profile.pk, "document": document})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(KnowledgeSource.objects.count(), 0)
