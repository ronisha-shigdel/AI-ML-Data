import json
from pathlib import Path
from typing import Any

from config import THRESHOLD


PROJECT_DIR = Path(__file__).resolve().parent
ANSWER_KEY_DIR = PROJECT_DIR / "answer_key"
OUTPUT_DIR = PROJECT_DIR / "outputs"
EVALUATION_DIR = PROJECT_DIR / "evaluation"


def _same_quantity(output_quantity: Any, expected_quantity: Any) -> bool:
    if output_quantity is None or expected_quantity is None:
        return output_quantity is expected_quantity
    try:
        return float(output_quantity) == float(expected_quantity)
    except (TypeError, ValueError):
        return False


def _line_correct(output_line: Any, expected_line: dict[str, Any]) -> bool:
    if not isinstance(output_line, dict):
        return False

    quantity_and_unit_match = (
        _same_quantity(output_line.get("quantity"), expected_line.get("quantity"))
        and output_line.get("unit") == expected_line.get("unit")
    )
    expected_part = expected_line.get("expected_part_number")
    if expected_part is None:
        part_correct = output_line.get("ridgeline_part_number") is None
    else:
        part_correct = output_line.get("ridgeline_part_number") == expected_part

    return quantity_and_unit_match and part_correct


def _safe_divide(numerator: int, denominator: int) -> float:
    return numerator / denominator if denominator else 0.0


def evaluate() -> dict[str, Any]:
    extraction_matches = 0
    extraction_total = 0
    proposed_parts = 0
    correct_proposed_parts = 0
    expected_parts = 0
    correct_expected_parts = 0

    flag_hits = {flag: 0 for flag in (
        "needs_human_review",
        "not_carried",
        "discontinued_replaced",
    )}
    customer_matches = 0
    customer_total = 0
    auto_accepted = 0
    auto_accepted_correct = 0
    per_rfq: dict[str, dict[str, int]] = {}

    for answer_path in sorted(ANSWER_KEY_DIR.glob("*.json")):
        output_path = OUTPUT_DIR / answer_path.name
        if not output_path.is_file():
            continue

        with answer_path.open("r", encoding="utf-8") as handle:
            expected = json.load(handle)
        with output_path.open("r", encoding="utf-8") as handle:
            output = json.load(handle)

        expected_lines = expected.get("lines", [])
        output_lines = output.get("lines", [])
        rfq_id = answer_path.stem
        per_rfq[rfq_id] = {
            "expected_lines": len(expected_lines),
            "output_lines": len(output_lines),
        }

        if expected.get("customer_id") is not None:
            customer_total += 1
            if output.get("customer_id") == expected["customer_id"]:
                customer_matches += 1

        for index, expected_line in enumerate(expected_lines):
            output_line = output_lines[index] if index < len(output_lines) else None
            extraction_total += 1

            if (
                isinstance(output_line, dict)
                and _same_quantity(output_line.get("quantity"), expected_line.get("quantity"))
                and output_line.get("unit") == expected_line.get("unit")
            ):
                extraction_matches += 1

            proposed_part = (
                output_line.get("ridgeline_part_number")
                if isinstance(output_line, dict)
                else None
            )
            expected_part = expected_line.get("expected_part_number")

            if proposed_part is not None:
                proposed_parts += 1
                if expected_part is not None and proposed_part == expected_part:
                    correct_proposed_parts += 1

            if expected_part is not None:
                expected_parts += 1
                if isinstance(output_line, dict) and proposed_part == expected_part:
                    correct_expected_parts += 1

            if isinstance(output_line, dict):
                output_flags = set(output_line.get("flags", []))
                for flag in flag_hits:
                    if flag in set(expected_line.get("flags", [])) and flag in output_flags:
                        flag_hits[flag] += 1

                if not output_line.get("needs_review", True):
                    auto_accepted += 1
                    if _line_correct(output_line, expected_line):
                        auto_accepted_correct += 1

    extraction_accuracy = _safe_divide(extraction_matches, extraction_total)
    match_precision = _safe_divide(correct_proposed_parts, proposed_parts)
    match_recall = _safe_divide(correct_expected_parts, expected_parts)
    customer_accuracy = _safe_divide(customer_matches, customer_total)

    sweep = []
    for threshold in (0.5, 0.6, 0.7, 0.8, 0.85, 0.9, 0.95):
        accepted = 0
        accepted_correct = 0
        total_lines = 0

        for answer_path in sorted(ANSWER_KEY_DIR.glob("*.json")):
            output_path = OUTPUT_DIR / answer_path.name
            if not output_path.is_file():
                continue
            with answer_path.open("r", encoding="utf-8") as handle:
                expected = json.load(handle)
            with output_path.open("r", encoding="utf-8") as handle:
                output = json.load(handle)

            expected_lines = expected.get("lines", [])
            output_lines = output.get("lines", [])
            total_lines += len(expected_lines)
            for index, expected_line in enumerate(expected_lines):
                output_line = output_lines[index] if index < len(output_lines) else None
                if not isinstance(output_line, dict):
                    continue

                confidence = output_line.get("confidence")
                try:
                    confidence_value = float(confidence)
                except (TypeError, ValueError):
                    confidence_value = 0.0
                flags = output_line.get("flags", [])
                has_review_flags = bool(flags)

                if (
                    confidence_value >= threshold
                    and not has_review_flags
                    and output_line.get("ridgeline_part_number") is not None
                    and output_line.get("quantity") is not None
                    and not output_line.get("needs_review", True)
                ):
                    accepted += 1
                    if _line_correct(output_line, expected_line):
                        accepted_correct += 1

        sweep.append({
            "threshold": threshold,
            "auto_accepted_precision": _safe_divide(accepted_correct, accepted),
            "coverage": _safe_divide(accepted, total_lines),
        })

    print(f"Extraction accuracy: {extraction_accuracy:.4f}")
    print(f"Match precision: {match_precision:.4f}")
    print(f"Match recall: {match_recall:.4f}")
    print(
        "Expected flag hits: "
        + ", ".join(f"{flag}={hits}" for flag, hits in flag_hits.items())
    )
    print(f"Customer ID accuracy: {customer_accuracy:.4f}")
    print(
        f"Auto-accepted: {auto_accepted}; "
        f"correct: {auto_accepted_correct}"
    )
    for rfq_id, counts in per_rfq.items():
        print(
            f"{rfq_id}: expected={counts['expected_lines']} "
            f"output={counts['output_lines']}"
        )

    print("Threshold sweep:")
    for row in sweep:
        print(
            f"  {row['threshold']:.2f}: "
            f"precision={row['auto_accepted_precision']:.4f}, "
            f"coverage={row['coverage']:.4f}"
        )

    results = {
        "threshold": THRESHOLD,
        "extraction_accuracy": extraction_accuracy,
        "match_precision": match_precision,
        "match_recall": match_recall,
        "additional_metrics": {
            "expected_flag_hits": flag_hits,
            "customer_id_accuracy": customer_accuracy,
            "auto_accepted": auto_accepted,
            "auto_accepted_correct": auto_accepted_correct,
            "per_rfq_line_counts": per_rfq,
            "threshold_sweep": sweep,
        },
    }

    EVALUATION_DIR.mkdir(parents=True, exist_ok=True)
    (EVALUATION_DIR / "results.json").write_text(
        json.dumps(results, indent=2),
        encoding="utf-8",
    )
    return results


if __name__ == "__main__":
    evaluate()
