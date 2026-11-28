import os
import sys
from pathlib import Path

# Ensure backend-python is on sys.path and a strong test secret is present
BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

TEST_SECRET_KEY = "test-secret-key-with-sufficient-entropy-32-bytes-minimum-2026"
os.environ.setdefault("ENVIRONMENT", "test")
os.environ.setdefault("SECRET_KEY", TEST_SECRET_KEY)
os.environ.setdefault("COOKIE_SECURE", "true")
os.environ.setdefault("COOKIE_SAMESITE", "none")
os.environ.setdefault("CORS_ALLOWED_ORIGINS", '["https://app.example.com","http://localhost:3000"]')
os.environ.setdefault("BILLING_MODE", "SIMULATION")

import subprocess  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402


def run_alembic(target: str, command: list[str], db_url: str, cwd: Path = BACKEND_ROOT) -> subprocess.CompletedProcess:
    env = os.environ.copy()
    if target == "auth":
        env["AUTH_DATABASE_URL"] = db_url
    else:
        env["APP_DATABASE_URL"] = db_url
    env.setdefault("SECRET_KEY", TEST_SECRET_KEY)
    env.setdefault("ENVIRONMENT", "test")
    alembic_exe = Path(sys.executable).parent / ("alembic.exe" if os.name == "nt" else "alembic")
    cmd = [str(alembic_exe), "-c", str(cwd / "alembic.ini"), "-x", f"target={target}", *command]
    return subprocess.run(cmd, cwd=str(cwd), env=env, capture_output=True, text=True)


@pytest.fixture
def temp_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    auth_db = tmp_path / "auth.db"
    app_db = tmp_path / "app.db"
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)

    auth_url = f"sqlite:///{auth_db.as_posix()}"
    app_url = f"sqlite:///{app_db.as_posix()}"

    monkeypatch.setenv("ENVIRONMENT", "test")
    monkeypatch.setenv("SECRET_KEY", TEST_SECRET_KEY)
    monkeypatch.setenv("AUTH_DATABASE_URL", auth_url)
    monkeypatch.setenv("APP_DATABASE_URL", app_url)
    monkeypatch.setenv("UPLOAD_DIR", str(upload_dir))
    monkeypatch.setenv("COOKIE_SECURE", "true")
    monkeypatch.setenv("COOKIE_SAMESITE", "none")
    monkeypatch.setenv("CORS_ALLOWED_ORIGINS", '["https://app.example.com","http://localhost:3000"]')
    monkeypatch.setenv("BILLING_MODE", "SIMULATION")

    return {
        "tmp_path": tmp_path,
        "auth_db": auth_db,
        "app_db": app_db,
        "auth_url": auth_url,
        "app_url": app_url,
        "upload_dir": upload_dir,
    }


def upgrade_db_in_process(target: str, db_url: str) -> None:
    from alembic.config import Config

    from alembic import command

    cfg = Config(str(BACKEND_ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_ROOT / "alembic"))
    cfg.cmd_opts = type("Opts", (), {"x": [f"target={target}", f"url={db_url}"]})()
    command.upgrade(cfg, "head")


