from datetime import datetime, timedelta, timezone

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse
from sqlalchemy import func, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_tenant_admin, verify_csrf_double_submit
from app.core import security
from app.core.config import settings
from app.database import get_db_auth
from app.models.auth_session import RefreshToken, RevokedToken
from app.models.invitation import TenantInvitation
from app.models.tenant import Tenant
from app.models.user import User
from app.schemas.user import (
    AuthSessionResponse,
    InviteCreateRequest,
    InviteCreateResponse,
    UserCreate,
    UserLogin,
    UserResponse,
)

router = APIRouter()


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _format_cnpj(digits: str) -> str:
    return f"{digits[:2]}.{digits[2:5]}.{digits[5:8]}/{digits[8:12]}-{digits[12:]}"


def _set_csrf_cookie(response: Response, csrf_token: str) -> None:
    cookie_common = {
        "secure": settings.COOKIE_SECURE,
        "samesite": settings.COOKIE_SAMESITE,
        "path": "/",
        "httponly": False,
        "max_age": settings.REFRESH_TOKEN_EXPIRE_DAYS * 86400,
    }
    if settings.COOKIE_DOMAIN:
        cookie_common["domain"] = settings.COOKIE_DOMAIN
    response.set_cookie(key=settings.CSRF_COOKIE_NAME, value=csrf_token, **cookie_common)


def _set_auth_cookies(
    response: Response,
    *,
    access_token: str,
    refresh_token: str,
    csrf_token: str,
) -> None:
    cookie_common = {
        "secure": settings.COOKIE_SECURE,
        "samesite": settings.COOKIE_SAMESITE,
        "path": "/",
    }
    if settings.COOKIE_DOMAIN:
        cookie_common["domain"] = settings.COOKIE_DOMAIN

    response.set_cookie(
        key=settings.ACCESS_COOKIE_NAME,
        value=access_token,
        httponly=True,
        max_age=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        **cookie_common,
    )
    response.set_cookie(
        key=settings.REFRESH_COOKIE_NAME,
        value=refresh_token,
        httponly=True,
        max_age=settings.REFRESH_TOKEN_EXPIRE_DAYS * 86400,
        **cookie_common,
    )
    _set_csrf_cookie(response, csrf_token)


def _clear_auth_cookies(response: Response) -> None:
    cookie_common = {
        "secure": settings.COOKIE_SECURE,
        "samesite": settings.COOKIE_SAMESITE,
        "path": "/",
    }
    if settings.COOKIE_DOMAIN:
        cookie_common["domain"] = settings.COOKIE_DOMAIN

    for key, httponly in (
        (settings.ACCESS_COOKIE_NAME, True),
        (settings.REFRESH_COOKIE_NAME, True),
        (settings.CSRF_COOKIE_NAME, False),
    ):
        response.set_cookie(
            key=key,
            value="",
            httponly=httponly,
            max_age=0,
            expires=0,
            **cookie_common,
        )


def _auth_error_clear_cookies(status_code: int, detail: str) -> JSONResponse:
    """Build an error response that actually emits Set-Cookie clearing headers."""
    err_response = JSONResponse(status_code=status_code, content={"detail": detail})
    _clear_auth_cookies(err_response)
    return err_response


@router.get("/csrf")
def get_csrf_token(request: Request, response: Response):
    """Cross-site CSRF bootstrap endpoint gated by CORS_ALLOWED_ORIGINS."""
    csrf_token = request.cookies.get(settings.CSRF_COOKIE_NAME)
    if not csrf_token:
        csrf_token = security.generate_csrf_token()
        _set_csrf_cookie(response, csrf_token)
    response.headers["Cache-Control"] = "no-store"
    return {"csrf_token": csrf_token}


