from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from tests.conftest import create_user_and_tenant, login_client

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"

EXPECTED_FIELD_COUNTS = {
    "0000": 14,
    "0001": 2,
    "0100": 14,
    "0110": 5,
    "0140": 9,
    "0150": 13,
    "0200": 12,
    "0990": 2,
    "A001": 2,
    "A010": 2,
    "A100": 21,
    "A170": 18,
    "A990": 2,
    "C001": 2,
    "C990": 2,
    "D001": 2,
    "D990": 2,
    "F001": 2,
    "F990": 2,
    "M001": 2,
    "M200": 13,
    "M205": 4,
    "M210": 16,
    "M400": 5,
    "M410": 5,
    "M600": 13,
    "M605": 4,
    "M610": 16,
    "M800": 5,
    "M810": 5,
    "M990": 2,
    "1001": 2,
    "1990": 2,
    "9001": 2,
    "9900": 3,
    "9990": 2,
    "9999": 2,
}


def _valid_tenant(**overrides):
    data = {
        "id": 1,
        "name": "EMPRESA EXEMPLO SERVICOS LTDA",
        "cnpj": "11222333000181",
        "uf": "SP",
        "cod_mun": "3550308",
        "inscricao_estadual": "123456789012",
        "inscricao_municipal": "98765432",
        "suframa": None,
        "tax_regime": "LUCRO_PRESUMIDO",
        "accountant_name": "MARIA CONTADORA",
        "accountant_cpf": "52998224725",
        "accountant_crc": "1SP123456/O-0",
        "accountant_cnpj": "11444777000161",
        "accountant_phone": "11988887777",
        "accountant_email": "maria@contabilidade.com.br",
        "accountant_cod_mun": "3550308",
        "pis_darf_cod_rec": "810902",
        "cofins_darf_cod_rec": "217201",
    }
    data.update(overrides)
    return SimpleNamespace(**data)


def _valid_invoice(**overrides):
    data = {
        "id": 1,
        "tenant_id": 1,
        "invoice_number": "NF-2024-001",
        "issue_date": datetime(2024, 2, 10, 10, 0, 0),
        "total_value": 1000.0,
        "description": "CONSULTORIA EM ENGENHARIA",
        "status": "PROCESSADO",
        "is_simulated": False,
        "cst_pis": "01",
        "cst_cofins": "01",
        "aliq_pis": 0.65,
        "aliq_cofins": 3.0,
        "vl_bc_pis": 1000.0,
        "vl_bc_cofins": 1000.0,
        "vl_iss": 50.0,
        "cod_item": "SRV001",
        "cod_lst": "01.01",
        "nat_rec": None,
    }
    data.update(overrides)
    return SimpleNamespace(**data)


def _assert_structural_invariants(sped_text: str) -> list[str]:
    assert "\r\n" in sped_text
    lines = sped_text.split("\r\n")
    assert len(lines) >= 10

    counts: dict[str, int] = {}
    declared_9900: dict[str, int] = {}
    block_counts: dict[str, int] = {}

    for line in lines:
        assert line.startswith("|") and line.endswith("|"), f"Malformed pipe framing: {line!r}"
        fields = line[1:-1].split("|")
        reg = fields[0]
        assert reg in EXPECTED_FIELD_COUNTS, f"Unexpected register {reg!r}"
        assert len(fields) == EXPECTED_FIELD_COUNTS[reg], (
            f"Register {reg} expected {EXPECTED_FIELD_COUNTS[reg]} fields, got {len(fields)}: {line!r}"
        )
        counts[reg] = counts.get(reg, 0) + 1
        block = reg[0]
        block_counts[block] = block_counts.get(block, 0) + 1
        if reg == "9900":
            declared_9900[fields[1]] = int(fields[2])

    # Verify every 9900 register total matches actual occurrences (including 9900 itself)
    assert declared_9900 == counts, f"9900 mismatch: declared={declared_9900}, actual={counts}"

    # Verify block closers and 9999 total
    closer_map = {
        "0990": block_counts["0"],
        "A990": block_counts["A"],
        "C990": block_counts["C"],
        "D990": block_counts["D"],
        "F990": block_counts["F"],
        "M990": block_counts["M"],
        "1990": block_counts["1"],
        "9990": block_counts["9"],  # Includes 9999 per Guia Prático EFD-Contribuições v1.35
        "9999": len(lines),
    }
    for line in lines:
        fields = line[1:-1].split("|")
        if fields[0] in closer_map:
            assert int(fields[1]) == closer_map[fields[0]], (
                f"Closer {fields[0]} declared {fields[1]}, expected {closer_map[fields[0]]}"
            )

    # Zero hardcoded legacy mock strings
    for forbidden in ("MOCK NFSE SAAS LTDA", "00000000000191", "CONTADOR TESTE"):
        assert forbidden not in sped_text

    # Blocks I and P omitted when not applicable
    assert not any(ln.startswith(("|I", "|P")) for ln in lines), "Blocks I and P must be omitted when not applicable"

    return lines


