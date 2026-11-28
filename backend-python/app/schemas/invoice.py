from datetime import date, datetime, timezone
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator


class InvoiceFiscalDataUpdate(BaseModel):
    issue_date: Optional[datetime] = None

    recipient_cnpj: Optional[str] = None
    recipient_name: Optional[str] = Field(default=None, max_length=100)
    recipient_cod_pais: Optional[str] = Field(default=None, max_length=5)
    recipient_cod_mun: Optional[str] = Field(default=None, max_length=7)
    recipient_address: Optional[str] = Field(default=None, max_length=60)

    cst_pis: Optional[str] = Field(default=None, max_length=2)
    cst_cofins: Optional[str] = Field(default=None, max_length=2)
    aliq_pis: Optional[float] = None
    aliq_cofins: Optional[float] = None
    vl_bc_pis: Optional[float] = None
    vl_bc_cofins: Optional[float] = None
    vl_iss: Optional[float] = None
    cod_item: Optional[str] = Field(default=None, max_length=60)
    cod_lst: Optional[str] = Field(default=None, max_length=5)
    nat_rec: Optional[str] = Field(default=None, max_length=3)

    @field_validator("issue_date", mode="before")
    @classmethod
    def parse_explicit_issue_date(cls, value: Any) -> Optional[datetime]:
        if value is None:
            return None
        if isinstance(value, bool) or isinstance(value, (int, float)):
            raise ValueError("issue_date deve ser uma data ISO válida (YYYY-MM-DD ou YYYY-MM-DDTHH:MM:SS).")
        if isinstance(value, datetime):
            return value.astimezone(timezone.utc).replace(tzinfo=None) if value.tzinfo else value
        if isinstance(value, date):
            return datetime(value.year, value.month, value.day)
        if isinstance(value, str):
            raw = value.strip()
            if not raw:
                return None
            if len(raw) == 10:
                parsed_date = date.fromisoformat(raw)
                return datetime(parsed_date.year, parsed_date.month, parsed_date.day)
            iso_val = raw[:-1] + "+00:00" if raw.endswith(("Z", "z")) else raw
            parsed_dt = datetime.fromisoformat(iso_val)
            return parsed_dt.astimezone(timezone.utc).replace(tzinfo=None) if parsed_dt.tzinfo else parsed_dt
        raise ValueError("issue_date deve ser uma data ISO válida (YYYY-MM-DD ou YYYY-MM-DDTHH:MM:SS).")


class InvoiceFiscalDataResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    tenant_id: int
    invoice_number: Optional[str] = None
    issue_date: Optional[datetime] = None
    status: Optional[str] = None
    recipient_cnpj: Optional[str] = None
    recipient_name: Optional[str] = None
    recipient_cod_pais: Optional[str] = None
    recipient_cod_mun: Optional[str] = None
    recipient_address: Optional[str] = None
    cst_pis: Optional[str] = None
    cst_cofins: Optional[str] = None
    aliq_pis: Optional[float] = None
    aliq_cofins: Optional[float] = None
    vl_bc_pis: Optional[float] = None
    vl_bc_cofins: Optional[float] = None
    vl_iss: Optional[float] = None
    cod_item: Optional[str] = None
    cod_lst: Optional[str] = None
    nat_rec: Optional[str] = None
