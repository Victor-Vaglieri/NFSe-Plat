import pytest

from tests.conftest import configure_tenant_fiscal_settings, create_user_and_tenant, login_client


class TestReferenceMonthValidation:
    @pytest.mark.parametrize("valid_month", ["2000-01", "2024-02", "2026-12", "2100-12"])
    def test_valid_months_pass_on_reports_and_sped_respects_2026_12_cutoff(self, app_context, valid_month: str):
        client = app_context["client"]
        t_id, _ = create_user_and_tenant(
            app_context["SessionAuth"],
            email=f"valid_{valid_month}@empresa.com",
            tenant_cnpj="11222333000181",
        )
        configure_tenant_fiscal_settings(app_context["SessionAuth"], t_id)
        _, csrf = login_client(client, f"valid_{valid_month}@empresa.com")

        r_rep = client.post(
            "/api/v1/reports/",
            json={"reference_month": valid_month},
            headers={"X-CSRF-Token": csrf},
        )
        assert r_rep.status_code == 200, r_rep.text

        r_sped = client.get(f"/api/v1/reports/sped/{valid_month}")
        if int(valid_month.split("-")[0]) <= 2026:
            assert r_sped.status_code == 200, r_sped.text
        else:
            assert r_sped.status_code == 422, r_sped.text

    @pytest.mark.parametrize(
        "invalid_month",
        [
            "2026-9",
            "09-2026",
            "2026",
            "invalid",
            "2026-00",
            "2026-13",
            "1999-12",
            "2101-01",
            "",
        ],
    )
    def test_invalid_months_return_422_and_create_zero_report_rows(self, app_context, invalid_month: str):
        from app.models.report import Report

        client = app_context["client"]
        create_user_and_tenant(
            app_context["SessionAuth"],
            email="invalid_month@empresa.com",
            tenant_cnpj="11222333000181",
        )
        _, csrf = login_client(client, "invalid_month@empresa.com")

        r_rep = client.post(
            "/api/v1/reports/",
            json={"reference_month": invalid_month},
            headers={"X-CSRF-Token": csrf},
        )
        assert r_rep.status_code == 422, f"Expected 422 for {invalid_month!r}, got {r_rep.status_code}"

        if invalid_month:
            r_sped = client.get(f"/api/v1/reports/sped/{invalid_month}")
            assert r_sped.status_code == 422, f"Expected 422 on SPED for {invalid_month!r}, got {r_sped.status_code}"
            detail = r_sped.json()["detail"]
            assert isinstance(detail, dict) and "errors" in detail, (
                f"Expected structured 422 detail dict on SPED for {invalid_month!r}, got: {detail!r}"
            )
            assert any(e["field"] == "reference_month" for e in detail["errors"])

        with app_context["SessionApp"]() as db:
            assert db.query(Report).count() == 0
