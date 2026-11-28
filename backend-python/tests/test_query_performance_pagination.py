from datetime import datetime, timezone

from sqlalchemy import event

from tests.conftest import configure_tenant_fiscal_settings, create_user_and_tenant, login_client


class TestSqlDateRangeAndPagination:
    def test_month_boundaries_leap_year_coalesce_and_tenant_isolation(self, app_context):
        from app.models.invoice import Invoice
        from app.services.invoice_queries import query_tenant_invoices_for_month

        t1, _ = create_user_and_tenant(
            app_context["SessionAuth"],
            email="q1@empresa.com",
            tenant_cnpj="11222333000181",
        )
        t2, _ = create_user_and_tenant(
            app_context["SessionAuth"],
            email="q2@empresa.com",
            tenant_cnpj="11444777000161",
        )

        with app_context["SessionApp"]() as db:
            rows = [
                # In Feb 2024 (leap day last second)
                Invoice(
                    tenant_id=t1,
                    invoice_number="FEB-LEAP",
                    total_value=100.0,
                    issue_date=datetime(2024, 2, 29, 23, 59, 59),
                    status="PROCESSADO",
                ),
                # In Feb 2024 via COALESCE(issue_date, created_at) fallback (UTC-aware)
                Invoice(
                    tenant_id=t1,
                    invoice_number="FEB-NULL-ISSUE",
                    total_value=200.0,
                    issue_date=None,
                    created_at=datetime(2024, 2, 29, 23, 59, 59, tzinfo=timezone.utc),
                    status="PROCESSADO",
                ),
                # Excluded: March 1 00:00:00 UTC via created_at fallback (half-open upper bound)
                Invoice(
                    tenant_id=t1,
                    invoice_number="MAR-NULL-ISSUE-UTC",
                    total_value=250.0,
                    issue_date=None,
                    created_at=datetime(2024, 3, 1, 0, 0, 0, tzinfo=timezone.utc),
                    status="PROCESSADO",
                ),
                # Excluded: March 1 00:00:00 (half-open upper bound)
                Invoice(
                    tenant_id=t1,
                    invoice_number="MAR-START",
                    total_value=300.0,
                    issue_date=datetime(2024, 3, 1, 0, 0, 0),
                    status="PROCESSADO",
                ),
                # Dec 31 23:59:59 vs Jan 1 00:00:00 year rollover
                Invoice(
                    tenant_id=t1,
                    invoice_number="DEC-END",
                    total_value=400.0,
                    issue_date=datetime(2025, 12, 31, 23, 59, 59),
                    status="PROCESSADO",
                ),
                Invoice(
                    tenant_id=t1,
                    invoice_number="JAN-START",
                    total_value=500.0,
                    issue_date=datetime(2026, 1, 1, 0, 0, 0),
                    status="PROCESSADO",
                ),
                # Other tenant in Feb 2024 (must be isolated)
                Invoice(
                    tenant_id=t2,
                    invoice_number="OTHER-TENANT-FEB",
                    total_value=999.0,
                    issue_date=datetime(2024, 2, 10, 12, 0, 0),
                    status="PROCESSADO",
                ),
            ]
            db.add_all(rows)
            db.commit()

            feb_t1 = query_tenant_invoices_for_month(db, t1, 2024, 2)
            assert {i.invoice_number for i in feb_t1} == {"FEB-LEAP", "FEB-NULL-ISSUE"}

            dec_t1 = query_tenant_invoices_for_month(db, t1, 2025, 12)
            assert {i.invoice_number for i in dec_t1} == {"DEC-END"}

            jan_t1 = query_tenant_invoices_for_month(db, t1, 2026, 1)
            assert {i.invoice_number for i in jan_t1} == {"JAN-START"}

    def test_sql_listener_confirms_date_filter_is_pushed_to_sql(self, app_context):
        from app.models.invoice import Invoice

        client = app_context["client"]
        t1, _ = create_user_and_tenant(
            app_context["SessionAuth"],
            email="sqlpush@empresa.com",
            tenant_cnpj="11222333000181",
        )
        configure_tenant_fiscal_settings(app_context["SessionAuth"], t1)
        with app_context["SessionApp"]() as db:
            db.add(
                Invoice(
                    tenant_id=t1,
                    invoice_number="FEB-1",
                    total_value=100.0,
                    issue_date=datetime(2024, 2, 10, 9, 0, 0),
                    status="PROCESSADO",
                    cst_pis="01",
                    cst_cofins="01",
                    aliq_pis=0.65,
                    aliq_cofins=3.0,
                    cod_item="SRV001",
                )
            )
            db.commit()

        login_client(client, "sqlpush@empresa.com")

        executed_sql: list[str] = []

        def capture_sql(conn, cursor, statement, parameters, context, executemany):
            executed_sql.append(statement)

        event.listen(app_context["engine_app"], "before_cursor_execute", capture_sql)
        try:
            resp = client.get("/api/v1/reports/sped/2024-02")
            assert resp.status_code == 200
        finally:
            event.remove(app_context["engine_app"], "before_cursor_execute", capture_sql)

        invoice_queries = [s for s in executed_sql if "FROM invoices" in s]
        assert invoice_queries, f"No invoices query captured: {executed_sql}"
        assert any(
            ("issue_date" in q.lower() and "created_at" in q.lower() and ">=" in q and "<" in q)
            for q in invoice_queries
        ), f"Expected SQL half-open date filter on issue_date/created_at, got: {invoice_queries}"

    def test_report_generator_rolls_back_before_marking_error(self, app_context, monkeypatch):
        from app.models.report import Report
        from app.services import report_generator as rg

        t1, _ = create_user_and_tenant(
            app_context["SessionAuth"],
            email="reperr@empresa.com",
            tenant_cnpj="11222333000181",
        )
        with app_context["SessionApp"]() as db:
            rep = Report(tenant_id=t1, reference_month="2026-09", status="PENDING")
            db.add(rep)
            db.commit()
            rep_id = rep.id

        rollback_called = {"flag": False}
        orig_session_cls = rg.SessionLocalApp

        class TrackingSession:
            def __init__(self):
                self._inner = orig_session_cls()

            def rollback(self):
                rollback_called["flag"] = True
                return self._inner.rollback()

            def __getattr__(self, item):
                return getattr(self._inner, item)

        def fail_queries(*_args, **_kwargs):
            raise RuntimeError("Simulated DB error mid-transaction")

        monkeypatch.setattr(rg, "SessionLocalApp", TrackingSession)
        monkeypatch.setattr(rg, "query_tenant_invoices_for_month", fail_queries)

        rg.generate_monthly_report_task(report_id=rep_id, tenant_id=t1, reference_month="2026-09")
        assert rollback_called["flag"] is True
        with app_context["SessionApp"]() as db:
            rep_after = db.query(Report).filter(Report.id == rep_id).first()
            assert rep_after.status == "ERROR"

    def test_report_generator_error_requery_preserves_tenant_isolation(self, app_context, monkeypatch):
        from app.models.report import Report
        from app.services import report_generator as rg

        t1, _ = create_user_and_tenant(
            app_context["SessionAuth"],
            email="rep_iso_1@empresa.com",
            tenant_cnpj="11222333000181",
        )
        t2, _ = create_user_and_tenant(
            app_context["SessionAuth"],
            email="rep_iso_2@empresa.com",
            tenant_cnpj="11444777000161",
        )
        with app_context["SessionApp"]() as db:
            other_rep = Report(tenant_id=t2, reference_month="2026-09", status="COMPLETED")
            db.add(other_rep)
            db.commit()
            other_rep_id = other_rep.id

        orig_session_cls = rg.SessionLocalApp
        query_calls = {"count": 0}

        class FailFirstQuerySession:
            def __init__(self):
                self._inner = orig_session_cls()

            def query(self, *args, **kwargs):
                query_calls["count"] += 1
                if query_calls["count"] == 1:
                    raise RuntimeError("Transient DB error before tenant check")
                return self._inner.query(*args, **kwargs)

            def __getattr__(self, item):
                return getattr(self._inner, item)

        executed_sql: list[str] = []

        def capture_sql(conn, cursor, statement, parameters, context, executemany):
            executed_sql.append(statement)

        monkeypatch.setattr(rg, "SessionLocalApp", FailFirstQuerySession)
        event.listen(app_context["engine_app"], "before_cursor_execute", capture_sql)
        try:
            rg.generate_monthly_report_task(report_id=other_rep_id, tenant_id=t1, reference_month="2026-09")
        finally:
            event.remove(app_context["engine_app"], "before_cursor_execute", capture_sql)

        with app_context["SessionApp"]() as db:
            rep_after = db.query(Report).filter(Report.id == other_rep_id).first()
            assert rep_after.status == "COMPLETED", "Cross-tenant report status was mutated during error handling!"

        report_selects = [s for s in executed_sql if "FROM reports" in s]
        assert report_selects, f"Expected error re-query on reports table, got: {executed_sql}"
        assert all("tenant_id" in q.lower() for q in report_selects), (
            f"Error re-query on reports table must filter by tenant_id: {report_selects}"
        )

    def test_simulated_invoices_excluded_from_sped_and_confirmed_revenue(self, app_context):
        from app.models.invoice import Invoice
        from app.services.invoice_queries import query_tenant_invoices_for_month

        client = app_context["client"]
        t1, _ = create_user_and_tenant(
            app_context["SessionAuth"],
            email="simexcl@empresa.com",
            tenant_cnpj="11222333000181",
        )
        configure_tenant_fiscal_settings(app_context["SessionAuth"], t1)
        with app_context["SessionApp"]() as db:
            db.add_all(
                [
                    Invoice(
                        tenant_id=t1,
                        invoice_number="REAL-1",
                        total_value=1000.0,
                        issue_date=datetime(2026, 9, 10, 12, 0, 0),
                        status="PROCESSADO",
                        is_simulated=False,
                        environment="UPLOAD",
                        cst_pis="01",
                        cst_cofins="01",
                        aliq_pis=0.65,
                        aliq_cofins=3.0,
                        cod_item="SRV001",
                    ),
                    Invoice(
                        tenant_id=t1,
                        invoice_number="SIM-1",
                        total_value=9999.0,
                        issue_date=datetime(2026, 9, 12, 12, 0, 0),
                        status="SIMULADA",
                        is_simulated=True,
                        environment="SIMULATION",
                    ),
                ]
            )
            db.commit()

            non_sim = query_tenant_invoices_for_month(db, t1, 2026, 9, exclude_simulated=True)
            assert [i.invoice_number for i in non_sim] == ["REAL-1"]

        login_client(client, "simexcl@empresa.com")
        sped_resp = client.get("/api/v1/reports/sped/2026-09")
        assert sped_resp.status_code == 200
        assert "1000,00" in sped_resp.text
        assert "9999,00" not in sped_resp.text

    def test_monthly_report_task_uses_sql_storage_and_excludes_simulated_from_confirmed_revenue(self, app_context):
        import pymupdf

        from app.models.contract import Contract
        from app.models.invoice import Invoice
        from app.models.report import Report
        from app.models.service_order import ServiceOrder
        from app.services.report_generator import generate_monthly_report_task
        from app.services.storage import DocumentStorage

        t1, _ = create_user_and_tenant(
            app_context["SessionAuth"],
            email="repgen@empresa.com",
            tenant_cnpj="11222333000181",
        )
        storage = DocumentStorage(app_context["upload_dir"])
        inv_doc = pymupdf.open()
        inv_doc.new_page().insert_text((72, 72), "Attached invoice page")
        inv_pdf_key = storage.save_bytes(t1, "invoices", ".pdf", inv_doc.tobytes())
        inv_doc.close()

        with app_context["SessionApp"]() as db:
            contract = Contract(tenant_id=t1, client_name="Cliente Rep", client_cnpj="11444777000161")
            db.add(contract)
            db.flush()
            db.add(
                ServiceOrder(
                    tenant_id=t1,
                    contract_id=contract.id,
                    description="OS Pendente",
                    execution_date=datetime(2026, 9, 5, 10, 0, 0),
                    value=300.0,
                    status="PENDING",
                )
            )
            db.add_all(
                [
                    Invoice(
                        tenant_id=t1,
                        invoice_number="CONF-1",
                        issuer_name="Empresa Real",
                        total_value=1200.0,
                        issue_date=datetime(2026, 9, 10, 12, 0, 0),
                        status="PROCESSADO",
                        is_simulated=False,
                        file_path=inv_pdf_key,
                    ),
                    Invoice(
                        tenant_id=t1,
                        invoice_number="SIM-2",
                        issuer_name="Empresa Real",
                        total_value=5000.0,
                        issue_date=datetime(2026, 9, 11, 12, 0, 0),
                        status="SIMULADA",
                        is_simulated=True,
                    ),
                ]
            )
            rep = Report(tenant_id=t1, reference_month="2026-09", status="PENDING")
            db.add(rep)
            db.commit()
            rep_id = rep.id

        generate_monthly_report_task(report_id=rep_id, tenant_id=t1, reference_month="2026-09")

        with app_context["SessionApp"]() as db:
            rep_after = db.query(Report).filter(Report.id == rep_id).first()
            assert rep_after.status == "COMPLETED"
            assert rep_after.file_path is not None
            assert rep_after.file_path.startswith(f"tenant_{t1}/reports/")
            assert rep_after.file_path.endswith(".pdf")

            pdf_path = storage.get_existing_path(rep_after.file_path)
            with pymupdf.open(str(pdf_path)) as merged:
                assert merged.page_count >= 2
                first_page_text = merged[0].get_text()
                # Confirmed fiscal revenue must be R$ 1,200.00 (excluding R$ 5,000.00 SIMULADA)
                assert "1,200.00" in first_page_text
                assert "6,200.00" in first_page_text  # Gross volume includes both, confirmed excludes simulated

    def test_invoices_list_bounded_pagination_array_and_x_total_count(self, app_context):
        from app.models.invoice import Invoice

        client = app_context["client"]
        t1, _ = create_user_and_tenant(
            app_context["SessionAuth"],
            email="page1@empresa.com",
            tenant_cnpj="11222333000181",
        )
        t2, _ = create_user_and_tenant(
            app_context["SessionAuth"],
            email="page2@empresa.com",
            tenant_cnpj="11444777000161",
        )

        with app_context["SessionApp"]() as db:
            for idx in range(65):
                db.add(
                    Invoice(
                        tenant_id=t1,
                        invoice_number=f"T1-{idx}",
                        total_value=float(idx + 1),
                        status="PROCESSADO",
                    )
                )
            for idx in range(10):
                db.add(
                    Invoice(
                        tenant_id=t2,
                        invoice_number=f"T2-{idx}",
                        total_value=float(idx + 1),
                        status="PROCESSADO",
                    )
                )
            db.commit()

        login_client(client, "page1@empresa.com")

        # Default limit=50, response stays JSON array + X-Total-Count
        r_default = client.get("/api/v1/invoices/")
        assert r_default.status_code == 200
        assert isinstance(r_default.json(), list)
        assert len(r_default.json()) == 50
        assert r_default.headers.get("x-total-count") == "65"

        # Custom limit/offset
        r_page2 = client.get("/api/v1/invoices/?limit=20&offset=50")
        assert r_page2.status_code == 200
        assert len(r_page2.json()) == 15
        assert r_page2.headers.get("x-total-count") == "65"

        # Invalid bounds rejected with 422
        assert client.get("/api/v1/invoices/?limit=201").status_code == 422
        assert client.get("/api/v1/invoices/?limit=0").status_code == 422
        assert client.get("/api/v1/invoices/?offset=-1").status_code == 422

        # Tenant isolation
        login_client(client, "page2@empresa.com")
        r_t2 = client.get("/api/v1/invoices/")
        assert r_t2.status_code == 200
        assert len(r_t2.json()) == 10
        assert r_t2.headers.get("x-total-count") == "10"
