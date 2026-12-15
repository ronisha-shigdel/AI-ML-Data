import difflib
import json
from pathlib import Path
from typing import Any

import pandas as pd

from config import THRESHOLD
from extract import extract
from match import match_line
from readers import read_rfq
from schema import ExtractedLine


PROJECT_DIR = Path(__file__).resolve().parent
RFQ_DIR = PROJECT_DIR / "rfqs"
OUTPUT_DIR = PROJECT_DIR / "outputs"
PRODUCTS = pd.read_csv(PROJECT_DIR / "products.csv")
CUSTOMERS = pd.read_csv(PROJECT_DIR / "customers.csv")


def _normalize_name(value: str) -> str:
    return "".join(character.lower() for character in value if character.isalnum())


def _customer_id(customer_name: Any, sender_email: Any) -> tuple[Any, str]:
    names = {
        _normalize_name(str(row["name"])): str(row["customer_id"])
        for _, row in CUSTOMERS.iterrows()
    }

    name = str(customer_name).strip() if customer_name is not None else ""
    if name:
        candidates = [(str(row["name"]), str(row["customer_id"])) for _, row in CUSTOMERS.iterrows()]
        best_name, best_id = max(
            ((candidate, candidate_id) for candidate, candidate_id in candidates),
            key=lambda item: difflib.SequenceMatcher(None, _normalize_name(name), _normalize_name(item[0])).ratio(),
        )
        score = difflib.SequenceMatcher(None, _normalize_name(name), _normalize_name(best_name)).ratio()
        if score >= 0.85:
            return best_id, "name"

    email = str(sender_email).strip() if sender_email is not None else ""
    if "@" in email:
        domain = email.rsplit("@", 1)[1].split(".", 1)[0]
        normalized_domain = _normalize_name(domain)
        if normalized_domain:
            candidates = [
                (str(row["name"]), str(row["customer_id"]))
                for _, row in CUSTOMERS.iterrows()
            ]
            best_name, best_id = max(
                ((candidate, candidate_id) for candidate, candidate_id in candidates),
                key=lambda item: difflib.SequenceMatcher(None, normalized_domain, _normalize_name(item[0])).ratio(),
            )
            score = difflib.SequenceMatcher(None, normalized_domain, _normalize_name(best_name)).ratio()
            if score >= 0.85:
                return best_id, "email"

    return None, "none"


def _product_unit(part_number: str | None) -> str | None:
    if not part_number:
        return None
    rows = PRODUCTS[PRODUCTS["part_number"].astype(str).str.upper() == str(part_number).upper()]
    if rows.empty:
        return None
    unit = rows.iloc[0]["unit"]
    return None if pd.isna(unit) else str(unit)


def _stub_line(flag: str, note: str) -> dict[str, Any]:
    return {
        "line": 1,
        "as_written": note,
        "quantity": None,
        "unit": None,
        "ridgeline_part_number": None,
        "match_method": None,
        "confidence": 0.0,
        "needs_review": True,
        "flags": [flag],
        "note": note,
    }


def _unparseable_line(index: int, raw: dict[str, Any] | Any, error: str) -> dict[str, Any]:
    as_written = raw.get("as_written") if isinstance(raw, dict) else None
    if not isinstance(as_written, str) or not as_written.strip():
        as_written = str(raw)
    return {
        "line": index,
        "as_written": as_written,
        "quantity": None,
        "unit": None,
        "ridgeline_part_number": None,
        "match_method": None,
        "confidence": 0.0,
        "needs_review": True,
        "flags": ["unparseable"],
        "note": error,
    }


def _needs_review(
    confidence: float,
    flags: list[str],
    part_number: str | None,
    quantity: float | None,
) -> bool:
    return (
        confidence < THRESHOLD
        or bool(flags)
        or part_number is None
        or quantity is None
    )


