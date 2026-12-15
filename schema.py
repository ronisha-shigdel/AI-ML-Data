from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator


UNIT_ALIASES = {
    "EACH": "EA",
    "PC": "EA",
    "PAIL": "EA",
    "BOX": "BX",
    "CASE": "CS",
    "PAIR": "PR",
    "PACK": "PK",
    "ROLL": "PL",
    "FEET": "FT",
}


class ExtractedLine(BaseModel):
    as_written: str
    part_number_written: Optional[str] = None
    description: Optional[str] = None
    quantity: Optional[float] = Field(default=None, gt=0)
    unit: Optional[str] = None
    unresolvable: bool = False
    flags: list[str] = Field(default_factory=list)
    note: Optional[str] = None

    @field_validator("as_written")
    @classmethod
    def as_written_must_not_be_empty(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("as_written must not be empty")
        return value

    @field_validator("unit")
    @classmethod
    def normalize_unit(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None

        normalized = value.strip().upper()
        if not normalized:
            return None
        return UNIT_ALIASES.get(normalized, normalized)


class OutLine(BaseModel):
    line: int
    as_written: str
    quantity: float
    unit: str
    ridgeline_part_number: str
    match_method: Optional[
        Literal["ridgeline_part_number", "cross_reference", "description", "llm"]
    ] = None
    confidence: float = Field(ge=0, le=1)
    needs_review: bool
    flags: list[str] = Field(default_factory=list)
    note: Optional[str] = None

    @field_validator("as_written")
    @classmethod
    def as_written_must_not_be_empty(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("as_written must not be empty")
        return value

    @field_validator("unit")
    @classmethod
    def normalize_unit(cls, value: str) -> str:
        normalized = value.strip().upper()
        if not normalized:
            raise ValueError("unit must not be empty")
        return UNIT_ALIASES.get(normalized, normalized)
