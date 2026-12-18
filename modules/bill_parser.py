import re
from typing import Any, Dict, Optional


PATTERNS = {
    "service_number": r"(?:USC|service\s*(?:no|number)|consumer\s*(?:no|number))\s*[:#-]?\s*([A-Z0-9/-]+)",
    "bill_date": r"(?:bill\s*date|date\s*of\s*bill)\s*[:#-]?\s*(\d{1,2}[/-]\d{1,2}[/-]\d{2,4})",
    "period_start": r"(?:billing\s*period|period)\s*[:#-]?\s*(\d{1,2}[/-]\d{1,2}[/-]\d{2,4})\s*(?:to|-|through)\s*\d{1,2}[/-]\d{1,2}[/-]\d{2,4}",
    "period_end": r"(?:billing\s*period|period)\s*[:#-]?\s*\d{1,2}[/-]\d{1,2}[/-]\d{2,4}\s*(?:to|-|through)\s*(\d{1,2}[/-]\d{1,2}[/-]\d{2,4})",
    "days": r"(?:billing\s*days|days\s*(?:of\s*)?billing)\s*[:#-]?\s*(\d{1,3})",
    "previous_reading": r"(?:previous|prev(?:ious)?\s*meter)\s*reading\s*[:#-]?\s*([\d,]+(?:\.\d+)?)",
    "current_reading": r"(?:current|present)\s*meter\s*reading\s*[:#-]?\s*([\d,]+(?:\.\d+)?)",
    "units": r"(?:billed\s*units|units\s*consumed|consumption)\s*[:#-]?\s*([\d,]+(?:\.\d+)?)",
    "amount": r"(?:total\s*(?:bill\s*)?amount|net\s*amount|amount\s*due)\s*[:#-]?\s*[₹Rs.\s]*([\d,]+(?:\.\d{1,2})?)",
    "energy_charges": r"(?:energy\s*charges?)\s*[:#-]?\s*[₹Rs.\s]*([\d,]+(?:\.\d{1,2})?)",
    "fixed_charges": r"(?:fixed\s*charges?)\s*[:#-]?\s*[₹Rs.\s]*([\d,]+(?:\.\d{1,2})?)",
    "customer_charges": r"(?:customer\s*charges?)\s*[:#-]?\s*[₹Rs.\s]*([\d,]+(?:\.\d{1,2})?)",
    "duty": r"(?:electricity\s*duty|duty|tax(?:es)?)\s*[:#-]?\s*[₹Rs.\s]*([\d,]+(?:\.\d{1,2})?)",
    "arrears": r"(?:arrears?)\s*[:#-]?\s*[₹Rs.\s]*([\d,]+(?:\.\d{1,2})?)",
    "adjustments": r"(?:adjustments?)\s*[:#-]?\s*[₹Rs.\s]*([\d,]+(?:\.\d{1,2})?)",
    "other_charges": r"(?:other\s*charges?)\s*[:#-]?\s*[₹Rs.\s]*([\d,]+(?:\.\d{1,2})?)",
}


def _extract_text(file_name: str, content: bytes) -> str:
    suffix = file_name.lower().rsplit(".", 1)[-1] if "." in file_name else ""
    if suffix == "pdf":
        try:
            import pdfplumber
            from pdfminer.pdfexceptions import PDFException
            from pdfplumber.utils.exceptions import PdfminerException
            import io
            with pdfplumber.open(io.BytesIO(content)) as pdf:
                return "\n".join(page.extract_text() or "" for page in pdf.pages)
        except ImportError:
            return ""
        except (OSError, ValueError, PDFException, PdfminerException):
            return ""
    if suffix in ("png", "jpg", "jpeg", "tif", "tiff", "bmp"):
        try:
            from PIL import Image
            import io
            image = Image.open(io.BytesIO(content))
            import pytesseract
            return pytesseract.image_to_string(image)
        except (ImportError, OSError, RuntimeError, ValueError):
            return ""
    return ""


def parse_bill(file_name: str, content: bytes) -> Dict[str, Any]:
    """Best-effort text/OCR extraction. Missing OCR tooling returns a clear, editable empty result."""
    text = _extract_text(file_name, content)
    extracted: Dict[str, Any] = {}
    for field, pattern in PATTERNS.items():
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            value = match.group(1).replace(",", "").strip()
            extracted[field] = float(value) if field != "service_number" and field != "bill_date" else value
    extracted["text_available"] = bool(text.strip())
    return extracted
