import re
from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field, model_validator


def normalize_and_validate_cnpj(value: str) -> str:
    digits = re.sub(r"\D", "", value or "")
    if len(digits) != 14:
        raise ValueError("CNPJ deve conter exatamente 14 dígitos.")
    if len(set(digits)) == 1:
        raise ValueError("CNPJ inválido.")

    def calc_digit(base: str, weights: list[int]) -> str:
        total = sum(int(d) * w for d, w in zip(base, weights))
        rem = total % 11
        return "0" if rem < 2 else str(11 - rem)

    w1 = [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    w2 = [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    d1 = calc_digit(digits[:12], w1)
    d2 = calc_digit(digits[:12] + d1, w2)
    if digits[12:] != d1 + d2:
        raise ValueError("CNPJ com dígitos verificadores inválidos.")
    return digits


class UserBase(BaseModel):
    email: Optional[EmailStr] = None
    full_name: Optional[str] = None
    is_active: Optional[bool] = True


class UserCreate(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=8, max_length=128)
    full_name: str = Field(..., min_length=1, max_length=200)
    tenant_name: Optional[str] = None
    tenant_cnpj: Optional[str] = None
    invite_token: Optional[str] = None

    @model_validator(mode="after")
    def validate_enrollment_mode(self) -> "UserCreate":
        if self.invite_token is not None:
            stripped = self.invite_token.strip()
            self.invite_token = stripped or None

        if self.invite_token:
            return self

        if not self.tenant_name or not self.tenant_name.strip():
            raise ValueError("tenant_name é obrigatório para cadastro de nova organização.")
        if not self.tenant_cnpj or not self.tenant_cnpj.strip():
            raise ValueError("tenant_cnpj é obrigatório para cadastro de nova organização.")
        self.tenant_name = self.tenant_name.strip()
        self.tenant_cnpj = normalize_and_validate_cnpj(self.tenant_cnpj)
        return self


class InviteCreateRequest(BaseModel):
    email: EmailStr
    role: Literal["MEMBER", "TENANT_ADMIN"] = "MEMBER"
    expires_in_hours: int = Field(default=72, ge=1, le=720)


class InviteCreateResponse(BaseModel):
    id: int
    tenant_id: int
    email: EmailStr
    role: str
    expires_at: datetime
    invite_token: str


class UserLogin(BaseModel):
    email: EmailStr
    password: str


class UserResponse(UserBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    tenant_id: int
    role: str = "MEMBER"
    is_superuser: bool = False


class AuthSessionResponse(BaseModel):
    user: UserResponse
    csrf_token: str
    expires_in: int


class TokenPayload(BaseModel):
    sub: Optional[int] = None
    tenant_id: Optional[int] = None
    role: Optional[str] = None
    jti: Optional[str] = None
    type: Optional[str] = None
