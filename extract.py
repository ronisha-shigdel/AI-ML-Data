import os
from typing import Any, Optional

from anthropic import Anthropic
from pydantic import ValidationError

from config import MODEL
from schema import ExtractedLine


SYSTEM_PROMPT = (
    "You turn customer RFQs for an industrial parts distributor into structured data. "
    "Preserve line text exactly as written. Extract only information explicitly present "
    "and mark uncertain or ambiguous item information as unresolvable with appropriate "
    "flags and a concise note. Do not invent part numbers, descriptions, quantities, or units."
)

TOOLS = [
    {
        "name": "record-rfq",
        "description": "Record the customer and structured line items from an RFQ.",
        "input_schema": {
            "type": "object",
            "properties": {
                "customer_name": {"type": ["string", "null"]},
                "sender_email": {"type": ["string", "null"]},
                "non_item_rows": {
                    "type": "array",
                    "items": {"type": "string"},
                },
                "lines": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "as_written": {"type": "string"},
                            "part_number_written": {"type": ["string", "null"]},
                            "description": {"type": ["string", "null"]},
                            "quantity": {"type": ["number", "null"]},
                            "unit": {"type": ["string", "null"]},
                            "unresolvable": {"type": "boolean", "default": False},
                            "flags": {"type": "array", "items": {"type": "string"}},
                            "note": {"type": ["string", "null"]},
                        },
                        "required": ["as_written"],
                        "additionalProperties": False,
                    },
                },
            },
            "required": ["customer_name", "sender_email", "non_item_rows", "lines"],
            "additionalProperties": False,
        },
    }
]


def _validate_lines(raw_lines: Any) -> list[Any]:
    if not isinstance(raw_lines, list):
        return [{"raw": raw_lines, "error": "lines must be a list"}]

    items: list[Any] = []
    for raw_line in raw_lines:
        if not isinstance(raw_line, dict):
            items.append({"raw": raw_line, "error": "line must be an object"})
            continue

        try:
            items.append(ExtractedLine.model_validate(raw_line))
        except ValidationError as exc:
            items.append({"raw": raw_line, "error": str(exc)})

    return items


def extract(text: str) -> tuple[dict[str, Any], list[Any], dict[str, int]]:
    client = Anthropic(api_key=os.environ.get("ANTHROPIC_API_KEY"))
    response = client.messages.create(
        model=MODEL,
        max_tokens=4096,
        temperature=0,
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": text}],
        tools=TOOLS,
        tool_choice={"type": "tool", "name": "record-rfq"},
    )

    tool_input: Optional[dict[str, Any]] = None
    for block in response.content:
        if getattr(block, "type", None) == "tool_use" and block.name == "record-rfq":
            tool_input = block.input
            break

    if not isinstance(tool_input, dict):
        tool_input = {
            "customer_name": None,
            "sender_email": None,
            "non_item_rows": [],
            "lines": [],
        }

    meta = {
        "customer_name": tool_input.get("customer_name"),
        "sender_email": tool_input.get("sender_email"),
        "non_item_rows": tool_input.get("non_item_rows", []),
    }
    items = _validate_lines(tool_input.get("lines", []))

    usage = {
        "input_tokens": getattr(response.usage, "input_tokens", 0),
        "output_tokens": getattr(response.usage, "output_tokens", 0),
    }
    return meta, items, usage
