import io
import json
from datetime import datetime, timezone
from pathlib import Path

import pymupdf
from PIL import Image

from app.models.invoice import Invoice
from tests.conftest import create_user_and_tenant, login_client

REPO_ROOT = Path(__file__).resolve().parents[2]
CONTRACT_PATH = REPO_ROOT / "contracts" / "api-contract.json"


def _load_contract() -> dict:
    assert CONTRACT_PATH.exists(), f"Shared contract fixture missing at {CONTRACT_PATH}"
    return json.loads(CONTRACT_PATH.read_text(encoding="utf-8"))


def _make_valid_pdf_bytes() -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text(
        (72, 72),
        (
            "PREFEITURA MUNICIPAL\n"
            "Numero da Nota: 2026999\n"
            "CNPJ Prestador: 11.222.333/0001-81\n"
            "Data de Emissao: 10/05/2026\n"
            "Valor Total: R$ 1.500,00\n"
            "Consultoria de Software\n"
        ),
    )
    data = doc.tobytes()
    doc.close()
    return data


def _make_valid_png_bytes() -> bytes:
    buf = io.BytesIO()
    img = Image.new("RGB", (16, 16), color=(20, 90, 200))
    img.save(buf, format="PNG")
    return buf.getvalue()


def _valid_fiscal_settings_payload() -> dict:
    return {
        "uf": "SP",
        "cod_mun": "3550308",
        "inscricao_municipal": "987654",
        "inscricao_estadual": "123456789",
        "suframa": None,
        "tax_regime": "LUCRO_PRESUMIDO",
        "ind_ativ": "1",
        "cprb_enabled": False,
        "is_financial_institution": False,
        "accountant_name": "Maria Contadora",
        "accountant_cpf": "52998224725",
        "accountant_crc": "1SP123456/O-1",
        "accountant_cnpj": "11444777000161",
        "accountant_phone": "11988887777",
        "accountant_email": "maria@contabil.com.br",
        "accountant_cod_mun": "3550308",
        "pis_darf_cod_rec": "810902",
        "cofins_darf_cod_rec": "217201",
    }


