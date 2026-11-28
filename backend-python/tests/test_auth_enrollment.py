import pytest
from sqlalchemy.exc import IntegrityError

from tests.conftest import create_user_and_tenant, login_client

VALID_CNPJ_1 = "11.222.333/0001-81"
VALID_CNPJ_1_DIGITS = "11222333000181"
VALID_CNPJ_2 = "11.444.777/0001-61"
VALID_CNPJ_2_DIGITS = "11444777000161"
INVALID_CNPJ_CHECK_DIGIT = "11.222.333/0001-99"
INVALID_CNPJ_REPEATED = "00.000.000/0000-00"


class TestTenantSelfServiceEnrollment:
    def test_new_tenant_registration_creates_tenant_admin_not_superuser(self, app_context):
        client = app_context["client"]
        resp = client.post(
            "/api/v1/auth/register",
            json={
                "email": "founder@empresa1.com",
                "password": "StrongPassword123!",
                "full_name": "Fundador Um",
                "tenant_name": "Empresa Um LTDA",
                "tenant_cnpj": VALID_CNPJ_1,
            },
        )
        assert resp.status_code == 201, resp.text
        data = resp.json()
        assert data["email"] == "founder@empresa1.com"
        assert data["role"] == "TENANT_ADMIN"
        assert data.get("is_superuser") is False

        from app.models.tenant import Tenant
        from app.models.user import User

        with app_context["SessionAuth"]() as db:
            tenant = db.query(Tenant).filter(Tenant.cnpj == VALID_CNPJ_1_DIGITS).first()
            user = db.query(User).filter(User.email == "founder@empresa1.com").first()
            assert tenant is not None
            assert user is not None
            assert user.tenant_id == tenant.id
            assert user.role == "TENANT_ADMIN"
            assert user.is_superuser is False

    @pytest.mark.parametrize("bad_cnpj", [INVALID_CNPJ_CHECK_DIGIT, INVALID_CNPJ_REPEATED, "12345", ""])
    def test_invalid_cnpj_rejected_with_422(self, app_context, bad_cnpj: str):
        client = app_context["client"]
        resp = client.post(
            "/api/v1/auth/register",
            json={
                "email": "badcnpj@empresa.com",
                "password": "StrongPassword123!",
                "full_name": "Bad CNPJ",
                "tenant_name": "Invalid Co",
                "tenant_cnpj": bad_cnpj,
            },
        )
        assert resp.status_code == 422

    def test_existing_cnpj_rejected_with_409_and_no_hijack(self, app_context):
        client = app_context["client"]
        create_user_and_tenant(
            app_context["SessionAuth"],
            email="victim@empresa1.com",
            tenant_name="Empresa Vitima LTDA",
            tenant_cnpj=VALID_CNPJ_1_DIGITS,
            role="TENANT_ADMIN",
        )

        # Attacker attempts to register using victim's CNPJ (formatted differently)
        resp = client.post(
            "/api/v1/auth/register",
            json={
                "email": "attacker@evil.com",
                "password": "StrongPassword123!",
                "full_name": "Attacker",
                "tenant_name": "Fake Name",
                "tenant_cnpj": VALID_CNPJ_1,
            },
        )
        assert resp.status_code == 409
        assert "Empresa Vitima" not in resp.text

        # Attacker must not exist or be able to log in
        login_resp = client.post(
            "/api/v1/auth/login",
            json={"email": "attacker@evil.com", "password": "StrongPassword123!"},
        )
        assert login_resp.status_code == 401

    def test_legacy_punctuated_cnpj_in_db_still_blocked_with_409(self, app_context):
        client = app_context["client"]
        # Seed a legacy punctuated CNPJ directly in tenants table as defense-in-depth check
        create_user_and_tenant(
            app_context["SessionAuth"],
            email="legacy_owner@empresa1.com",
            tenant_name="Empresa Legada LTDA",
            tenant_cnpj=VALID_CNPJ_1,
            role="TENANT_ADMIN",
        )
        for attempt_cnpj in (VALID_CNPJ_1, VALID_CNPJ_1_DIGITS):
            resp = client.post(
                "/api/v1/auth/register",
                json={
                    "email": f"dup_{attempt_cnpj[:2]}@evil.com",
                    "password": "StrongPassword123!",
                    "full_name": "Dup",
                    "tenant_name": "Duplicate Attempt",
                    "tenant_cnpj": attempt_cnpj,
                },
            )
            assert resp.status_code == 409

    def test_whitespace_only_invite_token_normalized_to_none_for_new_tenant_signup(self, app_context):
        client = app_context["client"]
        resp = client.post(
            "/api/v1/auth/register",
            json={
                "email": "ws_invite@empresa2.com",
                "password": "StrongPassword123!",
                "full_name": "Whitespace Invite",
                "tenant_name": "Empresa Espacos LTDA",
                "tenant_cnpj": VALID_CNPJ_2,
                "invite_token": "   ",
            },
        )
        assert resp.status_code == 201, resp.text
        assert resp.json()["role"] == "TENANT_ADMIN"

    def test_atomic_rollback_on_user_creation_failure_leaves_no_orphan_tenant(
        self, app_context, monkeypatch: pytest.MonkeyPatch
    ):
        client = app_context["client"]
        from sqlalchemy.orm import Session

        from app.models.tenant import Tenant

        original_commit = Session.commit
        call_count = {"n": 0}

        def failing_commit(self):
            call_count["n"] += 1
            raise IntegrityError("INSERT INTO users ...", {}, Exception("simulated race"))

        monkeypatch.setattr(Session, "commit", failing_commit)
        resp = client.post(
            "/api/v1/auth/register",
            json={
                "email": "race@empresa2.com",
                "password": "StrongPassword123!",
                "full_name": "Race User",
                "tenant_name": "Empresa Dois LTDA",
                "tenant_cnpj": VALID_CNPJ_2,
            },
        )
        monkeypatch.setattr(Session, "commit", original_commit)

        assert resp.status_code == 409
        with app_context["SessionAuth"]() as db:
            orphan = db.query(Tenant).filter(Tenant.cnpj == VALID_CNPJ_2_DIGITS).first()
            assert orphan is None


