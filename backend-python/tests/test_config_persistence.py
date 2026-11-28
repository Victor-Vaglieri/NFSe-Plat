from pathlib import Path

import pytest
from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings
from tests.conftest import TEST_SECRET_KEY, run_alembic


class TestProductionConfigValidation:
    def test_production_with_only_legacy_database_url_fails_explicitly(self, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.setenv("ENVIRONMENT", "production")
        monkeypatch.setenv("SECRET_KEY", TEST_SECRET_KEY)
        monkeypatch.setenv("DATABASE_URL", "postgresql://user:pass@db.example.com:5432/nfse")
        monkeypatch.delenv("AUTH_DATABASE_URL", raising=False)
        monkeypatch.delenv("APP_DATABASE_URL", raising=False)
        monkeypatch.setenv("UPLOAD_DIR", "/var/data/nfse/uploads")

        with pytest.raises(ValidationError) as exc_info:
            Settings(_env_file=None)

        err_msg = str(exc_info.value)
        assert "AUTH_DATABASE_URL" in err_msg
        assert "APP_DATABASE_URL" in err_msg

    def test_production_rejects_sqlite_database_urls(self, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.setenv("ENVIRONMENT", "production")
        monkeypatch.setenv("SECRET_KEY", TEST_SECRET_KEY)
        monkeypatch.setenv("AUTH_DATABASE_URL", "sqlite:///../auth.db")
        monkeypatch.setenv("APP_DATABASE_URL", "sqlite:///../nfse.db")
        monkeypatch.setenv("UPLOAD_DIR", "/var/data/nfse/uploads")

        with pytest.raises(ValidationError) as exc_info:
            Settings(_env_file=None)
        assert "sqlite" in str(exc_info.value).lower() or "postgresql" in str(exc_info.value).lower()

    def test_production_requires_explicit_upload_dir(self, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.setenv("ENVIRONMENT", "production")
        monkeypatch.setenv("SECRET_KEY", TEST_SECRET_KEY)
        monkeypatch.setenv("AUTH_DATABASE_URL", "postgresql://user:pass@db.example.com:5432/auth")
        monkeypatch.setenv("APP_DATABASE_URL", "postgresql://user:pass@db.example.com:5432/app")
        monkeypatch.delenv("UPLOAD_DIR", raising=False)

        with pytest.raises(ValidationError) as exc_info:
            Settings(_env_file=None)
        assert "UPLOAD_DIR" in str(exc_info.value)

    def test_production_valid_postgres_urls_and_normalization(self, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.setenv("ENVIRONMENT", "production")
        monkeypatch.setenv("SECRET_KEY", TEST_SECRET_KEY)
        monkeypatch.setenv("AUTH_DATABASE_URL", "postgres://user:pass@db.example.com:5432/auth")
        monkeypatch.setenv("APP_DATABASE_URL", "postgres://user:pass@db.example.com:5432/app")
        monkeypatch.setenv("UPLOAD_DIR", "/var/data/nfse/uploads")
        monkeypatch.setenv("CORS_ALLOWED_ORIGINS", "https://nfse.vercel.app")

        cfg = Settings(_env_file=None)
        assert cfg.AUTH_DATABASE_URL.startswith("postgresql://")
        assert cfg.APP_DATABASE_URL.startswith("postgresql://")
        assert cfg.UPLOAD_DIR == "/var/data/nfse/uploads"
        assert cfg.CORS_ALLOWED_ORIGINS == ["https://nfse.vercel.app"]

    @pytest.mark.parametrize(
        "cors_value",
        [
            None,
            "",
            "   ",
            "http://localhost:3000",
            "http://nfse.vercel.app",
            "https://nfse.vercel.app,http://insecure.example.com",
        ],
    )
    def test_production_requires_explicit_non_empty_https_cors_origins(
        self, monkeypatch: pytest.MonkeyPatch, cors_value
    ):
        monkeypatch.setenv("ENVIRONMENT", "production")
        monkeypatch.setenv("SECRET_KEY", TEST_SECRET_KEY)
        monkeypatch.setenv("AUTH_DATABASE_URL", "postgresql://user:pass@db.example.com:5432/auth")
        monkeypatch.setenv("APP_DATABASE_URL", "postgresql://user:pass@db.example.com:5432/app")
        monkeypatch.setenv("UPLOAD_DIR", "/var/data/nfse/uploads")
        if cors_value is None:
            monkeypatch.delenv("CORS_ALLOWED_ORIGINS", raising=False)
        else:
            monkeypatch.setenv("CORS_ALLOWED_ORIGINS", cors_value)

        with pytest.raises(ValidationError) as exc_info:
            Settings(_env_file=None)
        assert "CORS_ALLOWED_ORIGINS" in str(exc_info.value) or "https" in str(exc_info.value).lower()


class TestPersistenceAcrossReload:
    def test_records_and_files_persist_across_engine_recreation(self, tmp_path: Path):
        auth_url = f"sqlite:///{(tmp_path / 'auth.db').as_posix()}"
        app_url = f"sqlite:///{(tmp_path / 'app.db').as_posix()}"
        upload_dir = tmp_path / "uploads"
        upload_dir.mkdir()

        assert run_alembic("auth", ["upgrade", "head"], auth_url).returncode == 0
        assert run_alembic("app", ["upgrade", "head"], app_url).returncode == 0

        from app.models.invoice import Invoice
        from app.models.tenant import Tenant

        eng_auth_1 = create_engine(auth_url, connect_args={"check_same_thread": False})
        eng_app_1 = create_engine(app_url, connect_args={"check_same_thread": False})
        SAuth1 = sessionmaker(bind=eng_auth_1)
        SApp1 = sessionmaker(bind=eng_app_1)

        with SAuth1() as db_auth:
            tenant = Tenant(name="Persisted Co", cnpj="11222333000181")
            db_auth.add(tenant)
            db_auth.commit()
            tid = tenant.id

        stored_file = upload_dir / "persisted.pdf"
        stored_file.write_bytes(b"%PDF-1.4 persisted")

        with SApp1() as db_app:
            inv = Invoice(
                tenant_id=tid,
                invoice_number="INV-100",
                total_value=500.0,
                status="PROCESSADO",
                file_path="persisted.pdf",
            )
            db_app.add(inv)
            db_app.commit()
            inv_id = inv.id

        eng_auth_1.dispose()
        eng_app_1.dispose()

        # Reopen fresh engines simulating restart
        eng_auth_2 = create_engine(auth_url, connect_args={"check_same_thread": False})
        eng_app_2 = create_engine(app_url, connect_args={"check_same_thread": False})
        SAuth2 = sessionmaker(bind=eng_auth_2)
        SApp2 = sessionmaker(bind=eng_app_2)

        with SAuth2() as db_auth:
            loaded_tenant = db_auth.query(Tenant).filter(Tenant.id == tid).first()
            assert loaded_tenant is not None
            assert loaded_tenant.cnpj == "11222333000181"

        with SApp2() as db_app:
            loaded_inv = db_app.query(Invoice).filter(Invoice.id == inv_id).first()
            assert loaded_inv is not None
            assert loaded_inv.invoice_number == "INV-100"

        assert stored_file.read_bytes() == b"%PDF-1.4 persisted"
        eng_auth_2.dispose()
        eng_app_2.dispose()