class TestSharedApiContractPython:
    def test_cookie_csrf_auth_refresh_and_logout_match_contract(self, app_context):
        contract = _load_contract()
        cookie_spec = contract["authModes"]["cookie"]
        client = app_context["client"]

        create_user_and_tenant(
            app_context["SessionAuth"],
            email="contract-admin@empresa.com",
            tenant_cnpj="11222333000181",
            role="TENANT_ADMIN",
        )

        # Login returns {user, csrf_token, expires_in} and sets cookies (never access_token in JSON)
        login_resp = client.post(
            f"/api/v1{cookie_spec['login']['path']}",
            json={"email": "contract-admin@empresa.com", "password": "StrongPass123!"},
        )
        assert login_resp.status_code == 200
        body = login_resp.json()
        for field in cookie_spec["login"]["responseFields"]:
            assert field in body
        assert "access_token" not in body

        csrf = body["csrf_token"]
        csrf_header_name = cookie_spec["csrfHeader"]

        # GET /auth/me and /auth/csrf
        me_resp = client.get(f"/api/v1{cookie_spec['sessionBootstrap']['path']}")
        assert me_resp.status_code == 200
        assert me_resp.json()["user"]["role"] == "TENANT_ADMIN"

        csrf_resp = client.get(f"/api/v1{cookie_spec['csrfBootstrap']['path']}")
        assert csrf_resp.status_code == 200
        assert csrf_resp.json()["csrf_token"]

        # Mutating call without CSRF header -> 403
        no_csrf = client.post(
            "/api/v1/contracts/",
            json={
                "client_name": "Cliente Sem CSRF",
                "client_cnpj": "11222333000181",
                "start_date": "2026-05-10T00:00:00",
            },
        )
        assert no_csrf.status_code == 403

        # Refresh with CSRF rotates token
        refresh_resp = client.post(
            f"/api/v1{cookie_spec['refresh']['path']}",
            headers={csrf_header_name: csrf},
        )
        assert refresh_resp.status_code == 200
        new_csrf = refresh_resp.json()["csrf_token"]
        assert new_csrf and new_csrf != csrf

        # Logout with CSRF revokes session
        logout_resp = client.post(
            f"/api/v1{cookie_spec['logout']['path']}",
            headers={csrf_header_name: new_csrf},
        )
        assert logout_resp.status_code == 200
        assert client.get(f"/api/v1{cookie_spec['sessionBootstrap']['path']}").status_code == 401

    def test_uploads_downloads_and_contract_iso_datetime_match_contract(self, app_context):
        contract = _load_contract()
        client = app_context["client"]

        create_user_and_tenant(
            app_context["SessionAuth"],
            email="contract-ops@empresa.com",
            tenant_cnpj="11222333000181",
            role="TENANT_ADMIN",
        )
        _, csrf = login_client(client, "contract-ops@empresa.com")
        csrf_hdr = {contract["authModes"]["cookie"]["csrfHeader"]: csrf}

        # Contract creation with ISO datetime & status toggle
        c_resp = client.post(
            "/api/v1/contracts/",
            json={
                "client_name": "ACME Ltda",
                "client_cnpj": "11444777000161",
                "total_value": 2500.0,
                "start_date": "2026-05-10T00:00:00",
            },
            headers=csrf_hdr,
        )
        assert c_resp.status_code == 200
        contract_id = c_resp.json()["id"]

        st_resp = client.patch(
            f"/api/v1/contracts/{contract_id}/status",
            json={"status": "INACTIVE"},
            headers=csrf_hdr,
        )
        assert st_resp.status_code == 200
        assert st_resp.json()["status"] == "INACTIVE"

        # Service Order multipart creation + PNG download with nosniff
        os_resp = client.post(
            contract["uploads"]["serviceOrder"]["path"],
            data={"contract_id": str(contract_id), "description": "Suporte", "value": "500.0"},
            files={"file": ("evidencia.png", _make_valid_png_bytes(), "image/png")},
            headers=csrf_hdr,
        )
        assert os_resp.status_code == 200
        os_body = os_resp.json()
        assert os_body["status"] in contract["uploads"]["serviceOrder"]["statuses"]

        os_dl = client.get(f"/api/v1/service-orders/{os_body['id']}/file")
        assert os_dl.status_code == 200
        assert os_dl.headers.get("x-content-type-options") == "nosniff"
        assert "image/png" in (os_dl.headers.get("content-type") or "")

        # Invoice upload: valid PDF -> 200, XML -> 415
        upload_path = contract["uploads"]["invoice"]["path"]
        xml_resp = client.post(
            upload_path,
            files={"file": ("nota.xml", b"<nfse/>", "application/xml")},
            headers=csrf_hdr,
        )
        assert xml_resp.status_code == 415

        pdf_resp = client.post(
            upload_path,
            files={"file": ("nota.pdf", _make_valid_pdf_bytes(), "application/pdf")},
            headers=csrf_hdr,
        )
        assert pdf_resp.status_code == 200
        inv_id = pdf_resp.json()["invoice_id"]

        # Paginated list includes X-Total-Count
        list_resp = client.get("/api/v1/invoices/?limit=50&offset=0")
        assert list_resp.status_code == 200
        assert int(list_resp.headers["x-total-count"]) >= 1

        # Authenticated PDF download has nosniff; /uploads/* is forbidden/absent
        inv_dl = client.get(f"/api/v1/invoices/{inv_id}/file")
        assert inv_dl.status_code == 200
        assert inv_dl.headers.get("x-content-type-options") == "nosniff"
        assert client.get(f"{contract['downloads']['forbiddenPrefix']}secret.pdf").status_code == 404

    def test_fiscal_settings_invoice_fiscal_patch_and_sped_envelope_match_contract(self, app_context):
        contract = _load_contract()
        client = app_context["client"]
        csrf_header_name = contract["authModes"]["cookie"]["csrfHeader"]

        tenant_a_id, _ = create_user_and_tenant(
            app_context["SessionAuth"],
            email="fiscal-admin-a@empresa.com",
            tenant_cnpj="11222333000181",
            role="TENANT_ADMIN",
        )
        create_user_and_tenant(
            app_context["SessionAuth"],
            email="fiscal-member-a@empresa.com",
            tenant_cnpj="11222333000181",
            role="MEMBER",
        )
        tenant_b_id, _ = create_user_and_tenant(
            app_context["SessionAuth"],
            email="fiscal-admin-b@empresa.com",
            tenant_cnpj="11444777000161",
            role="TENANT_ADMIN",
        )

        # MEMBER receives 403 on GET/PUT /api/v1/tenant/fiscal-settings
        _, member_csrf = login_client(client, "fiscal-member-a@empresa.com")
        fs_get_route = contract["tenantFiscalSettings"]["routes"]["get"]
        fs_put_route = contract["tenantFiscalSettings"]["routes"]["put"]
        assert client.get(fs_get_route).status_code == contract["tenantFiscalSettings"]["nonAdminStatus"]
        assert (
            client.put(
                fs_put_route,
                json=_valid_fiscal_settings_payload(),
                headers={csrf_header_name: member_csrf},
            ).status_code
            == contract["tenantFiscalSettings"]["nonAdminStatus"]
        )

        # TENANT_ADMIN: H2 violation -> 422; valid PUT -> 200 scoped to Tenant A
        _, admin_a_csrf = login_client(client, "fiscal-admin-a@empresa.com")
        bad_h2 = _valid_fiscal_settings_payload()
        bad_h2["tax_regime"] = "SIMPLES_NACIONAL"
        bad_h2["cprb_enabled"] = True
        bad_resp = client.put(fs_put_route, json=bad_h2, headers={csrf_header_name: admin_a_csrf})
        assert bad_resp.status_code == 422
        assert "errors" in bad_resp.json()["detail"]

        valid_put = _valid_fiscal_settings_payload()
        valid_put["tenant_id"] = tenant_b_id  # must be ignored by backend
        ok_resp = client.put(fs_put_route, json=valid_put, headers={csrf_header_name: admin_a_csrf})
        assert ok_resp.status_code == 200
        assert ok_resp.json()["id"] == tenant_a_id

        # Seed eligible + simulated invoice in Tenant A
        with app_context["SessionApp"]() as db:
            inv = Invoice(
                tenant_id=tenant_a_id,
                invoice_number="NF-100",
                total_value=1000.0,
                status="PROCESSADO",
                is_simulated=False,
                created_at=datetime.now(timezone.utc),
            )
            sim = Invoice(
                tenant_id=tenant_a_id,
                invoice_number="SIM-100",
                total_value=500.0,
                status="SIMULADA",
                is_simulated=True,
                created_at=datetime.now(timezone.utc),
            )
            db.add_all([inv, sim])
            db.commit()
            db.refresh(inv)
            db.refresh(sim)
            inv_id = inv.id
            sim_id = sim.id

        # SIMULADA blocked with 422
        sim_resp = client.patch(
            f"/api/v1/invoices/{sim_id}/fiscal-data",
            json={"cst_pis": "01"},
            headers={csrf_header_name: admin_a_csrf},
        )
        assert sim_resp.status_code == contract["invoiceFiscalData"]["simulatedBlockedStatus"]

        # Eligible PATCH with B2B 0150, then atomic recipient_cnpj: null clear
        b2b_resp = client.patch(
            f"/api/v1/invoices/{inv_id}/fiscal-data",
            json={
                "issue_date": "2026-05-10",
                "cst_pis": "01",
                "cst_cofins": "01",
                "aliq_pis": 0.65,
                "aliq_cofins": 3.0,
                "recipient_cnpj": "11444777000161",
                "recipient_name": "Tomador SA",
                "recipient_cod_pais": contract["invoiceFiscalData"]["b2bParticipant"]["requiredCodPais"],
                "recipient_cod_mun": "3550308",
                "recipient_address": "Av Paulista 1000",
            },
            headers={csrf_header_name: admin_a_csrf},
        )
        assert b2b_resp.status_code == 200
        assert b2b_resp.json()["recipient_cnpj"] == "11444777000161"

        clear_resp = client.patch(
            f"/api/v1/invoices/{inv_id}/fiscal-data",
            json=contract["invoiceFiscalData"]["b2bParticipant"]["clearPayload"],
            headers={csrf_header_name: admin_a_csrf},
        )
        assert clear_resp.status_code == 200
        cleared = clear_resp.json()
        assert cleared["recipient_cnpj"] is None
        assert cleared["recipient_name"] is None
        assert cleared["recipient_cod_pais"] is None

        # SPED 2027-01 returns structured 422
        sped_err = client.get("/api/v1/reports/sped/2027-01")
        assert sped_err.status_code == 422
        assert isinstance(sped_err.json()["detail"].get("errors"), list)

        # Cross-tenant PATCH returns 404 & Tenant B fiscal settings untouched
        _, admin_b_csrf = login_client(client, "fiscal-admin-b@empresa.com")
        assert (
            client.patch(
                f"/api/v1/invoices/{inv_id}/fiscal-data",
                json={"cst_pis": "01"},
                headers={csrf_header_name: admin_b_csrf},
            ).status_code
            == contract["invoiceFiscalData"]["crossTenantStatus"]
        )
        tenant_b_fs = client.get(fs_get_route)
        assert tenant_b_fs.status_code == 200
        assert tenant_b_fs.json()["uf"] is None
