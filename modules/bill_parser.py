import os
import re
import shutil
from pathlib import Path
from typing import Any, Dict, Optional, Tuple


DATE_PATTERN = r"(?:\d{1,2}[/-]\d{1,2}[/-]\d{2,4}|\d{4}-\d{1,2}-\d{1,2}|\d{1,2}[- ]?[A-Za-z]{3,9}[- ]?\d{2,4})"


def _configure_tesseract(pytesseract) -> None:
    if shutil.which("tesseract"):
        return
    candidates = []
    local_appdata = os.environ.get("LOCALAPPDATA")
    if local_appdata:
        candidates.append(Path(local_appdata) / "Programs" / "Tesseract-OCR" / "tesseract.exe")
    candidates.extend((
        Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
        / "Tesseract-OCR" / "tesseract.exe",
        Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"))
        / "Tesseract-OCR" / "tesseract.exe",
    ))
    for candidate in candidates:
        if candidate.is_file():
            pytesseract.pytesseract.tesseract_cmd = str(candidate)
            return


def _prepare_image_for_ocr(image):
    from PIL import Image, ImageEnhance, ImageOps

    image = ImageOps.grayscale(image)
    if image.width < 1000 and image.height > image.width:
        margin = int(image.width * 0.15)
        image = image.crop((margin, 0, image.width - margin, image.height))
        scale = max(2, int(1500 / image.width))
        image = image.resize(
            (image.width * scale, image.height * scale),
            Image.Resampling.LANCZOS,
        )
    return ImageEnhance.Contrast(ImageOps.autocontrast(image)).enhance(1.3)


def _normalize_reading_date(value: str) -> str:
    value = value.replace("O", "0").replace("o", "0").replace("I", "1").replace("l", "1")
    parts = re.split(r"([/-])", value)
    if len(parts) == 5 and len(parts[0]) <= 2 and parts[0].isdigit():
        if int(parts[0]) > 31 and parts[2].isdigit() and 1 <= int(parts[2]) <= 12:
            candidate_day = "0" + parts[0][-1]
            if int(candidate_day) <= 31:
                parts[0] = candidate_day
    return "".join(parts)


def _extract_reading_row(text: str, label_pattern: str):
    row_pattern = (
        r"\b(?:" + label_pattern
        + r")\b(?P<row>.*?)(?=\b(?:present|current|frevious|previous|prev(?:ious|[l1]ous)?|un[il1]ts|recorded|energy|fixed|customer|electricity)\b|$)"
    )
    fallback = (None, None)
    date_pattern = (
        r"([0-9OIl]{1,2})[/-]\s*([0-9OIl]{1,2})(?:\s*[0-9OIl])?[/ -]\s*([0-9OIl]{2,4})"
    )
    for row_match in re.finditer(row_pattern, text, re.IGNORECASE | re.DOTALL):
        row = row_match.group("row")
        date_match = re.search(date_pattern, row)
        reading_matches = re.findall(r"(?<!\d)\d{3,6}(?!\d)", row)
        reading = float(reading_matches[-1]) if reading_matches else None
        date = None
        if date_match:
            date = _normalize_reading_date(
                "{}/{}/{}".format(date_match.group(1), date_match.group(2), date_match.group(3))
            )
        if date and reading is not None:
            if reading >= 1000:
                return date, reading
        if reading is not None and fallback[1] is None:
            fallback = (date, reading)
    return fallback


