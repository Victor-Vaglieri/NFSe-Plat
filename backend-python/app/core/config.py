import json
from typing import Any, Literal, Optional, Union

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.core.db_url import normalize_database_url

KNOWN_INSECURE_SECRETS = {
    "supersecretkey-change-this-in-production",
    "sua_chave_secreta_super_segura_aqui",
    "replace-with-a-random-secret-key-at-least-32-bytes-long",
    "changeme",
    "secret",
    "change-me-in-production",
}

INSECURE_SECRET_PATTERNS = (
    "replace-with-",
    "change-this",
    "change-me",
    "sua_chave_secreta",
    "your-secret-key",
)


def _validate_secret_material(value: str, field_name: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValueError(f"{field_name} must not be blank.")
    lowered = cleaned.lower()
    if lowered in KNOWN_INSECURE_SECRETS or any(pat in lowered for pat in INSECURE_SECRET_PATTERNS):
        raise ValueError(f"{field_name} cannot use a known default or placeholder value.")
    if len(cleaned.encode("utf-8")) < 32:
        raise ValueError(f"{field_name} must be at least 32 bytes long.")
    return cleaned


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        case_sensitive=True,
        env_file=".env",
        extra="ignore",
    )

    PROJECT_NAME: str = "NFSe SaaS Platform"
    API_V1_STR: str = "/api/v1"
    ENVIRONMENT: Literal["development", "test", "staging", "production"] = "development"

    # Security / JWT (C2)
    SECRET_KEY: str
    PREVIOUS_SECRET_KEY: Optional[str] = None
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 15
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7

    # Cookies, CSRF & CORS (M2 / D2)
    ACCESS_COOKIE_NAME: str = "access_token"
    REFRESH_COOKIE_NAME: str = "refresh_token"
    CSRF_COOKIE_NAME: str = "csrf_token"
    COOKIE_SECURE: bool = True
    COOKIE_SAMESITE: Literal["lax", "strict", "none"] = "none"
    COOKIE_DOMAIN: Optional[str] = None
    CORS_ALLOWED_ORIGINS: Optional[Union[list[str], str]] = None

    # Databases & Storage (H3 / D1 / D7)
    DATABASE_URL: Optional[str] = None  # Legacy env var detected to prevent silent fallback in production
    AUTH_DATABASE_URL: Optional[str] = None
    APP_DATABASE_URL: Optional[str] = None
    UPLOAD_DIR: Optional[str] = None

    # Upload & OCR Bounds (H4)
    MAX_UPLOAD_BYTES: int = 10 * 1024 * 1024  # 10 MiB
    MAX_PDF_PAGES: int = 20
    MAX_PDF_IMAGE_PIXELS: int = 25_000_000
    OCR_TIMEOUT_SECONDS: float = 30.0
    OCR_MAX_WORKERS: int = 2

    # Billing Mode & Signing (H5 / D6)
    BILLING_MODE: Literal["SIMULATION", "PRODUCTION"] = "SIMULATION"
    SIGNING_KEY_PATH: str = "mock_key.pem"
    SIGNING_CERT_PATH: str = "mock_cert.pem"

    PORT: int = 8000

    @field_validator("SECRET_KEY")
    @classmethod
    def validate_secret_key(cls, value: str) -> str:
        return _validate_secret_material(value, "SECRET_KEY")

    @field_validator("PREVIOUS_SECRET_KEY")
    @classmethod
    def validate_previous_secret_key(cls, value: Optional[str]) -> Optional[str]:
        if value is None or not value.strip():
            return None
        return _validate_secret_material(value, "PREVIOUS_SECRET_KEY")

    @field_validator("CORS_ALLOWED_ORIGINS", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: Any) -> Optional[list[str]]:
        if value is None:
            return None
        if isinstance(value, str):
            raw = value.strip()
            if not raw:
                return []
            if raw.startswith("["):
                parsed = json.loads(raw)
                if not isinstance(parsed, list):
                    raise ValueError("CORS_ALLOWED_ORIGINS JSON must be a list of origins.")
                origins = [str(item).strip() for item in parsed if str(item).strip()]
            else:
                origins = [part.strip() for part in raw.split(",") if part.strip()]
        elif isinstance(value, list):
            origins = [str(item).strip() for item in value if str(item).strip()]
        else:
            raise ValueError("CORS_ALLOWED_ORIGINS must be a list or comma-separated string.")

        if any(origin == "*" for origin in origins):
            raise ValueError("CORS_ALLOWED_ORIGINS cannot contain wildcard '*' when credentials are enabled.")
        return origins

    @model_validator(mode="after")
    def validate_environment_and_persistence(self) -> "Settings":
        is_prod = self.ENVIRONMENT == "production"

        if is_prod:
            missing_db_vars = []
            if not self.AUTH_DATABASE_URL or not self.AUTH_DATABASE_URL.strip():
                missing_db_vars.append("AUTH_DATABASE_URL")
            if not self.APP_DATABASE_URL or not self.APP_DATABASE_URL.strip():
                missing_db_vars.append("APP_DATABASE_URL")
            if missing_db_vars:
                legacy_hint = (
                    " Legacy single DATABASE_URL is not supported for split Auth/App databases."
                    if self.DATABASE_URL
                    else ""
                )
                raise ValueError(
                    f"Production requires explicit {', '.join(missing_db_vars)}.{legacy_hint}"
                )

            self.AUTH_DATABASE_URL = normalize_database_url(self.AUTH_DATABASE_URL)
            self.APP_DATABASE_URL = normalize_database_url(self.APP_DATABASE_URL)

            if self.AUTH_DATABASE_URL.lower().startswith("sqlite") or self.APP_DATABASE_URL.lower().startswith(
                "sqlite"
            ):
                raise ValueError(
                    "SQLite is not permitted in production. Configure PostgreSQL URLs for "
                    "AUTH_DATABASE_URL and APP_DATABASE_URL."
                )

            if not self.UPLOAD_DIR or not self.UPLOAD_DIR.strip():
                raise ValueError(
                    "Production requires an explicit persistent UPLOAD_DIR outside the web root."
                )

            if not self.CORS_ALLOWED_ORIGINS:
                raise ValueError(
                    "Production requires explicit non-empty CORS_ALLOWED_ORIGINS (HTTPS origins only)."
                )
            for origin in self.CORS_ALLOWED_ORIGINS:
                if not origin.lower().startswith("https://"):
                    raise ValueError(
                        f"Production CORS_ALLOWED_ORIGINS must use https:// origins only; rejected {origin!r}."
                    )

            if self.COOKIE_SAMESITE == "none" and not self.COOKIE_SECURE:
                raise ValueError("COOKIE_SECURE must be True in production when COOKIE_SAMESITE='none'.")
        else:
            self.AUTH_DATABASE_URL = normalize_database_url(
                self.AUTH_DATABASE_URL or "sqlite:///../auth.db"
            )
            self.APP_DATABASE_URL = normalize_database_url(
                self.APP_DATABASE_URL or "sqlite:///../nfse.db"
            )
            self.UPLOAD_DIR = self.UPLOAD_DIR or "../uploads"
            if self.CORS_ALLOWED_ORIGINS is None:
                self.CORS_ALLOWED_ORIGINS = ["http://localhost:3000"]

        return self


settings = Settings()
