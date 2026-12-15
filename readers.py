from pathlib import Path
from typing import Optional

import pdfplumber
from openpyxl import load_workbook


IMAGE_STUB_REASON = "photo source: needs OCR or a vision model"
PDF_STUB_REASON = "pdf source: no extractable text"


def read_rfq(path: str | Path) -> tuple[Optional[str], Optional[str]]:
    file_path = Path(path)
    suffix = file_path.suffix.lower()

    if suffix in {".png", ".jpg", ".jpeg"}:
        return None, IMAGE_STUB_REASON

    if suffix == ".pdf":
        with pdfplumber.open(file_path) as pdf:
            page_text = [page.extract_text() or "" for page in pdf.pages]
        text = "\n".join(page.strip() for page in page_text if page.strip())
        if text:
            return text, None
        return None, PDF_STUB_REASON

    if suffix in {".xlsx", ".xlsm", ".xltx", ".xltm"}:
        workbook = load_workbook(file_path, data_only=True)
        lines = []
        try:
            for sheet in workbook.worksheets:
                for row in sheet.iter_rows(values_only=True):
                    values = ["" if value is None else str(value).strip() for value in row]
                    while values and not values[-1]:
                        values.pop()
                    if any(values):
                        lines.append("|".join(values))
        finally:
            workbook.close()

        if lines:
            return "\n".join(lines), None
        return None, "excel source: no non-empty rows"

    return file_path.read_text(encoding="utf-8", errors="replace"), None
