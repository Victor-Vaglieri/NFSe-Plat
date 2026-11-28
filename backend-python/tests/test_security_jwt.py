from datetime import datetime, timedelta, timezone

import jwt
import pytest
from pydantic import ValidationError

from app.core.config import Settings
from tests.conftest import TEST_SECRET_KEY, create_user_and_tenant

LEGACY_DEFAULT_SECRET = "supersecretkey-change-this-in-production"
PLACEHOLDER_SECRET = "sua_chave_secreta_super_segura_aqui"
ENV_EXAMPLE_PLACEHOLDER = "replace-with-a-random-secret-key-at-least-32-bytes-long"


class TestSecretKeyValidation:
    def test_missing_secret_key_raises_validation_error(self, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.delenv("SECRET_KEY", raising=False)
        with pytest.raises(ValidationError):
            Settings(_env_file=None)

    def test_short_secret_key_raises_validation_error(self, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.setenv("SECRET_KEY", "abc-too-short")
        with pytest.raises(ValidationError):
            Settings(_env_file=None)

    @pytest.mark.parametrize(
        "bad_secret",
        [
            LEGACY_DEFAULT_SECRET,
            PLACEHOLDER_SECRET,
            ENV_EXAMPLE_PLACEHOLDER,
            "replace-with-any-other-placeholder-key-value-32chars",
            "   ",
        ],
    )
    def test_known_placeholder_secret_raises_validation_error(
        self, monkeypatch: pytest.MonkeyPatch, bad_secret: str
    ):
        monkeypatch.setenv("SECRET_KEY", bad_secret)
        with pytest.raises(ValidationError):
            Settings(_env_file=None)

    def test_strong_secret_key_passes_validation(self, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.setenv("SECRET_KEY", TEST_SECRET_KEY)
        cfg = Settings(_env_file=None)
        assert cfg.SECRET_KEY == TEST_SECRET_KEY
        assert cfg.ACCESS_TOKEN_EXPIRE_MINUTES == 15


class TestJwtEnforcement:
    def test_valid_token_authenticates_active_user(self, app_context):
        client = app_context["client"]
        tenant_id, user_id = create_user_and_tenant(
            app_context["SessionAuth"],
            email="active@empresa.com",
            tenant_cnpj="11222333000181",
        )
        from app.core.security import create_access_token

        token = create_access_token(subject=user_id, tenant_id=tenant_id)
        resp = client.get("/api/v1/invoices/", cookies={"access_token": token})
        assert resp.status_code == 200

    def test_legacy_default_secret_token_rejected_with_401(self, app_context):
        client = app_context["client"]
        tenant_id, user_id = create_user_and_tenant(
            app_context["SessionAuth"],
            email="victim@empresa.com",
            tenant_cnpj="11222333000181",
        )
        forged = jwt.encode(
            {
                "sub": str(user_id),
                "tenant_id": tenant_id,
                "exp": datetime.now(timezone.utc) + timedelta(minutes=15),
            },
            LEGACY_DEFAULT_SECRET,
            algorithm="HS256",
        )
        resp = client.get("/api/v1/invoices/", cookies={"access_token": forged})
        assert resp.status_code == 401

    def test_expired_token_rejected_with_401(self, app_context):
        client = app_context["client"]
        tenant_id, user_id = create_user_and_tenant(
            app_context["SessionAuth"],
            email="expired@empresa.com",
            tenant_cnpj="11222333000181",
        )
        from app.core.security import create_access_token

        expired = create_access_token(
            subject=user_id,
            tenant_id=tenant_id,
            expires_delta=timedelta(seconds=-10),
        )
        resp = client.get("/api/v1/invoices/", cookies={"access_token": expired})
        assert resp.status_code == 401

    def test_wrong_key_and_alg_none_rejected_with_401(self, app_context):
        client = app_context["client"]
        tenant_id, user_id = create_user_and_tenant(
            app_context["SessionAuth"],
            email="tamper@empresa.com",
            tenant_cnpj="11222333000181",
        )
        wrong_key_tok = jwt.encode(
            {
                "sub": str(user_id),
                "tenant_id": tenant_id,
                "exp": datetime.now(timezone.utc) + timedelta(minutes=15),
            },
            "another-totally-different-secret-key-32-chars",
            algorithm="HS256",
        )
        resp1 = client.get("/api/v1/invoices/", cookies={"access_token": wrong_key_tok})
        assert resp1.status_code == 401

        alg_none_tok = jwt.encode(
            {
                "sub": str(user_id),
                "tenant_id": tenant_id,
                "exp": datetime.now(timezone.utc) + timedelta(minutes=15),
            },
            key=None,
            algorithm="none",
        )
        resp2 = client.get("/api/v1/invoices/", cookies={"access_token": alg_none_tok})
        assert resp2.status_code == 401

    def test_inactive_user_and_mismatched_tenant_rejected(self, app_context):
        client = app_context["client"]
        tenant_id, inactive_user_id = create_user_and_tenant(
            app_context["SessionAuth"],
            email="inactive@empresa.com",
            tenant_cnpj="11222333000181",
            is_active=False,
        )
        tenant2_id, active_user_id = create_user_and_tenant(
            app_context["SessionAuth"],
            email="active2@empresa.com",
            tenant_cnpj="11444777000161",
            is_active=True,
        )
        from app.core.security import create_access_token

        inactive_tok = create_access_token(subject=inactive_user_id, tenant_id=tenant_id)
        resp_inactive = client.get("/api/v1/invoices/", cookies={"access_token": inactive_tok})
        assert resp_inactive.status_code in (401, 403)

        mismatched_tok = create_access_token(subject=active_user_id, tenant_id=tenant_id)
        assert tenant2_id != tenant_id
        resp_mismatch = client.get("/api/v1/invoices/", cookies={"access_token": mismatched_tok})
        assert resp_mismatch.status_code in (401, 403)

    def test_previous_secret_key_rotation_decodes_until_retired(
        self, app_context, monkeypatch: pytest.MonkeyPatch
    ):
        from app.core.config import settings

        client = app_context["client"]
        tenant_id, user_id = create_user_and_tenant(
            app_context["SessionAuth"],
            email="rotated@empresa.com",
            tenant_cnpj="11222333000181",
        )
        old_key = "old-production-signing-key-with-sufficient-entropy-32bytes"
        monkeypatch.setattr(settings, "PREVIOUS_SECRET_KEY", old_key)

        rotated_tok = jwt.encode(
            {
                "sub": str(user_id),
                "tenant_id": tenant_id,
                "type": "access",
                "exp": datetime.now(timezone.utc) + timedelta(minutes=15),
            },
            old_key,
            algorithm="HS256",
        )
        assert client.get("/api/v1/invoices/", cookies={"access_token": rotated_tok}).status_code == 200

        monkeypatch.setattr(settings, "PREVIOUS_SECRET_KEY", None)
        assert client.get("/api/v1/invoices/", cookies={"access_token": rotated_tok}).status_code == 401
