import logging
import re

from django.core.exceptions import ValidationError
from pypdf import PdfReader
from pypdf.errors import PyPdfError


logger = logging.getLogger(__name__)

MAX_UPLOAD_BYTES = 10 * 1024 * 1024
MAX_PAGES = 50
MAX_PAGE_CONTENT_BYTES = 2 * 1024 * 1024
MAX_TEXT_CHARACTERS = 200_000


def extract_pdf_text(document):
    if document.size > MAX_UPLOAD_BYTES:
        raise ValidationError("The PDF must be 10 MB or smaller.")

    document.seek(0)
    signature = document.read(5)
    document.seek(0)
    if signature != b"%PDF-":
        raise ValidationError("The file is not a valid PDF.")

    try:
        reader = PdfReader(document, strict=True)
        if reader.is_encrypted:
            raise ValidationError("Encrypted PDFs are not supported.")
        if len(reader.pages) > MAX_PAGES:
            raise ValidationError("The PDF must contain no more than 50 pages.")

        pages = []
        character_count = 0
        for page in reader.pages:
            contents = page.get_contents()
            if (
                contents is not None
                and len(contents.get_data()) > MAX_PAGE_CONTENT_BYTES
            ):
                raise ValidationError(
                    "This PDF is too complex to process. Upload a simpler PDF."
                )
            text = page.extract_text(
                extraction_mode="layout", layout_mode_strip_rotated=False
            ) or ""
            character_count += len(text)
            if character_count > MAX_TEXT_CHARACTERS:
                raise ValidationError(
                    "The PDF contains too much text. Upload a shorter PDF."
                )
            pages.append(text)
    except (
        PyPdfError,
        OSError,
        ValueError,
        TypeError,
        AttributeError,
        KeyError,
        IndexError,
        OverflowError,
        RecursionError,
        NotImplementedError,
    ) as exc:
        logger.warning("PDF parsing or extraction failed", exc_info=True)
        raise ValidationError(
            "This PDF could not be read. Upload an unencrypted, text-based PDF."
        ) from exc

    text = "\n\n".join(pages).replace("\x00", "")
    lines = [re.sub(r"[^\S\n]+", " ", line).strip() for line in text.splitlines()]
    content = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
    if not content:
        raise ValidationError(
            "This PDF contains no extractable text. "
            "Upload a text-based PDF rather than a scan."
        )
    return content