@router.post("/register", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def register_user(user_in: UserCreate, db: Session = Depends(get_db_auth)):
    normalized_email = user_in.email.strip().lower()

    existing_user = db.query(User).filter(User.email == normalized_email).first()
    if existing_user:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Não foi possível concluir o cadastro com os dados informados.",
        )

    if user_in.invite_token:
        token_hash = security.hash_opaque_token(user_in.invite_token)
        invitation = (
            db.query(TenantInvitation)
            .filter(TenantInvitation.token_hash == token_hash)
            .first()
        )
        now = datetime.now(timezone.utc)
        if (
            not invitation
            or invitation.used_at is not None
            or _as_utc(invitation.expires_at) <= now
            or invitation.email.strip().lower() != normalized_email
        ):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Convite inválido, expirado ou não corresponde ao e-mail informado.",
            )

        tenant = db.query(Tenant).filter(Tenant.id == invitation.tenant_id, Tenant.is_active.is_(True)).first()
        if not tenant:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Organização do convite indisponível.",
            )

        assigned_role = invitation.role if invitation.role in ("MEMBER", "TENANT_ADMIN") else "MEMBER"
        try:
            invitation.used_at = now
            user = User(
                email=normalized_email,
                hashed_password=security.get_password_hash(user_in.password),
                full_name=user_in.full_name.strip(),
                tenant_id=tenant.id,
                role=assigned_role,
                is_active=True,
                is_superuser=False,
            )
            db.add(user)
            db.commit()
            db.refresh(user)
            return user
        except IntegrityError:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Não foi possível concluir o cadastro com os dados informados.",
            )

    # New-tenant self-service enrollment (D5) with defense-in-depth canonicalized CNPJ check
    canonical_cnpj = user_in.tenant_cnpj
    formatted_cnpj = _format_cnpj(canonical_cnpj)
    stripped_col = func.replace(func.replace(func.replace(Tenant.cnpj, ".", ""), "/", ""), "-", "")
    existing_tenant = (
        db.query(Tenant)
        .filter(
            or_(
                Tenant.cnpj == canonical_cnpj,
                Tenant.cnpj == formatted_cnpj,
                stripped_col == canonical_cnpj,
            )
        )
        .first()
    )
    if existing_tenant:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="CNPJ já cadastrado ou indisponível. Solicite um convite ao administrador.",
        )

    try:
        tenant = Tenant(
            name=user_in.tenant_name,
            cnpj=canonical_cnpj,
            is_active=True,
        )
        db.add(tenant)
        db.flush()

        user = User(
            email=normalized_email,
            hashed_password=security.get_password_hash(user_in.password),
            full_name=user_in.full_name.strip(),
            tenant_id=tenant.id,
            role="TENANT_ADMIN",
            is_active=True,
            is_superuser=False,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        return user
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Não foi possível concluir o cadastro com os dados informados.",
        )


@router.post("/invitations", response_model=InviteCreateResponse, status_code=status.HTTP_201_CREATED)
def create_invitation(
    invite_in: InviteCreateRequest,
    db: Session = Depends(get_db_auth),
    current_user: User = Depends(require_tenant_admin),
):
    raw_token = security.generate_opaque_token(32)
    token_hash = security.hash_opaque_token(raw_token)
    expires_at = datetime.now(timezone.utc) + timedelta(hours=invite_in.expires_in_hours)

    invitation = TenantInvitation(
        tenant_id=current_user.tenant_id,
        email=invite_in.email.strip().lower(),
        role=invite_in.role,
        token_hash=token_hash,
        expires_at=expires_at,
        created_by_user_id=current_user.id,
    )
    db.add(invitation)
    db.commit()
    db.refresh(invitation)

    return InviteCreateResponse(
        id=invitation.id,
        tenant_id=invitation.tenant_id,
        email=invitation.email,
        role=invitation.role,
        expires_at=invitation.expires_at,
        invite_token=raw_token,
    )


@router.post("/login", response_model=AuthSessionResponse)
def login_access_token(
    user_in: UserLogin,
    response: Response,
    db: Session = Depends(get_db_auth),
):
    normalized_email = user_in.email.strip().lower()
    user = db.query(User).filter(User.email == normalized_email).first()
    if not user or not security.verify_password(user_in.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password.",
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Inactive user.",
        )

    tenant = db.query(Tenant).filter(Tenant.id == user.tenant_id).first()
    if not tenant or not tenant.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Inactive tenant.",
        )

    access_token = security.create_access_token(
        subject=user.id,
        tenant_id=user.tenant_id,
        role=user.role,
    )
    raw_refresh, refresh_hash, refresh_jti, refresh_exp = security.create_refresh_token_record_values(
        subject=user.id,
        tenant_id=user.tenant_id,
    )
    csrf_token = security.generate_csrf_token()

    refresh_row = RefreshToken(
        user_id=user.id,
        tenant_id=user.tenant_id,
        jti=refresh_jti,
        token_hash=refresh_hash,
        expires_at=refresh_exp,
    )
    db.add(refresh_row)
    db.commit()

    _set_auth_cookies(
        response,
        access_token=access_token,
        refresh_token=raw_refresh,
        csrf_token=csrf_token,
    )
    return AuthSessionResponse(
        user=UserResponse.model_validate(user),
        csrf_token=csrf_token,
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    )


