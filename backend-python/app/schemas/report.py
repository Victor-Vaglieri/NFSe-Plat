import re
from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, field_validator

MONTH_PATTERN = re.compile(r"^(\d{4})-(0[1-9]|1[0-2])$")
MIN_SUPPORTED_YEAR = 2000
MAX_SUPPORTED_YEAR = 2100


def parse_reference_month(value: str) -> tuple[int, int]:
    if not isinstance(value, str):
        raise ValueError("reference_month deve estar no formato YYYY-MM.")
    match = MONTH_PATTERN.match(value.strip())
    if not match:
        raise ValueError("reference_month inválido. Use o formato YYYY-MM (mês entre 01 e 12).")
    year = int(match.group(1))
    month = int(match.group(2))
    if year < MIN_SUPPORTED_YEAR or year > MAX_SUPPORTED_YEAR:
        raise ValueError(
            f"Ano fora do intervalo suportado ({MIN_SUPPORTED_YEAR} a {MAX_SUPPORTED_YEAR})."
        )
    return year, month


class ReportRequest(BaseModel):
    reference_month: str

    @field_validator("reference_month")
    @classmethod
    def validate_reference_month(cls, value: str) -> str:
        year, month = parse_reference_month(value)
        return f"{year:04d}-{month:02d}"


class ReportOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    reference_month: str
    status: str
    file_path: Optional[str]
    created_at: datetime
