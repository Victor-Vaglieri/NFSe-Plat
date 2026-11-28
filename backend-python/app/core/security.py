import hashlib
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Optional, Union

import jwt
from passlib.context import CryptContext

from app.core.config import settings

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
ALGORITHM = "HS256"


def hash_opaque_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def generate_opaque_token(nbytes: int = 32) -> str:
    return secrets.token_urlsafe(nbytes)


def generate_csrf_token() -> str:
    return secrets.token_urlsafe(32)


def create_access_token(
    subject: Union[str, Any],
    tenant_id: int,
    role: str = "MEMBER",
    expires_delta: Optional[timedelta] = None,
) -> str:
    now = datetime.now(timezone.utc)
    expire = now + (expires_delta if expires_delta is not None else timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES))
    to_encode = {
        "sub": str(subject),
        "tenant_id": tenant_id,
        "role": role,
        "jti": str(uuid.uuid4()),
        "type": "access",
        "iat": now,
        "exp": expire,
    }
    return jwt.encode(to_encode, settings.SECRET_KEY, algorithm=ALGORITHM)


def create_refresh_token_record_values(
    subject: Union[str, Any],
    tenant_id: int,
    expires_delta: Optional[timedelta] = None,
) -> tuple[str, str, str, datetime]:
    """Returns (raw_token, token_hash, jti, expires_at)."""
    now = datetime.now(timezone.utc)
    expire = now + (expires_delta if expires_delta is not None else timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS))
    jti = str(uuid.uuid4())
    raw_token = f"{jti}.{generate_opaque_token(32)}"
    token_hash = hash_opaque_token(raw_token)
    return raw_token, token_hash, jti, expire


def decode_token(token: str, expected_type: str = "access") -> dict[str, Any]:
    keys_to_try = [settings.SECRET_KEY]
    if settings.PREVIOUS_SECRET_KEY:
        keys_to_try.append(settings.PREVIOUS_SECRET_KEY)

    last_error: Optional[Exception] = None
    for key in keys_to_try:
        try:
            payload = jwt.decode(
                token,
                key,
                algorithms=[ALGORITHM],
                options={"require": ["exp", "sub"]},
            )
            token_type = payload.get("type", "access")
            if expected_type and token_type != expected_type:
                raise jwt.InvalidTokenError("Unexpected token type")
            return payload
        except jwt.PyJWTError as exc:
            last_error = exc

    raise last_error or jwt.InvalidTokenError("Could not validate token")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    return pwd_context.verify(plain_password, hashed_password)


def get_password_hash(password: str) -> str:
    return pwd_context.hash(password)
