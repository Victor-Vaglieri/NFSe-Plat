from pathlib import Path

import pymupdf
import pytest

from tests.conftest import create_user_and_tenant, login_client


def _create_pdf_bytes(num_pages: int = 1, text: str = "") -> bytes:
    doc = pymupdf.open()
    sample = text or (
        "PREFEITURA MUNICIPAL\n"
        "Numero da Nota: 2026001\n"
        "CNPJ Prestador: 11.222.333/0001-81\n"
        "Data de Emissao: 15/09/2026\n"
        "Valor Total: R$ 1.250,50\n"
        "DESCRICAO DO SERVICO\n"
        "Consultoria em Engenharia de Software\n"
    )
    for i in range(num_pages):
        page = doc.new_page()
        page.insert_text((72, 72), sample if i == 0 else f"Page {i + 1} - detail text padding " * 3)
    data = doc.tobytes()
    doc.close()
    return data


def _list_all_files(root: Path) -> list[Path]:
    return [p for p in root.rglob("*") if p.is_file()]


class TestSafeInvoiceUploadsAndContract:
    def test_valid_pdf_and_uppercase_pdf_succeed_with_uuid_storage_key(self, app_context):
        client = app_context["client"]
        create_user_and_tenant(
            app_context["SessionAuth"],
            email="upload@empresa.com",
            tenant_cnpj="11222333000181",
        )
        _, csrf = login_client(client, "upload@empresa.com")
        pdf_bytes = _create_pdf_bytes()

        for filename in ("nota_fiscal.pdf", "NOTA_UPPER.PDF"):
            resp = client.post(
                "/api/v1/invoices/upload",
                files={"file": (filename, pdf_bytes, "application/pdf")},
                headers={"X-CSRF-Token": csrf},
            )
            assert resp.status_code == 200, f"Upload failed for {filename}: {resp.status_code} {resp.text}"
            body = resp.json()
            assert body["invoice_id"] > 0
            assert body["extracted_data"]["invoice_number"] == "2026001"
            assert body["extracted_data"]["total_value"] == 1250.5
            assert body["extracted_data"]["status"] == "PROCESSADO"
            assert body["download_url"] == f"/api/v1/invoices/{body['invoice_id']}/file"

        stored_files = _list_all_files(app_context["upload_dir"])
        assert len(stored_files) == 2
        for f in stored_files:
            assert "nota_fiscal" not in f.name.lower()
            assert "nota_upper" not in f.name.lower()

    def test_oversize_upload_returns_413_and_leaves_zero_files(self, app_context, monkeypatch: pytest.MonkeyPatch):
        from app.core.config import settings

        monkeypatch.setattr(settings, "MAX_UPLOAD_BYTES", 1024)
        client = app_context["client"]
        create_user_and_tenant(
            app_context["SessionAuth"],
            email="oversize@empresa.com",
            tenant_cnpj="11222333000181",
        )
        _, csrf = login_client(client, "oversize@empresa.com")

        big_payload = b"%PDF-1.7\n" + (b"A" * 2048)
        resp = client.post(
            "/api/v1/invoices/upload",
            files={"file": ("big.pdf", big_payload, "application/pdf")},
            headers={"X-CSRF-Token": csrf},
        )
        assert resp.status_code == 413
        assert _list_all_files(app_context["upload_dir"]) == []

    @pytest.mark.parametrize(
        "filename,payload,ctype",
        [
            ("invoice.xml", b"<NFe><infNFe/></NFe>", "application/xml"),
            ("spoofed.pdf", b"<html lang='en'><script>alert(1)</script></html>", "application/pdf"),
            ("png_as_pdf.pdf", b"\x89PNG\r\n\x1a\nfakeimagebytes", "application/pdf"),
        ],
    )
    def test_spoofed_or_non_pdf_rejected_and_leaves_zero_files(
        self, app_context, filename: str, payload: bytes, ctype: str
    ):
        client = app_context["client"]
        create_user_and_tenant(
            app_context["SessionAuth"],
            email="spoof@empresa.com",
            tenant_cnpj="11222333000181",
        )
        _, csrf = login_client(client, "spoof@empresa.com")

        resp = client.post(
            "/api/v1/invoices/upload",
            files={"file": (filename, payload, ctype)},
            headers={"X-CSRF-Token": csrf},
        )
        assert resp.status_code in (400, 415)
        assert _list_all_files(app_context["upload_dir"]) == []

    def test_corrupt_pdf_rejected_with_cleanup_and_no_orphan_row(self, app_context):
        from app.models.invoice import Invoice

        client = app_context["client"]
        create_user_and_tenant(
            app_context["SessionAuth"],
            email="corrupt@empresa.com",
            tenant_cnpj="11222333000181",
        )
        _, csrf = login_client(client, "corrupt@empresa.com")

        resp = client.post(
            "/api/v1/invoices/upload",
            files={"file": ("corrupt.pdf", b"%PDF-1.7\nnot-valid-pdf-structure-%%%EOF", "application/pdf")},
            headers={"X-CSRF-Token": csrf},
        )
        assert resp.status_code in (400, 422)
        assert _list_all_files(app_context["upload_dir"]) == []
        with app_context["SessionApp"]() as db:
            assert db.query(Invoice).count() == 0

    def test_excessive_page_pdf_rejected_before_ocr_with_cleanup(self, app_context, monkeypatch: pytest.MonkeyPatch):
        from app.core.config import settings
        from app.models.invoice import Invoice

        monkeypatch.setattr(settings, "MAX_PDF_PAGES", 3)
        client = app_context["client"]
        create_user_and_tenant(
            app_context["SessionAuth"],
            email="pages@empresa.com",
            tenant_cnpj="11222333000181",
        )
        _, csrf = login_client(client, "pages@empresa.com")

        too_many_pages = _create_pdf_bytes(num_pages=4)
        resp = client.post(
            "/api/v1/invoices/upload",
            files={"file": ("many.pdf", too_many_pages, "application/pdf")},
            headers={"X-CSRF-Token": csrf},
        )
        assert resp.status_code in (400, 422)
        assert _list_all_files(app_context["upload_dir"]) == []
        with app_context["SessionApp"]() as db:
            assert db.query(Invoice).count() == 0

    def test_path_traversal_filename_stored_safely_inside_tenant_dir(self, app_context):
        client = app_context["client"]
        t_id, _ = create_user_and_tenant(
            app_context["SessionAuth"],
            email="traversal@empresa.com",
            tenant_cnpj="11222333000181",
        )
        _, csrf = login_client(client, "traversal@empresa.com")

        pdf_bytes = _create_pdf_bytes()
        resp = client.post(
            "/api/v1/invoices/upload",
            files={"file": ("../../outside_evil.pdf", pdf_bytes, "application/pdf")},
            headers={"X-CSRF-Token": csrf},
        )
        assert resp.status_code == 200, resp.text
        stored_files = _list_all_files(app_context["upload_dir"])
        assert len(stored_files) == 1
        assert stored_files[0].resolve().is_relative_to(app_context["upload_dir"].resolve())
        assert f"tenant_{t_id}" in str(stored_files[0])
        assert "outside_evil" not in stored_files[0].name

    def test_ocr_timeout_returns_504_and_cleans_up(self, app_context, monkeypatch: pytest.MonkeyPatch):
        from app.models.invoice import Invoice
        from app.services import ocr

        async def simulated_timeout(*_args, **_kwargs):
            raise ocr.OCRTimeoutError("OCR timed out")

        monkeypatch.setattr(ocr, "extract_text_from_pdf_bounded", simulated_timeout)

        client = app_context["client"]
        create_user_and_tenant(
            app_context["SessionAuth"],
            email="timeout@empresa.com",
            tenant_cnpj="11222333000181",
        )
        _, csrf = login_client(client, "timeout@empresa.com")

        resp = client.post(
            "/api/v1/invoices/upload",
            files={"file": ("slow.pdf", _create_pdf_bytes(), "application/pdf")},
            headers={"X-CSRF-Token": csrf},
        )
        assert resp.status_code in (422, 504)
        assert _list_all_files(app_context["upload_dir"]) == []
        with app_context["SessionApp"]() as db:
            assert db.query(Invoice).count() == 0

    def test_service_order_attachment_rejects_oversize_and_invalid_type(
        self, app_context, monkeypatch: pytest.MonkeyPatch
    ):
        from app.core.config import settings
        from app.models.contract import Contract

        monkeypatch.setattr(settings, "MAX_UPLOAD_BYTES", 1024)
        client = app_context["client"]
        t_id, _ = create_user_and_tenant(
            app_context["SessionAuth"],
            email="so@empresa.com",
            tenant_cnpj="11222333000181",
        )
        with app_context["SessionApp"]() as db:
            contract = Contract(tenant_id=t_id, client_name="Cliente OS", client_cnpj="11444777000161")
            db.add(contract)
            db.commit()
            cid = contract.id

        _, csrf = login_client(client, "so@empresa.com")

        r_big = client.post(
            "/api/v1/service-orders/",
            data={"contract_id": str(cid), "description": "Big OS", "value": "100.0"},
            files={"file": ("big.pdf", b"%PDF-1.7\n" + b"X" * 2048, "application/pdf")},
            headers={"X-CSRF-Token": csrf},
        )
        assert r_big.status_code == 413

        r_bad = client.post(
            "/api/v1/service-orders/",
            data={"contract_id": str(cid), "description": "Bad OS", "value": "100.0"},
            files={"file": ("evil.html", b"<script>alert(1)</script>", "text/html")},
            headers={"X-CSRF-Token": csrf},
        )
        assert r_bad.status_code in (400, 415)
        assert _list_all_files(app_context["upload_dir"]) == []

    def test_service_order_valid_pdf_attachment_succeeds_and_downloads(self, app_context):
        from app.models.contract import Contract

        client = app_context["client"]
        t_id, _ = create_user_and_tenant(
            app_context["SessionAuth"],
            email="so_ok@empresa.com",
            tenant_cnpj="11222333000181",
        )
        with app_context["SessionApp"]() as db:
            contract = Contract(tenant_id=t_id, client_name="Cliente OS OK", client_cnpj="11444777000161")
            db.add(contract)
            db.commit()
            cid = contract.id

        _, csrf = login_client(client, "so_ok@empresa.com")
        pdf_bytes = _create_pdf_bytes(text="Ordem de servico assinada pelo cliente - ok")
        r_ok = client.post(
            "/api/v1/service-orders/",
            data={"contract_id": str(cid), "description": "OS Valida", "value": "350.0"},
            files={"file": ("os_original.pdf", pdf_bytes, "application/pdf")},
            headers={"X-CSRF-Token": csrf},
        )
        assert r_ok.status_code == 200, r_ok.text
        so_data = r_ok.json()
        assert so_data["file_path"] is not None
        assert "os_original" not in so_data["file_path"]

        dl = client.get(f"/api/v1/service-orders/{so_data['id']}/file")
        assert dl.status_code == 200
        assert dl.content == pdf_bytes
        assert dl.headers.get("x-content-type-options") == "nosniff"

    def test_oversized_mediabox_scanned_pdf_rejected_before_rasterization(
        self, app_context, monkeypatch: pytest.MonkeyPatch
    ):
        from app.models.invoice import Invoice

        # Create a tiny valid PDF with a giant 200in x 200in MediaBox and no text (< 50 chars)
        doc = pymupdf.open()
        doc.new_page(width=14400, height=14400)
        giant_pdf = doc.tobytes()
        doc.close()

        # Guard: get_pixmap MUST NOT be called when projected pixels exceed MAX_PDF_IMAGE_PIXELS
        rasterized = {"called": False}

        def fail_if_rasterized(*_args, **_kwargs):
            rasterized["called"] = True
            raise RuntimeError("Should never have called get_pixmap")

        monkeypatch.setattr(pymupdf.Page, "get_pixmap", fail_if_rasterized)

        client = app_context["client"]
        create_user_and_tenant(
            app_context["SessionAuth"],
            email="giantbox@empresa.com",
            tenant_cnpj="11222333000181",
        )
        _, csrf = login_client(client, "giantbox@empresa.com")

        resp = client.post(
            "/api/v1/invoices/upload",
            files={"file": ("giant.pdf", giant_pdf, "application/pdf")},
            headers={"X-CSRF-Token": csrf},
        )
        assert rasterized["called"] is False, "get_pixmap was called before enforcing pixel ceiling!"
        assert resp.status_code == 422, f"Expected 422, got {resp.status_code}: {resp.text}"
        assert _list_all_files(app_context["upload_dir"]) == []
        with app_context["SessionApp"]() as db:
            assert db.query(Invoice).count() == 0

    def test_scanned_pdf_ocr_passes_timeout_to_pytesseract_and_maps_timeout_to_504(
        self, app_context, monkeypatch: pytest.MonkeyPatch
    ):
        from app.core.config import settings
        from app.models.invoice import Invoice
        from app.services import ocr

        # Build scanned-like PDF (no embedded text)
        doc = pymupdf.open()
        doc.new_page(width=595, height=842)
        scanned_pdf = doc.tobytes()
        doc.close()

        captured_timeouts: list[float] = []

        def fake_ocr_ok(_img, lang="por", **kwargs):
            assert "timeout" in kwargs and kwargs["timeout"] > 0
            captured_timeouts.append(kwargs["timeout"])
            return "Numero da Nota: 888777\nCNPJ: 11.222.333/0001-81\nValor: 500,00\nData: 10/10/2026"

        monkeypatch.setattr(settings, "OCR_TIMEOUT_SECONDS", 5.0)
        monkeypatch.setattr(ocr.pytesseract, "image_to_string", fake_ocr_ok)

        client = app_context["client"]
        create_user_and_tenant(
            app_context["SessionAuth"],
            email="ocrpath@empresa.com",
            tenant_cnpj="11222333000181",
        )
        _, csrf = login_client(client, "ocrpath@empresa.com")

        r_ok = client.post(
            "/api/v1/invoices/upload",
            files={"file": ("scanned.pdf", scanned_pdf, "application/pdf")},
            headers={"X-CSRF-Token": csrf},
        )
        assert r_ok.status_code == 200, r_ok.text
        assert len(captured_timeouts) == 1
        assert 0 < captured_timeouts[0] <= 5.0
        assert r_ok.json()["extracted_data"]["invoice_number"] == "888777"

        # Now simulate pytesseract subprocess timeout (RuntimeError) -> must map to 504 + cleanup
        def fake_ocr_timeout(_img, lang="por", **kwargs):
            assert "timeout" in kwargs and kwargs["timeout"] > 0
            raise RuntimeError("Tesseract process timeout")

        monkeypatch.setattr(ocr.pytesseract, "image_to_string", fake_ocr_timeout)
        before_files = set(_list_all_files(app_context["upload_dir"]))
        r_timeout = client.post(
            "/api/v1/invoices/upload",
            files={"file": ("slow_scan.pdf", scanned_pdf, "application/pdf")},
            headers={"X-CSRF-Token": csrf},
        )
        assert r_timeout.status_code == 504, f"Expected 504, got {r_timeout.status_code}: {r_timeout.text}"
        assert set(_list_all_files(app_context["upload_dir"])) == before_files
        with app_context["SessionApp"]() as db:
            assert db.query(Invoice).count() == 1