PATTERNS = {
    "service_number": r"(?:USC|service\s*(?:no|number)|consumer\s*(?:no|number))\s*[:#-]?\s*([A-Z0-9/-]+)",
    "billing_month": r"(?:billing\s*month|bill\s*month|month\s*of\s*billing)\s*[:#-]?\s*((?:[A-Za-z]{3,9}[-\s]+\d{4})|(?:\d{4}[-/]\d{1,2})|(?:\d{1,2}[-/]\d{4}))",
    "bill_date": r"(?im)(?:bill\s*date|date\s*of\s*bill|^\s*dt)\b\s*[:#-]?\s*(" + DATE_PATTERN + ")",
    "period_start": r"(?:billing\s*(?:period|cycle)|period)\s*[:#-]?\s*(" + DATE_PATTERN + r")\s*(?:to|through|[-–])\s*" + DATE_PATTERN,
    "period_end": r"(?:billing\s*(?:period|cycle)|period)\s*[:#-]?\s*" + DATE_PATTERN + r"\s*(?:to|through|[-–])\s*(" + DATE_PATTERN + ")",
    "days": r"(?:billing\s*(?:period\s*)?days|days(?:\s*(?:of\s*)?billing)?|no\.?\s*of\s*days)\s*[:#-]?\s*(\d{1,3})",
    "previous_reading": r"(?:previous|frevious|prev(?:ious|[l1]ous)?\.?|last)\s*(?:meter\s*)?(?:reading|rdg\.?)\s*[:#-]?\s*([\d,]+(?:\.\d+)?)",
    "current_reading": r"(?:current|present|pres(?:ent)?|curr(?:ent)?)\s*(?:meter\s*)?(?:reading|rdg\.?)\s*[:#-]?\s*([\d,]+(?:\.\d+)?)",
    "meter_multiplier": r"(?:meter\s*(?:factor|multiplier)|meter\s*constant|m\.?\s*f\.?)\s*[:#-]?\s*([\d,]+(?:\.\d+)?)",
    "units": r"(?:billed\s*un[il1]ts|billed\s*consumption|un[il1]ts\s*(?:consumed|used)|consumption\s*un[il1]ts|consumption|un[il1]ts)\s*[:#-]?\s*([\d,]+(?:\.\d+)?[Oo@]?)",
    "amount": r"(?:total\s*(?:b[i1]ll\s*)?amount|net\s*(?:b[i1]ll\s*)?amount|amount\s*(?:due|payable)|b[i1]ll\s*amount|total\s*due|net\s*payable)\s*[:#-]?\s*[₹Rs.\s]*([\d,]+(?:\.\d{1,2})?)",
    "energy_charges": r"(?:energy\s*charges?|energy\s*cost)\s*[:#-]?\s*[₹Rs.\s]*([\d,]+(?:\.\d{1,2})?)",
    "fixed_charges": r"(?:fixed\s*charges?)\s*[:#-]?\s*[₹Rs.\s]*([\d,]+(?:\.\d{1,2})?)",
    "customer_charges": r"(?:customer\s*charges?)\s*[:#-]?\s*[₹Rs.\s]*([\d,]+(?:\.\d{1,2})?)",
    "duty": r"(?:electricity\s*duty|duty|tax(?:es)?)\s*[:#-]?\s*[₹Rs.\s]*([\d,]+(?:\.\d{1,2})?)",
    "arrears": r"(?:arrears?|outstanding\s*dues?)\s*[:#-]?\s*[₹Rs.\s]*([\d,]+(?:\.\d{1,2})?)",
    "adjustments": r"(?:adjustments?|adjustment\s*charges?)\s*[:#-]?\s*[₹Rs.\s]*([\d,]+(?:\.\d{1,2})?)",
    "other_charges": r"(?:(?:other|additional)\s*charges?)\s*[:#-]?\s*[₹Rs.\s]*([\d,]+(?:\.\d{1,2})?)",
}


def _extract_text(file_name: str, content: bytes) -> Tuple[str, Optional[str]]:
    suffix = file_name.lower().rsplit(".", 1)[-1] if "." in file_name else ""
    if suffix == "pdf":
        try:
            import pdfplumber
            from pdfminer.pdfexceptions import PDFException
            from pdfplumber.utils.exceptions import PdfminerException
            import io
            with pdfplumber.open(io.BytesIO(content)) as pdf:
                return "\n".join(page.extract_text() or "" for page in pdf.pages), None
        except ImportError:
            return "", "PDF extraction requires pdfplumber."
        except (OSError, ValueError, PDFException, PdfminerException):
            return "", "The PDF could not be read. Try another PDF or use Manual Entry."
    if suffix in ("png", "jpg", "jpeg", "tif", "tiff", "bmp"):
        try:
            from PIL import Image, ImageOps
            import io
            image = Image.open(io.BytesIO(content))
            image.load()
        except ImportError:
            return "", "Image extraction requires Pillow."
        except (OSError, ValueError):
            return "", "The selected image could not be decoded. Try another image."
        try:
            import pytesseract
        except ImportError:
            return "", "Image OCR requires pytesseract. Install the project requirements and restart the app."
        _configure_tesseract(pytesseract)
        try:
            prepared_image = _prepare_image_for_ocr(image)
            page_text = pytesseract.image_to_string(
                prepared_image, config="--oem 3 --psm 6")
            table_top = int(prepared_image.height * 0.43)
            table_bottom = int(prepared_image.height * 0.56)
            table_image = ImageOps.autocontrast(
                prepared_image.crop((0, table_top, prepared_image.width, table_bottom)))
            table_text = pytesseract.image_to_string(table_image, config="--psm 4")
            alternate_table_text = pytesseract.image_to_string(
                table_image, config="--psm 6")
            return table_text + "\n" + alternate_table_text + "\n" + page_text, None
        except pytesseract.pytesseract.TesseractNotFoundError:
            return "", (
                "Tesseract OCR is not installed or is not on PATH. Install Tesseract on this "
                "computer, restart the app, and retry."
            )
        except (OSError, RuntimeError, ValueError):
            return "", "The OCR engine could not process this image. Try a clearer, upright photo."
    return "", "Unsupported file type. Upload a PDF, JPG, JPEG, or PNG."


