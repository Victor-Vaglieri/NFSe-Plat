import re
from typing import Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.schemas.user import normalize_and_validate_cnpj

VALID_BRAZILIAN_UFS = frozenset(
    {
        "AC", "AL", "AP", "AM", "BA", "CE", "DF", "ES", "GO", "MA", "MT", "MS",
        "MG", "PA", "PB", "PR", "PE", "PI", "RJ", "RN", "RS", "RO", "RR", "SC",
        "SP", "SE", "TO",
    }
)


def normalize_and_validate_cpf(value: str) -> str:
    digits = re.sub(r"\D", "", value or "")
    if len(digits) != 11:
        raise ValueError("CPF deve conter exatamente 11 dígitos.")
    if len(set(digits)) == 1:
        raise ValueError("CPF inválido.")

    def calc_digit(base: str) -> str:
        weight = len(base) + 1
        total = sum(int(ch) * (weight - idx) for idx, ch in enumerate(base))
        rem = (total * 10) % 11
        return "0" if rem == 10 else str(rem)

    d1 = calc_digit(digits[:9])
    d2 = calc_digit(digits[:9] + d1)
    if digits[9:] != d1 + d2:
        raise ValueError("CPF com dígitos verificadores inválidos.")
    return digits


class TenantFiscalSettingsUpdate(BaseModel):
    uf: str = Field(..., min_length=2, max_length=2)
    cod_mun: str = Field(..., min_length=7, max_length=7)
    inscricao_municipal: Optional[str] = Field(default=None, max_length=20)
    inscricao_estadual: Optional[str] = Field(default=None, max_length=20)
    suframa: Optional[str] = Field(default=None, max_length=9)
    tax_regime: str = Field(..., min_length=1, max_length=32)
    ind_ativ: str = Field(default="1", min_length=1, max_length=1)
    cprb_enabled: bool = False
    is_financial_institution: bool = False
    accountant_name: str = Field(..., min_length=1, max_length=100)
    accountant_cpf: str
    accountant_crc: str = Field(..., min_length=1, max_length=15)
    accountant_cnpj: Optional[str] = None
    accountant_phone: Optional[str] = Field(default=None, max_length=15)
    accountant_email: Optional[EmailStr] = Field(default=None, max_length=50)
    accountant_cod_mun: Optional[str] = Field(default=None, max_length=7)
    pis_darf_cod_rec: Optional[str] = Field(default=None, max_length=6)
    cofins_darf_cod_rec: Optional[str] = Field(default=None, max_length=6)

    @field_validator("uf")
    @classmethod
    def validate_uf(cls, value: str) -> str:
        cleaned = (value or "").strip().upper()
        if cleaned not in VALID_BRAZILIAN_UFS:
            raise ValueError("UF inválida.")
        return cleaned

    @field_validator("cod_mun")
    @classmethod
    def validate_cod_mun(cls, value: str) -> str:
        digits = re.sub(r"\D", "", value or "")
        if len(digits) != 7:
            raise ValueError("cod_mun deve conter exatamente 7 dígitos numéricos (IBGE).")
        return digits

    @field_validator("accountant_cpf")
    @classmethod
    def validate_accountant_cpf(cls, value: str) -> str:
        return normalize_and_validate_cpf(value)

    @field_validator("accountant_cnpj")
    @classmethod
    def validate_accountant_cnpj(cls, value: Optional[str]) -> Optional[str]:
        if value is None or not value.strip():
            return None
        return normalize_and_validate_cnpj(value)

    @field_validator("accountant_phone")
    @classmethod
    def validate_accountant_phone(cls, value: Optional[str]) -> Optional[str]:
        if value is None or not value.strip():
            return None
        digits = re.sub(r"\D", "", value)
        if not digits or len(digits) > 11:
            raise ValueError("accountant_phone deve conter até 11 dígitos.")
        return digits

    @field_validator("accountant_email")
    @classmethod
    def validate_accountant_email_length(cls, value: Optional[EmailStr]) -> Optional[EmailStr]:
        if value is not None and len(str(value)) > 50:
            raise ValueError("accountant_email deve ter no máximo 50 caracteres.")
        return value

    @field_validator("accountant_cod_mun")
    @classmethod
    def validate_accountant_cod_mun(cls, value: Optional[str]) -> Optional[str]:
        if value is None or not value.strip():
            return None
        digits = re.sub(r"\D", "", value)
        if len(digits) != 7:
            raise ValueError("accountant_cod_mun deve conter exatamente 7 dígitos (IBGE).")
        return digits

    @field_validator("accountant_name", "accountant_crc")
    @classmethod
    def validate_non_blank(cls, value: str) -> str:
        cleaned = (value or "").strip()
        if not cleaned:
            raise ValueError("Campo obrigatório não pode estar em branco.")
        return cleaned

    @field_validator("pis_darf_cod_rec", "cofins_darf_cod_rec")
    @classmethod
    def validate_darf_cod_rec(cls, value: Optional[str]) -> Optional[str]:
        if value is None or not value.strip():
            return None
        digits = re.sub(r"\D", "", value)
        if len(digits) != 6:
            raise ValueError("Código de receita DARF/DCTF (M205/M605) deve conter exatamente 6 dígitos.")
        return digits


class TenantFiscalSettingsResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: Optional[str] = None
    cnpj: Optional[str] = None
    uf: Optional[str] = None
    cod_mun: Optional[str] = None
    inscricao_municipal: Optional[str] = None
    inscricao_estadual: Optional[str] = None
    suframa: Optional[str] = None
    tax_regime: Optional[str] = None
    ind_ativ: Optional[str] = None
    cprb_enabled: Optional[bool] = None
    accountant_name: Optional[str] = None
    accountant_cpf: Optional[str] = None
    accountant_crc: Optional[str] = None
    accountant_cnpj: Optional[str] = None
    accountant_phone: Optional[str] = None
    accountant_email: Optional[str] = None
    accountant_cod_mun: Optional[str] = None
    pis_darf_cod_rec: Optional[str] = None
    cofins_darf_cod_rec: Optional[str] = None