class TestSpedEfdContribuicoesGenerator:
    def test_golden_file_exact_match_leap_year_lucro_presumido(self):
        from app.services.sped_generator import SpedGenerator

        tenant = _valid_tenant()
        inv1 = _valid_invoice(
            id=1,
            invoice_number="NF-2024-001",
            issue_date=datetime(2024, 2, 10, 10, 0, 0),
            total_value=1000.0,
            description="CONSULTORIA EM ENGENHARIA",
            recipient_cnpj="11.444.777/0001-61",
            recipient_name="CLIENTE TOMADOR B2B LTDA",
            recipient_cod_pais="01058",
            recipient_cod_mun="3550308",
            recipient_address="AV PAULISTA 1000",
            cst_pis="01",
            cst_cofins="01",
            aliq_pis=0.65,
            aliq_cofins=3.0,
            vl_bc_pis=1000.0,
            vl_bc_cofins=1000.0,
            vl_iss=50.0,
            cod_item="SRV001",
            cod_lst="01.01",
        )
        inv2 = _valid_invoice(
            id=2,
            invoice_number="NF-2024-002",
            issue_date=datetime(2024, 2, 29, 18, 0, 0),
            total_value=500.0,
            description="SERVICO EXPORTADO ALIQUOTA ZERO",
            recipient_cnpj=None,
            cst_pis="06",
            cst_cofins="06",
            aliq_pis=None,
            aliq_cofins=None,
            vl_bc_pis=None,
            vl_bc_cofins=None,
            vl_iss=None,
            cod_item="SRV002",
            cod_lst="01.02",
            nat_rec="101",
        )
        # Simulated invoice MUST be excluded (D6)
        sim_inv = _valid_invoice(
            id=3,
            invoice_number="SIM-3",
            status="SIMULADA",
            is_simulated=True,
            total_value=9999.0,
        )

        # Normalize expected fixture to CRLF explicitly
        expected = "\r\n".join(
            (FIXTURES_DIR / "sped_efd_contribuicoes_2024_02_golden.txt").read_text(encoding="utf-8").splitlines()
        )
        # Update 0200 item descriptions in fixture expectations: test verifies exact golden bytes
        gen = SpedGenerator(
            tenant=tenant,
            reference_month="2024-02",
            invoices=[inv1, inv2, sim_inv],
            item_descriptions={"SRV001": "SERVICOS DE TECNOLOGIA", "SRV002": "EXPORTACAO DE SERVICOS"},
        )
        actual = gen.generate()
        _assert_structural_invariants(actual)
        assert actual == expected

    @pytest.mark.parametrize("future_month", ["2027-01", "2027-12", "2028-06", "2100-12"])
    def test_rejects_2027_and_later_periods_with_structured_validation_error(self, future_month: str):
        from app.services.sped_generator import SpedGenerator, SpedValidationError

        gen = SpedGenerator(tenant=_valid_tenant(), reference_month=future_month, invoices=[])
        with pytest.raises(SpedValidationError) as exc_info:
            gen.generate()
        assert any(err["field"] == "reference_month" for err in exc_info.value.errors)

    def test_allows_cutoff_month_2026_12_and_empty_movement_blocks(self):
        from app.services.sped_generator import SpedGenerator

        gen = SpedGenerator(tenant=_valid_tenant(), reference_month="2026-12", invoices=[])
        output = gen.generate()
        lines = _assert_structural_invariants(output)
        assert "|0000|006|0|||01122026|31122026|" in lines[0]
        assert "|A001|1|" in lines
        assert "|A990|2|" in lines
        assert "|M001|1|" in lines
        assert "|M990|2|" in lines

    def test_missing_or_invalid_tenant_and_accountant_metadata_raises_structured_errors(self):
        from app.services.sped_generator import SpedGenerator, SpedValidationError

        bad_tenant = _valid_tenant(
            uf="XX",
            cod_mun="123",
            tax_regime="LUCRO_REAL",
            accountant_cpf="11111111111",
            accountant_crc="",
        )
        gen = SpedGenerator(tenant=bad_tenant, reference_month="2026-06", invoices=[])
        with pytest.raises(SpedValidationError) as exc_info:
            gen.generate()
        fields = {e["field"] for e in exc_info.value.errors}
        assert {"uf", "cod_mun", "tax_regime", "accountant_cpf", "accountant_crc"}.issubset(fields)

    def test_missing_explicit_invoice_tax_fields_fails_closed_without_inventing_rates(self):
        from app.services.sped_generator import SpedGenerator, SpedValidationError

        incomplete_inv = _valid_invoice(
            id=42,
            cst_pis="01",
            cst_cofins=None,
            aliq_pis=None,
            aliq_cofins=None,
            cod_item=None,
        )
        gen = SpedGenerator(tenant=_valid_tenant(), reference_month="2024-02", invoices=[incomplete_inv])
        with pytest.raises(SpedValidationError) as exc_info:
            gen.generate()
        fields = {e["field"] for e in exc_info.value.errors}
        assert any("aliq_pis" in f for f in fields)
        assert any("cst_cofins" in f for f in fields)
        assert any("cod_item" in f for f in fields)

    def test_non_taxed_cst_without_explicit_nat_rec_and_unsupported_cst_fail_closed(self):
        from app.services.sped_generator import SpedGenerator, SpedValidationError

        missing_nat_rec = _valid_invoice(
            id=50,
            cst_pis="06",
            cst_cofins="06",
            aliq_pis=None,
            aliq_cofins=None,
            nat_rec=None,
        )
        with pytest.raises(SpedValidationError) as exc1:
            SpedGenerator(tenant=_valid_tenant(), reference_month="2024-02", invoices=[missing_nat_rec]).generate()
        assert any("nat_rec" in e["field"] for e in exc1.value.errors)

        unsupported_cst = _valid_invoice(id=51, cst_pis="03", cst_cofins="03", aliq_pis=1.0, aliq_cofins=2.0)
        with pytest.raises(SpedValidationError) as exc2:
            SpedGenerator(tenant=_valid_tenant(), reference_month="2024-02", invoices=[unsupported_cst]).generate()
        assert any("cst_pis" in e["field"] for e in exc2.value.errors)

    def test_pipe_and_newline_injection_sanitized_preserving_field_counts(self):
        from app.services.sped_generator import SpedGenerator

        tenant = _valid_tenant(name="EMPRESA|COM|PIPE\r\nLTDA")
        inv = _valid_invoice(description="SERVICO | INJETADO\nSEGUNDA LINHA\r\nTERCEIRA")
        gen = SpedGenerator(tenant=tenant, reference_month="2024-02", invoices=[inv])
        output = gen.generate()
        lines = _assert_structural_invariants(output)
        a170_lines = [ln for ln in lines if ln.startswith("|A170|")]
        assert len(a170_lines) == 1
        assert len(a170_lines[0][1:-1].split("|")) == 18

    def test_cross_tenant_invoice_rejected_in_generator(self):
        from app.services.sped_generator import SpedGenerator, SpedValidationError

        tenant = _valid_tenant(id=1)
        foreign_inv = _valid_invoice(id=99, tenant_id=2)
        gen = SpedGenerator(tenant=tenant, reference_month="2024-02", invoices=[foreign_inv])
        with pytest.raises(SpedValidationError):
            gen.generate()

    def test_m205_m605_missing_darf_codes_fail_closed_when_contribution_payable_positive(self):
        from app.services.sped_generator import SpedGenerator, SpedValidationError

        tenant_no_darf = _valid_tenant(pis_darf_cod_rec=None, cofins_darf_cod_rec=None)
        taxed_inv = _valid_invoice(id=60, total_value=1000.0, cst_pis="01", cst_cofins="01", aliq_pis=0.65, aliq_cofins=3.0)

        with pytest.raises(SpedValidationError) as exc_info:
            SpedGenerator(tenant=tenant_no_darf, reference_month="2024-02", invoices=[taxed_inv]).generate()
        fields = {e["field"] for e in exc_info.value.errors}
        assert "pis_darf_cod_rec" in fields
        assert "cofins_darf_cod_rec" in fields

        # Non-taxed CST 06 only (VL_CONT_CUM_REC == 0) must NOT require DARF codes and must NOT emit M205/M605
        zero_inv = _valid_invoice(
            id=61,
            total_value=500.0,
            cst_pis="06",
            cst_cofins="06",
            aliq_pis=None,
            aliq_cofins=None,
            vl_bc_pis=None,
            vl_bc_cofins=None,
            nat_rec="101",
        )
        output = SpedGenerator(tenant=tenant_no_darf, reference_month="2024-02", invoices=[zero_inv]).generate()
        lines = _assert_structural_invariants(output)
        assert not any(ln.startswith("|M205|") or ln.startswith("|M605|") for ln in lines)

    @pytest.mark.parametrize(
        "field_name,bad_value",
        [
            ("vl_bc_pis", -1.0),
            ("vl_bc_pis", float("nan")),
            ("vl_bc_pis", float("inf")),
            ("vl_bc_pis", "not-a-number"),
            ("vl_bc_cofins", -5.0),
            ("vl_bc_cofins", float("-inf")),
            ("vl_bc_cofins", "abc"),
            ("vl_iss", -0.01),
            ("vl_iss", float("nan")),
            ("vl_iss", float("inf")),
            ("vl_iss", "invalid"),
            ("total_value", float("nan")),
            ("total_value", "bad"),
            ("aliq_pis", float("inf")),
            ("aliq_cofins", "bad"),
        ],
    )
    def test_invalid_non_finite_or_negative_numeric_fields_raise_structured_validation_error(
        self, field_name: str, bad_value
    ):
        from app.services.sped_generator import SpedGenerator, SpedValidationError

        inv = _valid_invoice(id=70, **{field_name: bad_value})
        with pytest.raises(SpedValidationError) as exc_info:
            SpedGenerator(tenant=_valid_tenant(), reference_month="2024-02", invoices=[inv]).generate()
        assert any(field_name in e["field"] for e in exc_info.value.errors)

    @pytest.mark.parametrize(
        "out_of_period_date",
        [
            datetime(2024, 1, 31, 23, 59, 59),
            datetime(2024, 3, 1, 0, 0, 0),
            datetime(2023, 2, 10, 10, 0, 0),
        ],
    )
    def test_invoice_issue_date_outside_requested_reference_month_rejected(self, out_of_period_date: datetime):
        from app.services.sped_generator import SpedGenerator, SpedValidationError

        inv = _valid_invoice(id=80, issue_date=out_of_period_date)
        with pytest.raises(SpedValidationError) as exc_info:
            SpedGenerator(tenant=_valid_tenant(), reference_month="2024-02", invoices=[inv]).generate()
        assert any("issue_date" in e["field"] for e in exc_info.value.errors)

    def test_b2b_0150_emitted_only_from_complete_real_data_and_deduplicated(self):
        from app.services.sped_generator import SpedGenerator, SpedValidationError

        b2b_1 = _valid_invoice(
            id=101,
            invoice_number="B2B-1",
            recipient_cnpj="11.444.777/0001-61",
            recipient_name="ALPHA SERVICOS LTDA",
            recipient_cod_pais="01058",
            recipient_cod_mun="3550308",
            recipient_address="RUA VERGUEIRO 500",
        )
        b2b_2 = _valid_invoice(
            id=102,
            invoice_number="B2B-2",
            issue_date=datetime(2024, 2, 12, 10, 0, 0),
            recipient_cnpj="11444777000161",
            recipient_name="ALPHA SERVICOS LTDA",
            recipient_cod_pais="01058",
            recipient_cod_mun="3550308",
            recipient_address="RUA VERGUEIRO 500",
        )
        b2c = _valid_invoice(
            id=103,
            invoice_number="B2C-1",
            issue_date=datetime(2024, 2, 14, 10, 0, 0),
            recipient_cnpj=None,
        )

        output = SpedGenerator(tenant=_valid_tenant(), reference_month="2024-02", invoices=[b2b_1, b2b_2, b2c]).generate()
        lines = _assert_structural_invariants(output)
        r0150 = [ln for ln in lines if ln.startswith("|0150|")]
        assert len(r0150) == 1
        assert r0150[0] == "|0150|11444777000161|ALPHA SERVICOS LTDA|01058|11444777000161|||3550308||RUA VERGUEIRO 500||||"

        a100_lines = [ln for ln in lines if ln.startswith("|A100|")]
        assert len(a100_lines) == 3
        assert a100_lines[0].split("|")[4] == "11444777000161"
        assert a100_lines[1].split("|")[4] == "11444777000161"
        assert a100_lines[2].split("|")[4] == ""

        # Conflicting participant metadata for same CNPJ fails closed
        b2b_conflict = _valid_invoice(
            id=104,
            invoice_number="B2B-CONF",
            issue_date=datetime(2024, 2, 15, 10, 0, 0),
            recipient_cnpj="11444777000161",
            recipient_name="OUTRA EMPRESA LTDA",
            recipient_cod_pais="01058",
            recipient_cod_mun="3550308",
            recipient_address="RUA VERGUEIRO 500",
        )
        with pytest.raises(SpedValidationError) as exc_info:
            SpedGenerator(tenant=_valid_tenant(), reference_month="2024-02", invoices=[b2b_1, b2b_conflict]).generate()
        assert any("recipient" in e["field"] for e in exc_info.value.errors)

    @pytest.mark.parametrize(
        "overrides,expected_field",
        [
            ({"recipient_cnpj": "11222333000199"}, "recipient_cnpj"),
            ({"recipient_name": None}, "recipient_name"),
            ({"recipient_name": "   "}, "recipient_name"),
            ({"recipient_cod_pais": None}, "recipient_cod_pais"),
            ({"recipient_cod_pais": "123"}, "recipient_cod_pais"),
            ({"recipient_cod_mun": None}, "recipient_cod_mun"),
            ({"recipient_cod_mun": "3550"}, "recipient_cod_mun"),
            ({"recipient_address": None}, "recipient_address"),
            ({"recipient_address": "   "}, "recipient_address"),
        ],
    )
    def test_b2b_incomplete_or_invalid_participant_fails_closed_never_fabricates(
        self, overrides: dict, expected_field: str
    ):
        from app.services.sped_generator import SpedGenerator, SpedValidationError

        base = {
            "id": 110,
            "recipient_cnpj": "11444777000161",
            "recipient_name": "EMPRESA REAL LTDA",
            "recipient_cod_pais": "01058",
            "recipient_cod_mun": "3550308",
            "recipient_address": "AV BRASIL 200",
        }
        base.update(overrides)
        inv = _valid_invoice(**base)
        with pytest.raises(SpedValidationError) as exc_info:
            SpedGenerator(tenant=_valid_tenant(), reference_month="2024-02", invoices=[inv]).generate()
        assert any(expected_field in e["field"] for e in exc_info.value.errors)

    @pytest.mark.parametrize(
        "tenant_overrides,expected_field",
        [
            ({"tax_regime": "CPRB"}, "tax_regime"),
            ({"tax_regime": "LUCRO_PRESUMIDO_CPRB"}, "tax_regime"),
            ({"tax_regime": "INSTITUICAO_FINANCEIRA"}, "tax_regime"),
            ({"ind_ativ": "3"}, "ind_ativ"),
            ({"ind_ativ": "0"}, "ind_ativ"),
            ({"cprb_enabled": True}, "cprb_enabled"),
            ({"is_financial_institution": True}, "is_financial_institution"),
        ],
    )
    def test_rejects_unsupported_cprb_and_financial_institution_with_structured_error(
        self, tenant_overrides: dict, expected_field: str
    ):
        from app.services.sped_generator import SpedGenerator, SpedValidationError

        bad_tenant = _valid_tenant(**tenant_overrides)
        with pytest.raises(SpedValidationError) as exc_info:
            SpedGenerator(tenant=bad_tenant, reference_month="2024-02", invoices=[]).generate()
        assert any(e["field"] == expected_field for e in exc_info.value.errors)

    @pytest.mark.parametrize("non_taxed_cst", ["04", "06", "07", "08", "09", "49"])
    @pytest.mark.parametrize("rate_field", ["aliq_pis", "aliq_cofins"])
    @pytest.mark.parametrize("bad_rate", [-0.01, -5.0, float("nan"), float("inf"), float("-inf"), "bad-rate", True])
    def test_non_taxed_csts_reject_negative_or_non_finite_aliq_pis_and_cofins(
        self, non_taxed_cst: str, rate_field: str, bad_rate
    ):
        from app.services.sped_generator import SpedGenerator, SpedValidationError

        nat_rec = "101" if non_taxed_cst in {"04", "06", "07", "08", "09"} else None
        rate_overrides = {"aliq_pis": None, "aliq_cofins": None, rate_field: bad_rate}
        inv = _valid_invoice(
            id=120,
            cst_pis=non_taxed_cst,
            cst_cofins=non_taxed_cst,
            vl_bc_pis=None,
            vl_bc_cofins=None,
            nat_rec=nat_rec,
            **rate_overrides,
        )
        with pytest.raises(SpedValidationError) as exc_info:
            SpedGenerator(tenant=_valid_tenant(), reference_month="2024-02", invoices=[inv]).generate()
        assert any(rate_field in e["field"] for e in exc_info.value.errors)

    def test_non_taxed_cst_accepts_explicit_zero_rate_and_emits_valid_sped(self):
        from app.services.sped_generator import SpedGenerator

        inv = _valid_invoice(
            id=121,
            cst_pis="06",
            cst_cofins="06",
            aliq_pis=0.0,
            aliq_cofins=0.0,
            vl_bc_pis=None,
            vl_bc_cofins=None,
            nat_rec="101",
        )
        output = SpedGenerator(tenant=_valid_tenant(), reference_month="2024-02", invoices=[inv]).generate()
        _assert_structural_invariants(output)

    def test_m210_m610_and_m200_m600_compute_from_consolidated_base_and_rate_not_sum_of_rounded_invoices(self):
        from app.services.sped_generator import SpedGenerator

        # 3 invoices of 10.17 with basic Lucro Presumido rates (0.65% PIS, 3.00% COFINS):
        # Per-invoice PIS: 10.17 * 0.65% = 0.066105 -> 0.07 each (sum of rounded = 0.21)
        # Consolidated M210: 30.51 * 0.65% = 0.198315 -> 0.20
        # Per-invoice COFINS: 10.17 * 3.00% = 0.3051 -> 0.31 each (sum of rounded = 0.93)
        # Consolidated M610: 30.51 * 3.00% = 0.9153 -> 0.92
        invoices = [
            _valid_invoice(
                id=200 + idx,
                invoice_number=f"NF-RND-{idx}",
                issue_date=datetime(2024, 2, 10 + idx, 10, 0, 0),
                total_value=10.17,
                vl_bc_pis=10.17,
                vl_bc_cofins=10.17,
                cst_pis="01",
                cst_cofins="01",
                aliq_pis=0.65,
                aliq_cofins=3.0,
                vl_iss=None,
            )
            for idx in range(3)
        ]

        output = SpedGenerator(tenant=_valid_tenant(), reference_month="2024-02", invoices=invoices).generate()
        lines = _assert_structural_invariants(output)

        m200 = next(ln for ln in lines if ln.startswith("|M200|")).split("|")
        m205 = next(ln for ln in lines if ln.startswith("|M205|")).split("|")
        m210 = next(ln for ln in lines if ln.startswith("|M210|")).split("|")
        assert m210[2] == "51"
        assert m210[3] == "30,51"  # VL_REC_BRT
        assert m210[4] == "30,51"  # VL_BC_CONT
        assert m210[7] == "30,51"  # VL_BC_CONT_AJUS
        assert m210[8] == "0,6500"  # ALIQ_PIS
        assert m210[11] == "0,20"  # VL_CONT_APUR (not 0,21)
        assert m210[16] == "0,20"  # VL_CONT_PER
        assert m200[9] == "0,20"
        assert m200[12] == "0,20"
        assert m200[13] == "0,20"
        assert m205[4] == "0,20"

        m600 = next(ln for ln in lines if ln.startswith("|M600|")).split("|")
        m605 = next(ln for ln in lines if ln.startswith("|M605|")).split("|")
        m610 = next(ln for ln in lines if ln.startswith("|M610|")).split("|")
        assert m610[2] == "51"
        assert m610[3] == "30,51"
        assert m610[4] == "30,51"
        assert m610[7] == "30,51"
        assert m610[8] == "3,0000"
        assert m610[11] == "0,92"  # VL_CONT_APUR (not 0,93)
        assert m610[16] == "0,92"
        assert m600[9] == "0,92"
        assert m600[12] == "0,92"
        assert m600[13] == "0,92"
        assert m605[4] == "0,92"

    def test_multi_invoice_sub_cent_drift_triggers_m205_m605_and_darf_code_requirement(self):
        from app.services.sped_generator import SpedGenerator, SpedValidationError

        # 4 invoices of 0.70 at 0.65%:
        # Per-invoice: 0.70 * 0.65% = 0.00455 -> 0.00 each (sum of rounded = 0.00)
        # Consolidated M210/M610: 2.80 * 0.65% = 0.0182 -> 0.02 -> MUST emit M205/M605 and require DARF codes
        invoices = [
            _valid_invoice(
                id=210 + idx,
                invoice_number=f"NF-TINY-{idx}",
                issue_date=datetime(2024, 2, 1 + idx, 10, 0, 0),
                total_value=0.70,
                vl_bc_pis=0.70,
                vl_bc_cofins=0.70,
                cst_pis="01",
                cst_cofins="01",
                aliq_pis=0.65,
                aliq_cofins=0.65,
                vl_iss=None,
            )
            for idx in range(4)
        ]

        # Without DARF codes, MUST fail closed because consolidated M200/M600 payable is 0.02 > 0
        tenant_no_darf = _valid_tenant(pis_darf_cod_rec=None, cofins_darf_cod_rec=None)
        with pytest.raises(SpedValidationError) as exc_info:
            SpedGenerator(tenant=tenant_no_darf, reference_month="2024-02", invoices=invoices).generate()
        fields = {e["field"] for e in exc_info.value.errors}
        assert "pis_darf_cod_rec" in fields
        assert "cofins_darf_cod_rec" in fields

        # With DARF codes, emits 0,02 across M210/M200/M205 and M610/M600/M605
        output = SpedGenerator(tenant=_valid_tenant(), reference_month="2024-02", invoices=invoices).generate()
        lines = _assert_structural_invariants(output)
        assert next(ln for ln in lines if ln.startswith("|M205|")).split("|")[4] == "0,02"
        assert next(ln for ln in lines if ln.startswith("|M605|")).split("|")[4] == "0,02"

    def test_multi_bucket_m210_m610_totals_sum_exact_decimal_bucket_contributions_into_m200_m600(self):
        from app.services.sped_generator import SpedGenerator

        invoices = [
            # Bucket 1: COD_CONT=51, ALIQ=0.65% -> 3 x 10.17 = 30.51 -> 0.20 PIS; 3.00% -> 0.92 COFINS
            *[
                _valid_invoice(
                    id=220 + idx,
                    invoice_number=f"NF-B1-{idx}",
                    issue_date=datetime(2024, 2, 1 + idx, 10, 0, 0),
                    total_value=10.17,
                    vl_bc_pis=10.17,
                    vl_bc_cofins=10.17,
                    cst_pis="01",
                    cst_cofins="01",
                    aliq_pis=0.65,
                    aliq_cofins=3.0,
                    vl_iss=None,
                )
                for idx in range(3)
            ],
            # Bucket 2: COD_CONT=52, ALIQ=1.25% PIS, 2.50% COFINS -> 3 x 10.17 = 30.51
            # PIS: 30.51 * 1.25% = 0.381375 -> 0.38 (per-invoice: 0.127125 -> 0.13 x 3 = 0.39)
            # COFINS: 30.51 * 2.50% = 0.76275 -> 0.76 (per-invoice: 0.25425 -> 0.25 x 3 = 0.75)
            *[
                _valid_invoice(
                    id=230 + idx,
                    invoice_number=f"NF-B2-{idx}",
                    issue_date=datetime(2024, 2, 10 + idx, 10, 0, 0),
                    total_value=10.17,
                    vl_bc_pis=10.17,
                    vl_bc_cofins=10.17,
                    cst_pis="02",
                    cst_cofins="02",
                    aliq_pis=1.25,
                    aliq_cofins=2.5,
                    vl_iss=None,
                )
                for idx in range(3)
            ],
        ]

        output = SpedGenerator(tenant=_valid_tenant(), reference_month="2024-02", invoices=invoices).generate()
        lines = _assert_structural_invariants(output)
        m210_lines = [ln.split("|") for ln in lines if ln.startswith("|M210|")]
        m610_lines = [ln.split("|") for ln in lines if ln.startswith("|M610|")]
        assert len(m210_lines) == 2
        assert len(m610_lines) == 2
        assert [row[11] for row in m210_lines] == ["0,20", "0,38"]
        assert [row[11] for row in m610_lines] == ["0,92", "0,76"]
        assert next(ln for ln in lines if ln.startswith("|M200|")).split("|")[9] == "0,58"
        assert next(ln for ln in lines if ln.startswith("|M205|")).split("|")[4] == "0,58"
        assert next(ln for ln in lines if ln.startswith("|M600|")).split("|")[9] == "1,68"
        assert next(ln for ln in lines if ln.startswith("|M605|")).split("|")[4] == "1,68"

    @pytest.mark.parametrize(
        "overrides,expected_field",
        [
            ({"recipient_cod_pais": "02496"}, "recipient_cod_pais"),
            ({"recipient_cod_pais": "02496", "recipient_cod_mun": None}, "recipient_cod_pais"),
            ({"recipient_cnpj": None, "recipient_name": "ORPHAN SA", "recipient_cod_pais": None, "recipient_cod_mun": None, "recipient_address": None}, "recipient_cnpj"),
            ({"recipient_cnpj": None, "recipient_name": None, "recipient_cod_pais": "01058", "recipient_cod_mun": None, "recipient_address": None}, "recipient_cnpj"),
        ],
    )
    def test_b2b_0150_enforces_brazil_cod_pais_cnpj_consistency_and_rejects_orphans(
        self, overrides: dict, expected_field: str
    ):
        from app.services.sped_generator import SpedGenerator, SpedValidationError

        base = {
            "id": 130,
            "recipient_cnpj": "11444777000161",
            "recipient_name": "EMPRESA REAL LTDA",
            "recipient_cod_pais": "01058",
            "recipient_cod_mun": "3550308",
            "recipient_address": "AV BRASIL 200",
        }
        base.update(overrides)
        inv = _valid_invoice(**base)
        with pytest.raises(SpedValidationError) as exc_info:
            SpedGenerator(tenant=_valid_tenant(), reference_month="2024-02", invoices=[inv]).generate()
        assert any(expected_field in e["field"] for e in exc_info.value.errors)