@pytest.fixture
def app_context(temp_env, monkeypatch: pytest.MonkeyPatch):
    """Provides an isolated migrated Auth + App DB, overridden FastAPI dependencies, and HTTPS TestClient."""
    upgrade_db_in_process("auth", temp_env["auth_url"])
    upgrade_db_in_process("app", temp_env["app_url"])

    from app import database
    from app.core.config import settings
    from app.main import app

    monkeypatch.setattr(settings, "SECRET_KEY", TEST_SECRET_KEY)
    monkeypatch.setattr(settings, "AUTH_DATABASE_URL", temp_env["auth_url"])
    monkeypatch.setattr(settings, "APP_DATABASE_URL", temp_env["app_url"])
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(temp_env["upload_dir"]))
    monkeypatch.setattr(settings, "BILLING_MODE", "SIMULATION")
    monkeypatch.setattr(settings, "COOKIE_SECURE", True)
    monkeypatch.setattr(settings, "COOKIE_SAMESITE", "none")

    eng_auth = create_engine(temp_env["auth_url"], connect_args={"check_same_thread": False})
    eng_app = create_engine(temp_env["app_url"], connect_args={"check_same_thread": False})
    SessionAuth = sessionmaker(autocommit=False, autoflush=False, bind=eng_auth)
    SessionApp = sessionmaker(autocommit=False, autoflush=False, bind=eng_app)

    monkeypatch.setattr(database, "engine_auth", eng_auth)
    monkeypatch.setattr(database, "engine_app", eng_app)
    monkeypatch.setattr(database, "SessionLocalAuth", SessionAuth)
    monkeypatch.setattr(database, "SessionLocalApp", SessionApp)

    # Also patch report_generator SessionLocalApp if already imported
    import app.services.report_generator as rg
    monkeypatch.setattr(rg, "SessionLocalApp", SessionApp)

    def override_get_db_auth():
        db = SessionAuth()
        try:
            yield db
        finally:
            db.close()

    def override_get_db_app():
        db = SessionApp()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[database.get_db_auth] = override_get_db_auth
    app.dependency_overrides[database.get_db_app] = override_get_db_app

    client = TestClient(app, base_url="https://testserver")

    yield {
        "client": client,
        "app": app,
        "SessionAuth": SessionAuth,
        "SessionApp": SessionApp,
        "engine_auth": eng_auth,
        "engine_app": eng_app,
        "upload_dir": temp_env["upload_dir"],
        "auth_url": temp_env["auth_url"],
        "app_url": temp_env["app_url"],
    }

    app.dependency_overrides.clear()
    eng_auth.dispose()
    eng_app.dispose()


def create_user_and_tenant(
    SessionAuth,
    *,
    email: str,
    password: str = "StrongPass123!",
    full_name: str = "Test User",
    tenant_name: str = "Empresa Teste LTDA",
    tenant_cnpj: str = "11222333000181",
    role: str = "TENANT_ADMIN",
    is_active: bool = True,
    is_superuser: bool = False,
):
    from app.core import security
    from app.models.tenant import Tenant
    from app.models.user import User

    db = SessionAuth()
    try:
        tenant = db.query(Tenant).filter(Tenant.cnpj == tenant_cnpj).first()
        if not tenant:
            tenant = Tenant(name=tenant_name, cnpj=tenant_cnpj, is_active=True)
            db.add(tenant)
            db.flush()
        user_kwargs = {
            "email": email,
            "hashed_password": security.get_password_hash(password),
            "full_name": full_name,
            "tenant_id": tenant.id,
            "is_active": is_active,
            "is_superuser": is_superuser,
        }
        if hasattr(User, "role"):
            user_kwargs["role"] = role
        user = User(**user_kwargs)
        db.add(user)
        db.commit()
        db.refresh(tenant)
        db.refresh(user)
        return tenant.id, user.id
    finally:
        db.close()


def login_client(client: TestClient, email: str, password: str = "StrongPass123!") -> tuple[dict, str]:
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, f"Login failed: {resp.status_code} {resp.text}"
    csrf_token = resp.cookies.get("csrf_token") or resp.json().get("csrf_token", "")
    return resp.json(), csrf_token


def configure_tenant_fiscal_settings(SessionAuth, tenant_id: int) -> None:
    from app.models.tenant import Tenant

    with SessionAuth() as db:
        tenant = db.query(Tenant).filter(Tenant.id == tenant_id).first()
        assert tenant is not None
        tenant.uf = "SP"
        tenant.cod_mun = "3550308"
        tenant.inscricao_estadual = "123456789012"
        tenant.inscricao_municipal = "98765432"
        tenant.tax_regime = "LUCRO_PRESUMIDO"
        tenant.accountant_name = "MARIA CONTADORA"
        tenant.accountant_cpf = "52998224725"
        tenant.accountant_crc = "1SP123456/O-0"
        tenant.accountant_cnpj = "11444777000161"
        tenant.accountant_phone = "11988887777"
        tenant.accountant_email = "maria@contabilidade.com.br"
        tenant.accountant_cod_mun = "3550308"
        tenant.pis_darf_cod_rec = "810902"
        tenant.cofins_darf_cod_rec = "217201"
        db.commit()
