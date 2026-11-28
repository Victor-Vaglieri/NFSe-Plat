from pathlib import Path

import pytest

from tests.conftest import create_user_and_tenant, login_client


def _seed_contract_and_os(SessionApp, tenant_id: int, *, status: str = "PENDING") -> tuple[int, int]:
    from app.models.contract import Contract
    from app.models.service_order import ServiceOrder

    with SessionApp() as db:
        contract = Contract(
            tenant_id=tenant_id,
            client_name="Tomador Cliente LTDA",
            client_cnpj="11444777000161",
            total_value=5000.0,
        )
        db.add(contract)
        db.flush()
        os_obj = ServiceOrder(
            tenant_id=tenant_id,
            contract_id=contract.id,
            description="Desenvolvimento de software fiscal",
            value=1500.0,
            status=status,
        )
        db.add(os_obj)
        db.commit()
        return contract.id, os_obj.id


def _list_files(root: Path) -> list[Path]:
    return [p for p in root.rglob("*") if p.is_file()]


class TestFailClosedBillingAndSimulation:
    def test_signing_exception_fails_closed_with_zero_files_and_no_db_mutation(
        self, app_context, monkeypatch: pytest.MonkeyPatch
    ):
        from signxml import XMLSigner

        from app.models.invoice import Invoice
        from app.models.service_order import ServiceOrder

        def broken_sign(self, *args, **kwargs):
            raise RuntimeError("Simulated HSM / certificate failure")

        monkeypatch.setattr(XMLSigner, "sign", broken_sign)

        client = app_context["client"]
        t_id, _ = create_user_and_tenant(
            app_context["SessionAuth"],
            email="billing_fail@empresa.com",
            tenant_name="Empresa Real LTDA",
            tenant_cnpj="11222333000181",
        )
        _, os_id = _seed_contract_and_os(app_context["SessionApp"], t_id)
        _, csrf = login_client(client, "billing_fail@empresa.com")

        resp = client.post(f"/api/v1/billing/issue/{os_id}", headers={"X-CSRF-Token": csrf})
        assert resp.status_code in (500, 502)
        assert _list_files(app_context["upload_dir"]) == []

        with app_context["SessionApp"]() as db:
            assert db.query(Invoice).count() == 0
            os_after = db.query(ServiceOrder).filter(ServiceOrder.id == os_id).first()
            assert os_after.status == "PENDING"

    def test_missing_signing_key_fails_closed(self, app_context, monkeypatch: pytest.MonkeyPatch):
        from app.core.config import settings
        from app.models.invoice import Invoice

        monkeypatch.setattr(settings, "SIGNING_KEY_PATH", "nonexistent_key.pem")
        client = app_context["client"]
        t_id, _ = create_user_and_tenant(
            app_context["SessionAuth"],
            email="nokey@empresa.com",
            tenant_name="Empresa Real LTDA",
            tenant_cnpj="11222333000181",
        )
        _, os_id = _seed_contract_and_os(app_context["SessionApp"], t_id)
        _, csrf = login_client(client, "nokey@empresa.com")

        resp = client.post(f"/api/v1/billing/issue/{os_id}", headers={"X-CSRF-Token": csrf})
        assert resp.status_code in (500, 502)
        # Error response must NOT leak server filesystem paths or raw exception strings
        detail = resp.json().get("detail", "")
        assert "nonexistent_key.pem" not in detail
        assert "Errno" not in detail
        assert "No such file" not in detail
        assert _list_files(app_context["upload_dir"]) == []
        with app_context["SessionApp"]() as db:
            assert db.query(Invoice).count() == 0

    def test_incomplete_tenant_fiscal_info_returns_422(self, app_context):
        from app.models.tenant import Tenant

        client = app_context["client"]
        t_id, _ = create_user_and_tenant(
            app_context["SessionAuth"],
            email="nofiscal@empresa.com",
            tenant_name="Sem CNPJ LTDA",
            tenant_cnpj="11222333000181",
        )
        with app_context["SessionAuth"]() as db:
            tenant = db.query(Tenant).filter(Tenant.id == t_id).first()
            tenant.cnpj = ""
            db.commit()

        _, os_id = _seed_contract_and_os(app_context["SessionApp"], t_id)
        _, csrf = login_client(client, "nofiscal@empresa.com")

        resp = client.post(f"/api/v1/billing/issue/{os_id}", headers={"X-CSRF-Token": csrf})
        assert resp.status_code == 422

    def test_concurrent_billing_race_returns_409_and_cleans_up_artifacts(
        self, app_context, monkeypatch: pytest.MonkeyPatch
    ):
        from app.models.invoice import Invoice
        from app.models.service_order import ServiceOrder
        from app.services.storage import DocumentStorage

        client = app_context["client"]
        t_id, _ = create_user_and_tenant(
            app_context["SessionAuth"],
            email="race_bill@empresa.com",
            tenant_name="Race Billing LTDA",
            tenant_cnpj="11222333000181",
        )
        _, os_id = _seed_contract_and_os(app_context["SessionApp"], t_id)
        _, csrf = login_client(client, "race_bill@empresa.com")

        # Simulate another concurrent request marking OS BILLED right after artifacts are saved
        original_save = DocumentStorage.save_bytes
        save_calls = {"n": 0}

        def race_save(self, *args, **kwargs):
            result = original_save(self, *args, **kwargs)
            save_calls["n"] += 1
            if save_calls["n"] == 2:
                with app_context["SessionApp"]() as other_db:
                    other_db.query(ServiceOrder).filter(ServiceOrder.id == os_id).update({"status": "BILLED"})
                    other_db.commit()
            return result

        monkeypatch.setattr(DocumentStorage, "save_bytes", race_save)

        resp = client.post(f"/api/v1/billing/issue/{os_id}", headers={"X-CSRF-Token": csrf})
        assert resp.status_code == 409, f"Expected 409 on billing race, got {resp.status_code}: {resp.text}"
        # Both newly saved artifacts must be cleaned up and zero duplicate invoices committed
        assert _list_files(app_context["upload_dir"]) == []
        with app_context["SessionApp"]() as db:
            assert db.query(Invoice).count() == 0

    def test_simulation_mode_marks_simulada_uses_real_tenant_and_signs_xml(self, app_context):
        from app.models.invoice import Invoice

        client = app_context["client"]
        t_id, _ = create_user_and_tenant(
            app_context["SessionAuth"],
            email="sim@empresa.com",
            tenant_name="Tech Real Solucoes LTDA",
            tenant_cnpj="11222333000181",
        )
        _, os_id = _seed_contract_and_os(app_context["SessionApp"], t_id)
        _, csrf = login_client(client, "sim@empresa.com")

        resp = client.post(f"/api/v1/billing/issue/{os_id}", headers={"X-CSRF-Token": csrf})
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["mode"] == "SIMULATION"
        assert body["fiscal_validity"] is False
        assert body["status"] == "SIMULADA"
        inv_id = body["invoice_id"]
        assert body["pdf_url"] == f"/api/v1/invoices/{inv_id}/file"
        assert body["xml_url"] == f"/api/v1/invoices/{inv_id}/xml"

        with app_context["SessionApp"]() as db:
            inv = db.query(Invoice).filter(Invoice.id == inv_id).first()
            assert inv is not None
            assert inv.status == "SIMULADA"
            assert inv.is_simulated is True
            assert inv.environment == "SIMULATION"
            assert inv.issuer_cnpj == "11222333000181"
            assert inv.issuer_name == "Tech Real Solucoes LTDA"
            assert "00000000000191" not in (inv.raw_extracted_text or "")
            assert "Mock NFSe SaaS" not in (inv.issuer_name or "")
            assert "Signature" in (inv.raw_extracted_text or "")

        # Authenticated download endpoints serve both PDF and XML
        pdf_resp = client.get(body["pdf_url"])
        assert pdf_resp.status_code == 200
        assert pdf_resp.content.startswith(b"%PDF-")

        xml_resp = client.get(body["xml_url"])
        assert xml_resp.status_code == 200
        assert b"Signature" in xml_resp.content

    def test_production_mode_blocked_with_503(self, app_context, monkeypatch: pytest.MonkeyPatch):
        from app.core.config import settings
        from app.models.invoice import Invoice

        monkeypatch.setattr(settings, "BILLING_MODE", "PRODUCTION")
        client = app_context["client"]
        t_id, _ = create_user_and_tenant(
            app_context["SessionAuth"],
            email="prod@empresa.com",
            tenant_name="Empresa Prod LTDA",
            tenant_cnpj="11222333000181",
        )
        _, os_id = _seed_contract_and_os(app_context["SessionApp"], t_id)
        _, csrf = login_client(client, "prod@empresa.com")

        resp = client.post(f"/api/v1/billing/issue/{os_id}", headers={"X-CSRF-Token": csrf})
        assert resp.status_code in (501, 503)
        assert _list_files(app_context["upload_dir"]) == []
        with app_context["SessionApp"]() as db:
            assert db.query(Invoice).count() == 0

    def test_duplicate_billing_and_cross_tenant_os_rejected(self, app_context):
        client = app_context["client"]
        t1_id, _ = create_user_and_tenant(
            app_context["SessionAuth"],
            email="dup1@empresa.com",
            tenant_name="Empresa 1",
            tenant_cnpj="11222333000181",
        )
        create_user_and_tenant(
            app_context["SessionAuth"],
            email="dup2@empresa.com",
            tenant_name="Empresa 2",
            tenant_cnpj="11444777000161",
        )
        _, os_billed_id = _seed_contract_and_os(app_context["SessionApp"], t1_id, status="BILLED")
        _, os_pending_id = _seed_contract_and_os(app_context["SessionApp"], t1_id, status="PENDING")

        _, csrf1 = login_client(client, "dup1@empresa.com")
        r_dup = client.post(f"/api/v1/billing/issue/{os_billed_id}", headers={"X-CSRF-Token": csrf1})
        assert r_dup.status_code in (400, 409)

        _, csrf2 = login_client(client, "dup2@empresa.com")
        r_cross = client.post(f"/api/v1/billing/issue/{os_pending_id}", headers={"X-CSRF-Token": csrf2})
        assert r_cross.status_code == 404