class TestTenantFiscalSettingsAndSpedEndpoint:
    def test_fiscal_settings_rbac_and_end_to_end_sped_export_with_2027_rejection(self, app_context):
        from app.models.invoice import Invoice

        client = app_context["client"]
        t1, _ = create_user_and_tenant(
            app_context["SessionAuth"],
            email="fiscal_admin@empresa.com",
            tenant_name="EMPRESA EXEMPLO SERVICOS LTDA",
            tenant_cnpj="11222333000181",
            role="TENANT_ADMIN",
        )
        create_user_and_tenant(
            app_context["SessionAuth"],
            email="fiscal_member@empresa.com",
            tenant_name="EMPRESA EXEMPLO SERVICOS LTDA",
            tenant_cnpj="11222333000181",
            role="MEMBER",
        )

        # 1. Before configuring fiscal settings, SPED export fails closed with structured 422
        _, csrf_admin = login_client(client, "fiscal_admin@empresa.com")
        r_unconfigured = client.get("/api/v1/reports/sped/2024-02")
        assert r_unconfigured.status_code == 422
        detail = r_unconfigured.json()["detail"]
        assert isinstance(detail, dict) and "errors" in detail

        # 2. MEMBER cannot update fiscal settings -> 403
        _, csrf_member = login_client(client, "fiscal_member@empresa.com")
        payload = {
            "uf": "SP",
            "cod_mun": "3550308",
            "inscricao_estadual": "123456789012",
            "inscricao_municipal": "98765432",
            "tax_regime": "LUCRO_PRESUMIDO",
            "accountant_name": "MARIA CONTADORA",
            "accountant_cpf": "52998224725",
            "accountant_crc": "1SP123456/O-0",
            "accountant_cnpj": "11444777000161",
            "accountant_phone": "11988887777",
            "accountant_email": "maria@contabilidade.com.br",
            "accountant_cod_mun": "3550308",
            "pis_darf_cod_rec": "810902",
            "cofins_darf_cod_rec": "217201",
        }
        assert (
            client.put("/api/v1/tenant/fiscal-settings", json=payload, headers={"X-CSRF-Token": csrf_member}).status_code
            == 403
        )

        # 3. TENANT_ADMIN configures fiscal settings -> 200
        _, csrf_admin = login_client(client, "fiscal_admin@empresa.com")
        r_put = client.put("/api/v1/tenant/fiscal-settings", json=payload, headers={"X-CSRF-Token": csrf_admin})
        assert r_put.status_code == 200, r_put.text
        assert r_put.json()["tax_regime"] == "LUCRO_PRESUMIDO"

        r_get = client.get("/api/v1/tenant/fiscal-settings")
        assert r_get.status_code == 200
        assert r_get.json()["accountant_crc"] == "1SP123456/O-0"

        # 4. Seed confirmed invoice + simulated invoice (must be excluded)
        with app_context["SessionApp"]() as db:
            db.add_all(
                [
                    Invoice(
                        tenant_id=t1,
                        invoice_number="NF-2024-001",
                        total_value=1000.0,
                        issue_date=datetime(2024, 2, 10, 10, 0, 0),
                        description="CONSULTORIA EM ENGENHARIA",
                        status="PROCESSADO",
                        is_simulated=False,
                        cst_pis="01",
                        cst_cofins="01",
                        aliq_pis=0.65,
                        aliq_cofins=3.0,
                        vl_bc_pis=1000.0,
                        vl_bc_cofins=1000.0,
                        vl_iss=50.0,
                        cod_item="SRV001",
                        cod_lst="01.01",
                    ),
                    Invoice(
                        tenant_id=t1,
                        invoice_number="SIM-999",
                        total_value=9999.0,
                        issue_date=datetime(2024, 2, 15, 10, 0, 0),
                        description="SIMULACAO EXCLUIDA",
                        status="SIMULADA",
                        is_simulated=True,
                    ),
                ]
            )
            db.commit()

        # 5. SPED export for 2024-02 succeeds with official EFD-Contribuições v1.35 layout
        r_sped = client.get("/api/v1/reports/sped/2024-02")
        assert r_sped.status_code == 200, r_sped.text
        _assert_structural_invariants(r_sped.text)
        assert "|0000|006|0|||01022024|29022024|EMPRESA EXEMPLO SERVICOS LTDA|11222333000181|SP|3550308||00|1|" in r_sped.text
        assert "|0110|2||1|9|" in r_sped.text
        assert "NF-2024-001" in r_sped.text
        assert "SIM-999" not in r_sped.text
        assert "9999,00" not in r_sped.text

        # 6. SPED export for 2027-01 rejected with structured 422
        r_2027 = client.get("/api/v1/reports/sped/2027-01")
        assert r_2027.status_code == 422
        assert "2026-12" in str(r_2027.json())

    def test_fiscal_settings_rejects_cprb_and_financial_institution_with_structured_422(self, app_context):
        client = app_context["client"]
        create_user_and_tenant(
            app_context["SessionAuth"],
            email="h2_admin@empresa.com",
            tenant_name="EMPRESA H2 LTDA",
            tenant_cnpj="11222333000181",
            role="TENANT_ADMIN",
        )
        _, csrf = login_client(client, "h2_admin@empresa.com")

        base_payload = {
            "uf": "SP",
            "cod_mun": "3550308",
            "tax_regime": "LUCRO_PRESUMIDO",
            "accountant_name": "MARIA CONTADORA",
            "accountant_cpf": "52998224725",
            "accountant_crc": "1SP123456/O-0",
        }

        for bad_patch, expected_field in (
            ({"tax_regime": "CPRB"}, "tax_regime"),
            ({"tax_regime": "INSTITUICAO_FINANCEIRA"}, "tax_regime"),
            ({"ind_ativ": "3"}, "ind_ativ"),
            ({"cprb_enabled": True}, "cprb_enabled"),
        ):
            resp = client.put(
                "/api/v1/tenant/fiscal-settings",
                json={**base_payload, **bad_patch},
                headers={"X-CSRF-Token": csrf},
            )
            assert resp.status_code == 422, f"Expected 422 for {bad_patch}, got {resp.status_code}: {resp.text}"
            detail = resp.json()["detail"]
            assert isinstance(detail, dict) and "errors" in detail, f"Expected structured 422 dict, got: {detail}"
            assert any(e["field"] == expected_field for e in detail["errors"])

    def test_invoice_participant_and_fiscal_capture_api_roundtrip_and_sped_export(self, app_context):
        from app.models.invoice import Invoice
        from app.models.tenant import Tenant

        client = app_context["client"]
        t1, _ = create_user_and_tenant(
            app_context["SessionAuth"],
            email="b2b_admin@empresa.com",
            tenant_name="PRESTADORA H2 LTDA",
            tenant_cnpj="11222333000181",
            role="TENANT_ADMIN",
        )
        t2, _ = create_user_and_tenant(
            app_context["SessionAuth"],
            email="other_tenant@empresa.com",
            tenant_name="OUTRA EMPRESA LTDA",
            tenant_cnpj="11444777000161",
            role="TENANT_ADMIN",
        )
        _, csrf = login_client(client, "b2b_admin@empresa.com")

        settings_payload = {
            "uf": "SP",
            "cod_mun": "3550308",
            "tax_regime": "LUCRO_PRESUMIDO",
            "accountant_name": "MARIA CONTADORA",
            "accountant_cpf": "52998224725",
            "accountant_crc": "1SP123456/O-0",
            "pis_darf_cod_rec": "810902",
            "cofins_darf_cod_rec": "217201",
        }
        assert (
            client.put("/api/v1/tenant/fiscal-settings", json=settings_payload, headers={"X-CSRF-Token": csrf}).status_code
            == 200
        )

        with app_context["SessionApp"]() as db:
            inv_real = Invoice(
                tenant_id=t1,
                invoice_number="NF-B2B-10",
                total_value=2000.0,
                issue_date=datetime(2024, 2, 18, 14, 0, 0),
                description="DESENVOLVIMENTO DE SOFTWARE",
                status="PROCESSADO",
                is_simulated=False,
            )
            inv_sim = Invoice(
                tenant_id=t1,
                invoice_number="SIM-B2B-1",
                total_value=500.0,
                issue_date=datetime(2024, 2, 19, 14, 0, 0),
                status="SIMULADA",
                is_simulated=True,
            )
            inv_other = Invoice(
                tenant_id=t2,
                invoice_number="NF-T2-1",
                total_value=100.0,
                issue_date=datetime(2024, 2, 20, 14, 0, 0),
                status="PROCESSADO",
            )
            db.add_all([inv_real, inv_sim, inv_other])
            db.commit()
            real_id, sim_id, other_id = inv_real.id, inv_sim.id, inv_other.id

        # Cross-tenant -> 404; simulated -> 422; incomplete B2B -> 422 structured
        assert (
            client.patch(
                f"/api/v1/invoices/{other_id}/fiscal-data",
                json={"cod_item": "SRV001"},
                headers={"X-CSRF-Token": csrf},
            ).status_code
            == 404
        )
        assert (
            client.patch(
                f"/api/v1/invoices/{sim_id}/fiscal-data",
                json={"cod_item": "SRV001"},
                headers={"X-CSRF-Token": csrf},
            ).status_code
            == 422
        )
        r_incomplete = client.patch(
            f"/api/v1/invoices/{real_id}/fiscal-data",
            json={
                "recipient_cnpj": "11.444.777/0001-61",
                "cod_item": "SRV001",
                "cst_pis": "01",
                "cst_cofins": "01",
                "aliq_pis": 0.65,
                "aliq_cofins": 3.0,
            },
            headers={"X-CSRF-Token": csrf},
        )
        assert r_incomplete.status_code == 422
        assert isinstance(r_incomplete.json()["detail"], dict) and "errors" in r_incomplete.json()["detail"]

        # Complete B2B participant + fiscal capture -> 200
        complete_payload = {
            "recipient_cnpj": "11.444.777/0001-61",
            "recipient_name": "TOMADOR REAL B2B SA",
            "recipient_cod_pais": "01058",
            "recipient_cod_mun": "3550308",
            "recipient_address": "RUA DA CONSOLACAO 500",
            "cst_pis": "01",
            "cst_cofins": "01",
            "aliq_pis": 0.65,
            "aliq_cofins": 3.0,
            "vl_bc_pis": 2000.0,
            "vl_bc_cofins": 2000.0,
            "vl_iss": 100.0,
            "cod_item": "SRV001",
            "cod_lst": "01.01",
        }
        r_ok = client.patch(
            f"/api/v1/invoices/{real_id}/fiscal-data",
            json=complete_payload,
            headers={"X-CSRF-Token": csrf},
        )
        assert r_ok.status_code == 200, r_ok.text
        body = r_ok.json()
        assert body["recipient_cnpj"] == "11444777000161"
        assert body["recipient_name"] == "TOMADOR REAL B2B SA"
        assert body["recipient_address"] == "RUA DA CONSOLACAO 500"

        # Verify persisted fields are returned on GET /api/v1/invoices/
        r_list = client.get("/api/v1/invoices/")
        assert r_list.status_code == 200
        persisted_item = next(item for item in r_list.json() if item["id"] == real_id)
        assert persisted_item["recipient_cnpj"] == "11444777000161"
        assert persisted_item["recipient_name"] == "TOMADOR REAL B2B SA"

        # Verify SPED export emits 0150 + A100 COD_PART and omits Blocks I/P
        r_sped = client.get("/api/v1/reports/sped/2024-02")
        assert r_sped.status_code == 200, r_sped.text
        lines = _assert_structural_invariants(r_sped.text)
        assert "|0150|11444777000161|TOMADOR REAL B2B SA|01058|11444777000161|||3550308||RUA DA CONSOLACAO 500||||" in lines
        assert any(ln.startswith("|A100|1|0|11444777000161|00|||NF-B2B-10|") for ln in lines)

        # DB-level unsupported financial-institution or CPRB activity fails closed on SPED endpoint with 422
        with app_context["SessionAuth"]() as db_auth:
            tenant_row = db_auth.query(Tenant).filter(Tenant.id == t1).first()
            tenant_row.ind_ativ = "3"
            db_auth.commit()

        r_fin = client.get("/api/v1/reports/sped/2024-02")
        assert r_fin.status_code == 422
        assert any(e["field"] == "ind_ativ" for e in r_fin.json()["detail"]["errors"])

        with app_context["SessionAuth"]() as db_auth:
            tenant_row = db_auth.query(Tenant).filter(Tenant.id == t1).first()
            tenant_row.ind_ativ = "1"
            tenant_row.cprb_enabled = True
            db_auth.commit()

        r_cprb = client.get("/api/v1/reports/sped/2024-02")
        assert r_cprb.status_code == 422
        assert any(e["field"] == "cprb_enabled" for e in r_cprb.json()["detail"]["errors"])

    def test_fiscal_settings_enforces_accountant_email_max_50_and_rejects_is_financial_institution(self, app_context):
        client = app_context["client"]
        create_user_and_tenant(
            app_context["SessionAuth"],
            email="email_fin_admin@empresa.com",
            tenant_name="EMPRESA EMAIL FIN LTDA",
            tenant_cnpj="11222333000181",
            role="TENANT_ADMIN",
        )
        _, csrf = login_client(client, "email_fin_admin@empresa.com")

        base_payload = {
            "uf": "SP",
            "cod_mun": "3550308",
            "tax_regime": "LUCRO_PRESUMIDO",
            "accountant_name": "MARIA CONTADORA",
            "accountant_cpf": "52998224725",
            "accountant_crc": "1SP123456/O-0",
        }

        # 51-char valid email exceeds VARCHAR(50) -> 422
        too_long_email = f"{'a' * 30}@contabilidade.com.br"
        assert len(too_long_email) == 51
        r_long = client.put(
            "/api/v1/tenant/fiscal-settings",
            json={**base_payload, "accountant_email": too_long_email},
            headers={"X-CSRF-Token": csrf},
        )
        assert r_long.status_code == 422, f"Expected 422 for 51-char email, got {r_long.status_code}: {r_long.text}"

        # Explicit is_financial_institution=True MUST return structured 422 (never silently ignored)
        r_fin = client.put(
            "/api/v1/tenant/fiscal-settings",
            json={**base_payload, "is_financial_institution": True},
            headers={"X-CSRF-Token": csrf},
        )
        assert r_fin.status_code == 422, f"Expected 422 for is_financial_institution=True, got {r_fin.status_code}: {r_fin.text}"
        detail = r_fin.json()["detail"]
        assert isinstance(detail, dict) and "errors" in detail
        assert any(e["field"] == "is_financial_institution" for e in detail["errors"])

        # Exactly 50-char email + is_financial_institution=False -> 200
        exact_50_email = f"{'a' * 29}@contabilidade.com.br"
        assert len(exact_50_email) == 50
        r_ok = client.put(
            "/api/v1/tenant/fiscal-settings",
            json={**base_payload, "accountant_email": exact_50_email, "is_financial_institution": False},
            headers={"X-CSRF-Token": csrf},
        )
        assert r_ok.status_code == 200, r_ok.text
        assert r_ok.json()["accountant_email"] == exact_50_email

    def test_partial_patch_fiscal_data_validates_effective_participant_clears_dependents_and_edits_issue_date(
        self, app_context
    ):
        from app.models.invoice import Invoice

        client = app_context["client"]
        t1, _ = create_user_and_tenant(
            app_context["SessionAuth"],
            email="patch_admin@empresa.com",
            tenant_name="EMPRESA PATCH LTDA",
            tenant_cnpj="11222333000181",
            role="TENANT_ADMIN",
        )
        _, csrf = login_client(client, "patch_admin@empresa.com")

        settings_payload = {
            "uf": "SP",
            "cod_mun": "3550308",
            "tax_regime": "LUCRO_PRESUMIDO",
            "accountant_name": "MARIA CONTADORA",
            "accountant_cpf": "52998224725",
            "accountant_crc": "1SP123456/O-0",
            "pis_darf_cod_rec": "810902",
            "cofins_darf_cod_rec": "217201",
        }
        assert (
            client.put("/api/v1/tenant/fiscal-settings", json=settings_payload, headers={"X-CSRF-Token": csrf}).status_code
            == 200
        )

        with app_context["SessionApp"]() as db:
            inv = Invoice(
                tenant_id=t1,
                invoice_number="NF-OCR-1",
                total_value=1000.0,
                issue_date=None,
                description="SERVICO OCR SEM DATA",
                status="PROCESSADO",
                is_simulated=False,
            )
            db.add(inv)
            db.commit()
            inv_id = inv.id

        # 1. Partial PATCH with orphaned participant field (no recipient_cnpj) -> 422
        r_orphan = client.patch(
            f"/api/v1/invoices/{inv_id}/fiscal-data",
            json={"recipient_name": "ORPHAN CORP"},
            headers={"X-CSRF-Token": csrf},
        )
        assert r_orphan.status_code == 422, f"Expected 422 for orphaned recipient_name, got {r_orphan.status_code}: {r_orphan.text}"

        # 2. Non-Brazil COD_PAIS with CNPJ -> 422
        r_foreign = client.patch(
            f"/api/v1/invoices/{inv_id}/fiscal-data",
            json={
                "recipient_cnpj": "11.444.777/0001-61",
                "recipient_name": "FOREIGN CORP",
                "recipient_cod_pais": "02496",
                "recipient_cod_mun": "3550308",
                "recipient_address": "MAIN ST 100",
            },
            headers={"X-CSRF-Token": csrf},
        )
        assert r_foreign.status_code == 422
        assert any(e["field"] == "recipient_cod_pais" for e in r_foreign.json()["detail"]["errors"])

        # 3. Complete Brazilian B2B participant + explicit issue_date correction -> 200
        r_set = client.patch(
            f"/api/v1/invoices/{inv_id}/fiscal-data",
            json={
                "issue_date": "2024-02-15",
                "recipient_cnpj": "11.444.777/0001-61",
                "recipient_name": "TOMADOR BRASIL SA",
                "recipient_cod_pais": "01058",
                "recipient_cod_mun": "3550308",
                "recipient_address": "AV PAULISTA 1000",
                "cst_pis": "01",
                "cst_cofins": "01",
                "aliq_pis": 0.65,
                "aliq_cofins": 3.0,
                "cod_item": "SRV001",
            },
            headers={"X-CSRF-Token": csrf},
        )
        assert r_set.status_code == 200, r_set.text
        assert r_set.json()["issue_date"].startswith("2024-02-15")

        # 3b. Invalid issue_date rejected with 422
        assert (
            client.patch(
                f"/api/v1/invoices/{inv_id}/fiscal-data",
                json={"issue_date": "not-a-date"},
                headers={"X-CSRF-Token": csrf},
            ).status_code
            == 422
        )
        assert (
            client.patch(
                f"/api/v1/invoices/{inv_id}/fiscal-data",
                json={"issue_date": 1707955200},
                headers={"X-CSRF-Token": csrf},
            ).status_code
            == 422
        )

        # 4. Partial PATCH updating only recipient_name on existing B2B participant -> 200
        r_partial_ok = client.patch(
            f"/api/v1/invoices/{inv_id}/fiscal-data",
            json={"recipient_name": "TOMADOR BRASIL ATUALIZADO SA"},
            headers={"X-CSRF-Token": csrf},
        )
        assert r_partial_ok.status_code == 200, r_partial_ok.text
        assert r_partial_ok.json()["recipient_name"] == "TOMADOR BRASIL ATUALIZADO SA"
        assert r_partial_ok.json()["recipient_cnpj"] == "11444777000161"

        # 4b. Partial PATCH clearing required dependent while recipient_cnpj remains -> 422
        r_clear_dep = client.patch(
            f"/api/v1/invoices/{inv_id}/fiscal-data",
            json={"recipient_name": None},
            headers={"X-CSRF-Token": csrf},
        )
        assert r_clear_dep.status_code == 422
        assert any(e["field"] == "recipient_name" for e in r_clear_dep.json()["detail"]["errors"])

        # 4c. Partial PATCH changing COD_PAIS to non-Brazil on existing B2B participant -> 422
        r_bad_pais = client.patch(
            f"/api/v1/invoices/{inv_id}/fiscal-data",
            json={"recipient_cod_pais": "02496"},
            headers={"X-CSRF-Token": csrf},
        )
        assert r_bad_pais.status_code == 422
        assert any(e["field"] == "recipient_cod_pais" for e in r_bad_pais.json()["detail"]["errors"])

        # 5. Partial PATCH clearing recipient_cnpj while simultaneously supplying non-empty recipient_name -> 422
        r_contradict = client.patch(
            f"/api/v1/invoices/{inv_id}/fiscal-data",
            json={"recipient_cnpj": None, "recipient_name": "STILL PRESENT"},
            headers={"X-CSRF-Token": csrf},
        )
        assert r_contradict.status_code == 422

        # 6. Partial PATCH clearing recipient_cnpj -> 200 AND clears all dependent participant fields
        r_clear = client.patch(
            f"/api/v1/invoices/{inv_id}/fiscal-data",
            json={"recipient_cnpj": None},
            headers={"X-CSRF-Token": csrf},
        )
        assert r_clear.status_code == 200, r_clear.text
        cleared = r_clear.json()
        assert cleared["recipient_cnpj"] is None
        assert cleared["recipient_name"] is None
        assert cleared["recipient_cod_pais"] is None
        assert cleared["recipient_cod_mun"] is None
        assert cleared["recipient_address"] is None

        # Verify SPED succeeds with corrected issue_date and B2C (no 0150)
        r_sped = client.get("/api/v1/reports/sped/2024-02")
        assert r_sped.status_code == 200, r_sped.text
        lines = _assert_structural_invariants(r_sped.text)
        assert not any(ln.startswith("|0150|") for ln in lines)
        assert any("|NF-OCR-1||15022024|15022024|" in ln for ln in lines)