def _process_rfq(path: Path) -> tuple[dict[str, Any], dict[str, int]]:
    stem = path.stem
    text, stub_reason = read_rfq(path)

    if stub_reason:
        output = {
            "rfq_id": stem,
            "customer_id": None,
            "lines": [_stub_line("stub", stub_reason)],
            "customer_name": None,
            "non_item_rows": [],
        }
        return output, {"input_tokens": 0, "output_tokens": 0}

    if text is None:
        output = {
            "rfq_id": stem,
            "customer_id": None,
            "lines": [_stub_line("stub", "No readable source text")],
            "customer_name": None,
            "non_item_rows": [],
        }
        return output, {"input_tokens": 0, "output_tokens": 0}

    try:
        meta, items, usage = extract(text)
    except Exception as exc:
        note = f"{type(exc).__name__}: {exc}"
        output = {
            "rfq_id": stem,
            "customer_id": None,
            "lines": [_stub_line("extractions_failed", note)],
            "customer_name": None,
            "non_item_rows": [],
        }
        return output, {"input_tokens": 0, "output_tokens": 0}

    customer_id, _ = _customer_id(meta.get("customer_name"), meta.get("sender_email"))
    output_lines: list[dict[str, Any]] = []

    for index, item in enumerate(items, start=1):
        if isinstance(item, dict):
            output_lines.append(
                _unparseable_line(index, item.get("raw"), str(item.get("error", "unparseable")))
            )
            continue

        line: ExtractedLine = item
        quantity = line.quantity
        flags = list(line.flags)
        if quantity is None:
            flags.append("missing_quantity")

        if line.unresolvable:
            output_lines.append({
                "line": index,
                "as_written": line.as_written,
                "quantity": quantity,
                "unit": line.unit,
                "ridgeline_part_number": None,
                "match_method": None,
                "confidence": 0.0,
                "needs_review": True,
                "flags": list(dict.fromkeys(flags + ["needs_human_review"])),
                "note": line.note,
            })
            continue

        part_number, method, confidence, match_flags, note = match_line(
            line.part_number_written,
            line.description,
        )
        flags.extend(match_flags)

        unit = line.unit
        if unit is None:
            unit = _product_unit(part_number)

        needs_review = _needs_review(confidence, flags, part_number, quantity)
        output_lines.append({
            "line": index,
            "as_written": line.as_written,
            "quantity": quantity,
            "unit": unit,
            "ridgeline_part_number": part_number,
            "match_method": method,
            "confidence": confidence,
            "needs_review": needs_review,
            "flags": list(dict.fromkeys(flags)),
            "note": note or line.note,
        })

    output = {
        "rfq_id": stem,
        "customer_id": customer_id,
        "lines": output_lines,
        "customer_name": meta.get("customer_name"),
        "non_item_rows": meta.get("non_item_rows", []),
    }
    return output, usage


def process_rfq(path: Path) -> dict[str, Any]:
    output, _ = _process_rfq(path)
    return output


def run_pipeline() -> dict[str, dict[str, int]]:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    totals = {"input_tokens": 0, "output_tokens": 0}

    for path in sorted(RFQ_DIR.iterdir()):
        if not path.is_file():
            continue

        output, usage = _process_rfq(path)
        totals["input_tokens"] += usage["input_tokens"]
        totals["output_tokens"] += usage["output_tokens"]

        output_path = OUTPUT_DIR / f"{path.stem}.json"
        output_path.write_text(json.dumps(output, indent=2), encoding="utf-8")

        line_count = len(output["lines"])
        review_count = sum(1 for line in output["lines"] if line["needs_review"])
        print(
            f"{path.name}: {line_count} line(s), "
            f"{review_count} needs review, "
            f"{usage['input_tokens']} input tokens, "
            f"{usage['output_tokens']} output tokens"
        )

    print(
        f"Total tokens: {totals['input_tokens']} input, "
        f"{totals['output_tokens']} output"
    )
    return totals


if __name__ == "__main__":
    run_pipeline()