class TestTenantInvitationsAndRoles:
    def test_tenant_admin_invites_member_and_member_redeems_token(self, app_context):
        client = app_context["client"]
        tenant_id, _ = create_user_and_tenant(
            app_context["SessionAuth"],
            email="admin@empresa1.com",
            tenant_cnpj=VALID_CNPJ_1_DIGITS,
            role="TENANT_ADMIN",
        )
        _, csrf = login_client(client, "admin@empresa1.com")

        inv_resp = client.post(
            "/api/v1/auth/invitations",
            json={"email": "newmember@empresa1.com", "role": "MEMBER"},
            headers={"X-CSRF-Token": csrf},
        )
        assert inv_resp.status_code == 201, inv_resp.text
        invite_data = inv_resp.json()
        invite_token = invite_data["invite_token"]
        assert invite_token
        assert invite_data["tenant_id"] == tenant_id

        # Invitee redeems invite token
        reg_resp = client.post(
            "/api/v1/auth/register",
            json={
                "email": "newmember@empresa1.com",
                "password": "StrongPassword123!",
                "full_name": "New Member",
                "invite_token": invite_token,
            },
        )
        assert reg_resp.status_code == 201, reg_resp.text
        user_data = reg_resp.json()
        assert user_data["tenant_id"] == tenant_id
        assert user_data["role"] == "MEMBER"
        assert user_data["is_superuser"] is False

        # Reusing the same invite token must be rejected
        reuse_resp = client.post(
            "/api/v1/auth/register",
            json={
                "email": "newmember@empresa1.com",
                "password": "StrongPassword123!",
                "full_name": "Reuser",
                "invite_token": invite_token,
            },
        )
        assert reuse_resp.status_code in (400, 403, 409)

    def test_expired_tampered_or_wrong_email_invite_rejected(self, app_context):
        client = app_context["client"]
        create_user_and_tenant(
            app_context["SessionAuth"],
            email="admin2@empresa1.com",
            tenant_cnpj=VALID_CNPJ_1_DIGITS,
            role="TENANT_ADMIN",
        )
        _, csrf = login_client(client, "admin2@empresa1.com")

        inv_resp = client.post(
            "/api/v1/auth/invitations",
            json={"email": "intended@empresa1.com"},
            headers={"X-CSRF-Token": csrf},
        )
        assert inv_resp.status_code == 201
        token = inv_resp.json()["invite_token"]

        # Wrong email
        r_wrong = client.post(
            "/api/v1/auth/register",
            json={
                "email": "other@empresa1.com",
                "password": "StrongPassword123!",
                "full_name": "Other",
                "invite_token": token,
            },
        )
        assert r_wrong.status_code in (400, 403)

        # Tampered token
        r_tampered = client.post(
            "/api/v1/auth/register",
            json={
                "email": "intended@empresa1.com",
                "password": "StrongPassword123!",
                "full_name": "Intended",
                "invite_token": token + "tampered",
            },
        )
        assert r_tampered.status_code in (400, 403)

        # Expire invite in DB
        from datetime import datetime, timedelta, timezone

        from app.models.invitation import TenantInvitation

        with app_context["SessionAuth"]() as db:
            inv = db.query(TenantInvitation).first()
            inv.expires_at = datetime.now(timezone.utc) - timedelta(hours=1)
            db.commit()

        r_expired = client.post(
            "/api/v1/auth/register",
            json={
                "email": "intended@empresa1.com",
                "password": "StrongPassword123!",
                "full_name": "Intended",
                "invite_token": token,
            },
        )
        assert r_expired.status_code in (400, 403)

    def test_member_cannot_issue_invitations_403(self, app_context):
        client = app_context["client"]
        create_user_and_tenant(
            app_context["SessionAuth"],
            email="member@empresa1.com",
            tenant_cnpj=VALID_CNPJ_1_DIGITS,
            role="MEMBER",
        )
        _, csrf = login_client(client, "member@empresa1.com")

        resp = client.post(
            "/api/v1/auth/invitations",
            json={"email": "someone@empresa1.com"},
            headers={"X-CSRF-Token": csrf},
        )
        assert resp.status_code == 403
