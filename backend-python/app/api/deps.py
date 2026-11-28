import secrets
from typing import Optional

import jwt
from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import decode_token
from app.database import get_db_auth
from app.models.auth_session import RevokedToken
from app.models.tenant import Tenant
from app.models.user import User

UNSAFE_HTTP_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


def _extract_access_token(request: Request) -> tuple[Optional[str], bool]:
    """Returns (token, from_cookie)."""
    cookie_token = request.cookies.get(settings.ACCESS_COOKIE_NAME)
    if cookie_token:
        return cookie_token, True

    auth_header = request.headers.get("Authorization")
    if auth_header and auth_header.lower().startswith("bearer "):
        return auth_header[7:].strip(), False

    return None, False


def verify_csrf_double_submit(request: Request) -> None:
    if request.method.upper() not in UNSAFE_HTTP_METHODS:
        return
    csrf_cookie = request.cookies.get(settings.CSRF_COOKIE_NAME)
    csrf_header = request.headers.get("X-CSRF-Token")
    if not csrf_cookie or not csrf_header or not secrets.compare_digest(csrf_cookie, csrf_header):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid or missing CSRF token.",
        )


def get_current_user(
    request: Request,
    db: Session = Depends(get_db_auth),
) -> User:
    token, from_cookie = _extract_access_token(request)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated.",
        )

    if from_cookie:
        verify_csrf_double_submit(request)

    try:
        payload = decode_token(token, expected_type="access")
        sub_raw = payload.get("sub")
        tenant_id = payload.get("tenant_id")
        jti = payload.get("jti")
        user_id = int(sub_raw)
    except (jwt.PyJWTError, TypeError, ValueError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate credentials.",
        )

    if jti:
        revoked = db.query(RevokedToken).filter(RevokedToken.jti == jti).first()
        if revoked is not None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Token has been revoked.",
            )

    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate credentials.",
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Inactive user.",
        )

    if tenant_id is None or user.tenant_id != int(tenant_id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Tenant mismatch.",
        )

    tenant = db.query(Tenant).filter(Tenant.id == user.tenant_id).first()
    if not tenant or not tenant.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Inactive tenant.",
        )

    return user


def require_tenant_admin(current_user: User = Depends(get_current_user)) -> User:
    if current_user.role != "TENANT_ADMIN" and not current_user.is_superuser:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Tenant administrator privileges required.",
        )
    return current_user
