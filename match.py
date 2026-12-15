import re
from pathlib import Path
from typing import Optional

import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity


PROJECT_DIR = Path(__file__).resolve().parent
PRODUCTS = pd.read_csv(PROJECT_DIR / "products.csv")
CROSS_REFERENCE = pd.read_csv(PROJECT_DIR / "cross_reference.csv")


def _normalize_part(value: object) -> str:
    if value is None or pd.isna(value):
        return ""
    return re.sub(r"[^A-Z0-9]", "", str(value).upper())


PRODUCT_PARTS = {
    _normalize_part(row["part_number"]): row
    for _, row in PRODUCTS.iterrows()
}

CROSS_REFERENCE_PARTS: dict[str, list[dict]] = {}
for _, row in CROSS_REFERENCE.iterrows():
    normalized = _normalize_part(row["competitor_part_number"])
    if normalized:
        CROSS_REFERENCE_PARTS.setdefault(normalized, []).append(row.to_dict())


_descriptions = [
    "" if pd.isna(value) else str(value)
    for value in PRODUCTS["description"].fillna("")
]
_vectorizer = TfidfVectorizer(ngram_range=(1, 2), lowercase=True)
_description_matrix = _vectorizer.fit_transform(_descriptions)


def _substitute_discontinued(part_number: str) -> tuple[str, bool, Optional[str]]:
    row = PRODUCT_PARTS.get(_normalize_part(part_number))
    if row is None:
        return part_number, False, None

    status = str(row.get("status", "")).strip().lower()
    replaced_by = "" if pd.isna(row.get("replaced_by")) else str(row["replaced_by"]).strip()
    if status == "discontinued" and replaced_by:
        return replaced_by, True, (
            f"{part_number} is discontinued and was substituted with {replaced_by}"
        )
    return part_number, False, None


def match_line(
    part_written: Optional[str],
    description: Optional[str],
) -> tuple[Optional[str], Optional[str], float, list[str], Optional[str]]:
    written = "" if part_written is None else str(part_written).strip()
    normalized_written = _normalize_part(written)
    flags: list[str] = []
    note: Optional[str] = None

    if normalized_written and normalized_written in PRODUCT_PARTS:
        original = str(PRODUCT_PARTS[normalized_written]["part_number"])
        replacement, substituted, substitute_note = _substitute_discontinued(original)
        if substituted:
            flags.append("discontinued_replaced")
            note = substitute_note
            return replacement, "ridgeline_part_number", 0.85, flags, note
        return original, "ridgeline_part_number", 0.98, flags, note

    xref_rows = CROSS_REFERENCE_PARTS.get(normalized_written, []) if normalized_written else []
    if xref_rows:
        mapped_parts = {
            _normalize_part(row["ridgeline_part_number"])
            for row in xref_rows
            if _normalize_part(row["ridgeline_part_number"])
        }
        if len(mapped_parts) > 1:
            flags.append("ambiguous_corss_refrence")
            note = "The competitor part number maps to several Ridgeline part numbers"
            return None, "cross_reference", 0.50, flags, note

        row = xref_rows[0]
        original = str(row["ridgeline_part_number"]).strip()
        confidence = 0.95

        xref_note = "" if pd.isna(row.get("notes")) else str(row["notes"]).strip()
        if xref_note:
            flags.append("xref_note")
            note = xref_note
            confidence = min(confidence, 0.70)

        last_verified = "" if pd.isna(row.get("last_verified")) else str(row["last_verified"]).strip()
        if not last_verified:
            confidence = min(confidence, 0.85)

        replacement, substituted, substitute_note = _substitute_discontinued(original)
        if substituted:
            flags.append("discontinued_replaced")
            confidence = min(confidence, 0.85)
            if note:
                note = f"{note}; {substitute_note}"
            else:
                note = substitute_note
            original = replacement

        return original, "cross_reference", confidence, flags, note

    description_text = "" if description is None else str(description).strip()
    if not description_text:
        return None, None, 0.0, ["not_carried"], "Nothing was close enough"

    description_vector = _vectorizer.transform([description_text])
    scores = cosine_similarity(description_vector, _description_matrix)[0]
    if len(scores) == 0:
        return None, None, 0.0, ["not_carried"], "Nothing was close enough"

    ranked = scores.argsort()[::-1]
    best_index = int(ranked[0])
    best_score = float(scores[best_index])
    floor = 0.40 if normalized_written else 0.30
    if best_score < floor:
        return None, None, 0.0, ["not_carried"], "Nothing was close enough"

    confidence = min(0.92, best_score)
    if len(ranked) > 1:
        runner_up_score = float(scores[int(ranked[1])])
        if best_score - runner_up_score <= 0.05:
            confidence = min(confidence, confidence - 0.10)

    part_number = str(PRODUCTS.iloc[best_index]["part_number"])
    return part_number, "description", confidence, flags, None