def parse_bill(file_name: str, content: bytes) -> Dict[str, Any]:
    """Best-effort text/OCR extraction. Missing OCR tooling returns a clear, editable empty result."""
    text, extraction_error = _extract_text(file_name, content)
    extracted: Dict[str, Any] = {}
    for field, pattern in PATTERNS.items():
        match = None
        for candidate in re.finditer(pattern, text, re.IGNORECASE):
            if field == "units":
                line_start = text.rfind("\n", 0, candidate.start()) + 1
                line_end = text.find("\n", candidate.end())
                line = text[line_start:line_end if line_end >= 0 else len(text)]
                if re.search(r"\bFY[- /]?\s*\d{4}", line, re.IGNORECASE):
                    continue
            match = candidate
            break
        if match:
            value = match.group(1).replace(",", "").strip()
            if field in ("service_number", "billing_month", "bill_date", "period_start", "period_end"):
                extracted[field] = value
            else:
                if file_name.lower().endswith((".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp")):
                    value = value.replace("@", "0").replace("O", "0").replace("o", "0")
                if re.fullmatch(r"\d+(?:\.\d+)?", value):
                    extracted[field] = float(value)

    for field, label_pattern, date_field in (
        ("current_reading", r"present|current", "period_end"),
        ("previous_reading", r"frevious|previous|prev(?:ious|[l1]ous)?\.?", "period_start"),
    ):
        row_date, row_reading = _extract_reading_row(text, label_pattern)
        if row_reading is not None:
            extracted.setdefault(field, row_reading)
        if row_date:
            extracted.setdefault(date_field, row_date)

    arrears_after = re.findall(
        r"\barrears?\s+after\s+" + DATE_PATTERN
        + r"\s*[:#-]?\s*[₹Rs.\s]*([\d,]+(?:\.\d{1,2})?)",
        text, re.IGNORECASE,
    )
    arrears_as_on = re.findall(
        r"\barrears?\s+as\s+on\s+" + DATE_PATTERN
        + r"\s*[:#-]?\s*[₹Rs.\s]*([\d,]+(?:\.\d{1,2})?)",
        text, re.IGNORECASE,
    )
    if arrears_after:
        extracted["arrears"] = float(arrears_after[-1].replace(",", ""))
    elif arrears_as_on:
        extracted["arrears"] = float(arrears_as_on[-1].replace(",", ""))

    if "other_charges" not in extracted:
        additional_charge_patterns = (
            r"PP\s*TRUEUP\s*Charges?",
            r"FSA\s*/?\s*FCA\s*Charges?",
            r"Surcharge",
            r"Interest\s+on\s+ED",
            r"Loss\s*/\s*Gain",
        )
        additional_total = 0.0
        found_additional = False
        for line in text.splitlines():
            for label_pattern in additional_charge_patterns:
                match = re.search(
                    r"^\s*" + label_pattern
                    + r"\s*[:#-]?\s*[₹Rs.\s]*([\d,]+(?:\.\d{1,2})?)",
                    line, re.IGNORECASE,
                )
                if match:
                    additional_total += float(match.group(1).replace(",", ""))
                    found_additional = True
                    break
        if found_additional:
            extracted["other_charges"] = additional_total

    extracted["text_available"] = bool(text.strip())
    extracted["text_preview"] = text.strip()[:1200]
    extracted["extraction_error"] = extraction_error
    return extracted
