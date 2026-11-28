from pathlib import Path

import pytest

from tests.conftest import create_user_and_tenant, login_client


def _make_pdf_bytes(text: str = "Nota Fiscal de Servicos Eletronica - Numero da Nota: 999") -> bytes:
    import pymupdf

    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), text)
    data = doc.tobytes()
    doc.close()
    return data


class TestPrivateDocumentAccess:
    def test_direct_uploads_static_mount_returns_404(self, app_context):
        client = app_context["client"]
        upload_dir: Path = app_context["upload_dir"]
        secret_file = upload_dir / "confidential_invoice.pdf"
        secret_file.write_bytes(b"%PDF-1.4 secret-tenant-data")

        resp = client.get("/uploads/confidential_invoice.pdf")
        assert resp.status_code == 404

    def test_storage_rejects_path_traversal_attempts(self, app_context):
        from app.services.storage import DocumentStorage, PathTraversalError

        storage = DocumentStorage(app_context["upload_dir"])
        for bad_key in (
            "../../etc/passwd",
            "..\\app\\main.py",
            "/etc/passwd",
            "C:\\Windows\\win.ini",
            "tenant_1/../../escape.pdf",
            "tenant_1/\x00evil.pdf",
        ):
            with pytest.raises((PathTraversalError, ValueError)):
                storage.resolve_path(bad_key)

    def test_anonymous_and_cross_tenant_denied_and_owner_authorized_for_all_artifacts(self, app_context):
        from app.models.contract import Contract
        from app.models.invoice import Invoice
        from app.models.report import Report
        from app.models.service_order import ServiceOrder
        from app.services.storage import DocumentStorage

        client = app_context["client"]
        t1_id, _ = create_user_and_tenant(
            app_context["SessionAuth"],
            email="owner@tenant1.com",
            tenant_name="Tenant Um",
            tenant_cnpj="11222333000181",
        )
        create_user_and_tenant(
            app_context["SessionAuth"],
            email="other@tenant2.com",
            tenant_name="Tenant Dois",
            tenant_cnpj="11444777000161",
        )

        storage = DocumentStorage(app_context["upload_dir"])
        inv_pdf_bytes = _make_pdf_bytes("Tenant 1 Invoice PDF")
        inv_xml_bytes = b"<Rps><Numero>1</Numero></Rps>"
        rep_pdf_bytes = _make_pdf_bytes("Tenant 1 Monthly Report PDF")
        os_pdf_bytes = _make_pdf_bytes("Tenant 1 Service Order Attachment")

        inv_pdf_key = storage.save_bytes(t1_id, "invoices", ".pdf", inv_pdf_bytes)
        inv_xml_key = storage.save_bytes(t1_id, "invoices", ".xml", inv_xml_bytes)
        rep_pdf_key = storage.save_bytes(t1_id, "reports", ".pdf", rep_pdf_bytes)
        os_pdf_key = storage.save_bytes(t1_id, "service_orders", ".pdf", os_pdf_bytes)

        with app_context["SessionApp"]() as db:
            contract = Contract(tenant_id=t1_id, client_name="Cliente A", client_cnpj="11444777000161")
            db.add(contract)
            db.flush()

            so = ServiceOrder(
                tenant_id=t1_id,
                contract_id=contract.id,
                description="OS com anexo",
                value=250.0,
                status="PENDING",
                file_path=os_pdf_key,
            )
            db.add(so)
            db.flush()

            inv = Invoice(
                tenant_id=t1_id,
                invoice_number="NF-10",
                total_value=250.0,
                status="PROCESSADO",
                file_path=inv_pdf_key,
                xml_file_path=inv_xml_key,
                service_order_id=so.id,
            )
            db.add(inv)

            rep = Report(
                tenant_id=t1_id,
                reference_month="2026-09",
                status="COMPLETED",
                file_path=rep_pdf_key,
            )
            db.add(rep)
            db.commit()
            inv_id, rep_id, so_id = inv.id, rep.id, so.id

        endpoints = [
            (f"/api/v1/invoices/{inv_id}/file", "application/pdf", inv_pdf_bytes),
            (f"/api/v1/invoices/{inv_id}/xml", "application/xml", inv_xml_bytes),
            (f"/api/v1/reports/{rep_id}/download", "application/pdf", rep_pdf_bytes),
            (f"/api/v1/service-orders/{so_id}/file", "application/pdf", os_pdf_bytes),
        ]

        # 1. Anonymous requests -> 401
        for url, _, _ in endpoints:
            resp = client.get(url)
            assert resp.status_code == 401, f"Expected 401 anonymous for {url}, got {resp.status_code}"

        # 2. Cross-tenant (Tenant B) -> 404/403
        login_client(client, "other@tenant2.com")
        for url, _, _ in endpoints:
            resp = client.get(url)
            assert resp.status_code in (403, 404), f"Expected 403/404 cross-tenant for {url}, got {resp.status_code}"

        # 3. Owner (Tenant A) -> 200 + matching bytes + safe headers
        login_client(client, "owner@tenant1.com")
        for url, expected_ctype, expected_bytes in endpoints:
            resp = client.get(url)
            assert resp.status_code == 200, f"Expected 200 owner for {url}, got {resp.status_code}: {resp.text}"
            assert resp.content == expected_bytes
            assert resp.headers["content-type"].startswith(expected_ctype)
            assert "content-disposition" in resp.headers
            assert resp.headers.get("x-content-type-options") == "nosniff"