@router.post("/refresh", response_model=AuthSessionResponse)
def refresh_session(
    request: Request,
    response: Response,
    db: Session = Depends(get_db_auth),
):
    verify_csrf_double_submit(request)

    raw_refresh = request.cookies.get(settings.REFRESH_COOKIE_NAME)
    if not raw_refresh:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token missing.",
        )

    token_hash = security.hash_opaque_token(raw_refresh)
    stored = db.query(RefreshToken).filter(RefreshToken.token_hash == token_hash).first()
    now = datetime.now(timezone.utc)

    if not stored:
        return _auth_error_clear_cookies(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid refresh token.",
        )

    if stored.revoked_at is not None:
        # Refresh token replay detected: revoke all active sessions for this user
        db.query(RefreshToken).filter(
            RefreshToken.user_id == stored.user_id,
            RefreshToken.revoked_at.is_(None),
        ).update({"revoked_at": now}, synchronize_session=False)
        db.commit()
        return _auth_error_clear_cookies(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token has been revoked.",
        )

    if _as_utc(stored.expires_at) <= now:
        db.query(RefreshToken).filter(
            RefreshToken.id == stored.id,
            RefreshToken.revoked_at.is_(None),
        ).update({"revoked_at": now}, synchronize_session=False)
        db.commit()
        return _auth_error_clear_cookies(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token expired.",
        )

    user = db.query(User).filter(User.id == stored.user_id).first()
    if not user or not user.is_active:
        db.query(RefreshToken).filter(
            RefreshToken.id == stored.id,
            RefreshToken.revoked_at.is_(None),
        ).update({"revoked_at": now}, synchronize_session=False)
        db.commit()
        return _auth_error_clear_cookies(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User inactive or not found.",
        )

    tenant = db.query(Tenant).filter(Tenant.id == user.tenant_id).first()
    if not tenant or not tenant.is_active:
        db.query(RefreshToken).filter(
            RefreshToken.id == stored.id,
            RefreshToken.revoked_at.is_(None),
        ).update({"revoked_at": now}, synchronize_session=False)
        db.commit()
        return _auth_error_clear_cookies(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Inactive tenant.",
        )

    # Atomically consume the refresh token to prevent concurrent rotation TOCTOU races
    consumed = (
        db.query(RefreshToken)
        .filter(RefreshToken.id == stored.id, RefreshToken.revoked_at.is_(None))
        .update({"revoked_at": now}, synchronize_session=False)
    )
    if consumed == 0:
        # Concurrent replay race detected: revoke all active sessions for this user
        db.query(RefreshToken).filter(
            RefreshToken.user_id == stored.user_id,
            RefreshToken.revoked_at.is_(None),
        ).update({"revoked_at": now}, synchronize_session=False)
        db.commit()
        return _auth_error_clear_cookies(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token has been revoked.",
        )

    new_raw_refresh, new_refresh_hash, new_jti, new_exp = security.create_refresh_token_record_values(
        subject=user.id,
        tenant_id=user.tenant_id,
    )
    db.add(
        RefreshToken(
            user_id=user.id,
            tenant_id=user.tenant_id,
            jti=new_jti,
            token_hash=new_refresh_hash,
            expires_at=new_exp,
        )
    )
    db.commit()

    new_access = security.create_access_token(
        subject=user.id,
        tenant_id=user.tenant_id,
        role=user.role,
    )
    new_csrf = security.generate_csrf_token()
    _set_auth_cookies(
        response,
        access_token=new_access,
        refresh_token=new_raw_refresh,
        csrf_token=new_csrf,
    )
    return AuthSessionResponse(
        user=UserResponse.model_validate(user),
        csrf_token=new_csrf,
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    )


@router.post("/logout")
def logout(
    request: Request,
    response: Response,
    db: Session = Depends(get_db_auth),
):
    if request.cookies.get(settings.ACCESS_COOKIE_NAME) or request.cookies.get(settings.REFRESH_COOKIE_NAME):
        verify_csrf_double_submit(request)

    now = datetime.now(timezone.utc)

    raw_access = request.cookies.get(settings.ACCESS_COOKIE_NAME)
    if raw_access:
        try:
            payload = security.decode_token(raw_access, expected_type="access")
            jti = payload.get("jti")
            exp_ts = payload.get("exp")
            if jti and not db.query(RevokedToken).filter(RevokedToken.jti == jti).first():
                exp_dt = (
                    datetime.fromtimestamp(exp_ts, tz=timezone.utc)
                    if isinstance(exp_ts, (int, float))
                    else now + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
                )
                db.add(RevokedToken(jti=jti, expires_at=exp_dt))
        except jwt.PyJWTError:
            pass

    raw_refresh = request.cookies.get(settings.REFRESH_COOKIE_NAME)
    if raw_refresh:
        token_hash = security.hash_opaque_token(raw_refresh)
        stored = db.query(RefreshToken).filter(RefreshToken.token_hash == token_hash).first()
        if stored and stored.revoked_at is None:
            stored.revoked_at = now

    db.commit()
    _clear_auth_cookies(response)
    return {"message": "Logged out successfully"}


@router.get("/me", response_model=AuthSessionResponse)
def get_me(
    request: Request,
    response: Response,
    current_user: User = Depends(get_current_user),
):
    csrf_token = request.cookies.get(settings.CSRF_COOKIE_NAME)
    if not csrf_token:
        csrf_token = security.generate_csrf_token()
        _set_csrf_cookie(response, csrf_token)

    return AuthSessionResponse(
        user=UserResponse.model_validate(current_user),
        csrf_token=csrf_token,
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    )
