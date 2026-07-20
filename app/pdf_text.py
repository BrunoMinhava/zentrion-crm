"""
================================================================================
MODULE: pdf_text
================================================================================
Responsibility:
    Thin wrapper around pdfminer that turns a PDF's raw bytes into plain,
    whitespace-normalized text. Every PDF-consuming pipeline in the app
    (NEF parsing, invoice attachments, etc) goes through this one function.

Data flow:
    PDF bytes (email attachment / uploaded file) -> app.pdf_text.pdf_to_text()
    -> plain text -> app.nef_parser.parse_nef_text() / other text-based parsers

Depends on:
    - pdfminer.six (external)

Exposes:
    pdf_to_text()

Project: Zentrion CRM — portfolio/demo project
================================================================================
"""
import logging
from io import BytesIO

from pdfminer.high_level import extract_text

logger = logging.getLogger(__name__)


def pdf_to_text(pdf_bytes: bytes) -> str:
    """Pull plain text out of PDF bytes, with each line's whitespace collapsed.

    Args:
        pdf_bytes: raw bytes of a PDF file.

    Returns:
        Extracted text, one line per PDF line, internal whitespace squashed
        to single spaces and blank lines dropped. Returns "" if extraction
        fails for any reason (corrupt/encrypted/not-actually-a-PDF) — we
        never raise here on purpose. Downstream consumers like NEF
        classification just treat empty text as "no signal" rather than
        a hard error.
    """
    try:
        raw = extract_text(BytesIO(pdf_bytes)) or ""
        lines = []
        for line in raw.splitlines():
            cleaned = " ".join((line or "").split())
            if cleaned:
                lines.append(cleaned)
        return "\n".join(lines)
    except Exception:
        logger.warning("Failed to extract text from PDF bytes; returning empty string.", exc_info=True)
        return ""
