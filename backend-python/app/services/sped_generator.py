"""
Official EFD-Contribuições (Guia Prático v1.35 / COD_VER=006 / PGE v6.2.0) generator.

Supported scope (Decision D3, events e126 & e130):
- Tax regime: LUCRO_PRESUMIDO exclusively (COD_INC_TRIB=2, IND_REG_CUM=9).
- Reference period: up to 2026-12 inclusive; 2027-01 and later rejected (NT RFB 13/2026).
- Simulated invoices (is_simulated=True or status=='SIMULADA') excluded (Decision D6).
- Zero invented tax rates, CSTs, item codes, NAT_REC codes, or DARF revenue codes: fails closed
  with structured 422 whenever required source fiscal data is missing, non-finite, negative,
  out-of-period, or unsupported.
"""

import calendar
import re
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any, Optional

from app.schemas.report import parse_reference_month
from app.schemas.tenant import VALID_BRAZILIAN_UFS, normalize_and_validate_cpf
from app.schemas.user import normalize_and_validate_cnpj

COD_VER_EFD_CONTRIBUICOES = "006"
SUPPORTED_TAX_REGIME = "LUCRO_PRESUMIDO"
SUPPORTED_IND_ATIV = "1"  # Prestador de serviços
BRAZIL_BACEN_COD_PAIS = "01058"
SPED_MAX_YEAR = 2026

ELIGIBLE_INVOICE_STATUSES = frozenset({"PROCESSADO", "PROCESSED", "EMITIDA", "BILLED"})
# Lucro Presumido cumulative revenue CST -> Tabela 4.3.5 COD_CONT mapping
TAXED_CST_TO_COD_CONT = {
    "01": "51",  # Contribuição cumulativa apurada a alíquota básica
    "02": "52",  # Contribuição cumulativa apurada a alíquotas diferenciadas
}
NON_TAXED_M400_CSTS = frozenset({"04", "06", "07", "08", "09"})
OTHER_REVENUE_CSTS = frozenset({"49"})
VALID_REVENUE_CSTS = frozenset(TAXED_CST_TO_COD_CONT.keys()) | NON_TAXED_M400_CSTS | OTHER_REVENUE_CSTS


class SpedValidationError(ValueError):
    """Raised when EFD-Contribuições preconditions or source fiscal data are missing/invalid."""

    def __init__(
        self,
        errors: list[dict[str, str]],
        message: str = "Dados fiscais incompletos ou inválidos para EFD-Contribuições.",
    ):
        self.message = message
        self.errors = errors
        super().__init__(f"{message} ({len(errors)} erro(s))")

    def to_detail(self) -> dict[str, Any]:
        return {"message": self.message, "errors": self.errors}


def sanitize_text(value: Optional[str], max_len: Optional[int] = None) -> str:
    if value is None:
        return ""
    cleaned = str(value).replace("\r", " ").replace("\n", " ").replace("\t", " ").replace("|", "-")
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if max_len is not None:
        return cleaned[:max_len]
    return cleaned


_sanitize_text = sanitize_text


def parse_non_negative_decimal(value: Any) -> Optional[Decimal]:
    """Parse a finite, non-negative Decimal; returns None on bool/NaN/Inf/negative/invalid strings."""
    if value is None or isinstance(value, bool):
        return None
    try:
        dec = Decimal(str(value).strip())
    except (InvalidOperation, ValueError, TypeError):
        return None
    if not dec.is_finite() or dec < Decimal("0"):
        return None
    return dec


_parse_non_negative_decimal = parse_non_negative_decimal


def validate_tenant_h2_scope(
    tax_regime: Any,
    ind_ativ: Any = None,
    cprb_enabled: Any = False,
    is_financial_institution: Any = False,
) -> list[dict[str, str]]:
    """Enforce H2 scope: Lucro Presumido service provider only; reject CPRB and financial institutions."""
    errors: list[dict[str, str]] = []

    regime = sanitize_text(tax_regime).upper()
    if not regime:
        errors.append({"field": "tax_regime", "reason": "Regime tributário é obrigatório (LUCRO_PRESUMIDO)."})
    elif "CPRB" in regime:
        errors.append(
            {
                "field": "tax_regime",
                "reason": (
                    f"Regime tributário {regime!r} com CPRB (Bloco P / 0145) não é suportado; "
                    f"apenas {SUPPORTED_TAX_REGIME} é suportado."
                ),
            }
        )
    elif any(token in regime for token in ("FINANC", "BANCO", "SEGUR", "BLOCO_I", "BLOCO I")):
        errors.append(
            {
                "field": "tax_regime",
                "reason": (
                    f"Regime/atividade de instituição financeira {regime!r} (Bloco I) não é suportado; "
                    f"apenas {SUPPORTED_TAX_REGIME} é suportado."
                ),
            }
        )
    elif regime != SUPPORTED_TAX_REGIME:
        errors.append(
            {
                "field": "tax_regime",
                "reason": f"Regime tributário {regime!r} não suportado; apenas {SUPPORTED_TAX_REGIME} é suportado.",
            }
        )

    if ind_ativ is not None and str(ind_ativ).strip() != "":
        ativ = str(ind_ativ).strip()
        if ativ == "3":
            errors.append(
                {
                    "field": "ind_ativ",
                    "reason": "Atividade de instituição financeira ou equiparada (IND_ATIV=3 / Bloco I) não é suportada.",
                }
            )
        elif ativ != SUPPORTED_IND_ATIV:
            errors.append(
                {
                    "field": "ind_ativ",
                    "reason": (
                        f"Indicador de atividade IND_ATIV={ativ!r} não suportado; "
                        f"apenas IND_ATIV={SUPPORTED_IND_ATIV} (Prestador de serviços) é suportado."
                    ),
                }
            )

    if bool(cprb_enabled):
        errors.append(
            {
                "field": "cprb_enabled",
                "reason": "Apuração de CPRB (Bloco P / Registro 0145) não é suportada.",
            }
        )

    if bool(is_financial_institution):
        errors.append(
            {
                "field": "is_financial_institution",
                "reason": "Atividade de instituição financeira ou equiparada (Bloco I) não é suportada.",
            }
        )

    return errors


def validate_b2b_participant_fields(
    *,
    recipient_cnpj: Any,
    recipient_name: Any,
    recipient_cod_pais: Any,
    recipient_cod_mun: Any,
    recipient_address: Any,
    field_prefix: str = "",
) -> tuple[Optional[dict[str, str]], list[dict[str, str]]]:
    """
    Validate real B2B participant data for 0150/A100 without fabricating missing names, addresses, or IDs.
    Returns (None, []) when all participant fields are absent (non-B2B), or (participant_dict, errors) for B2B.
    Enforces EFD-Contribuições 0150 Brazil COD_PAIS (01058) / CNPJ consistency and rejects orphaned fields.
    """
    raw_cnpj = sanitize_text(recipient_cnpj)
    raw_name = sanitize_text(recipient_name, 100)
    raw_cod_pais = sanitize_text(recipient_cod_pais)
    raw_cod_mun = sanitize_text(recipient_cod_mun)
    raw_address = sanitize_text(recipient_address, 60)

    if not raw_cnpj:
        orphaned = [
            name
            for name, val in (
                ("recipient_name", raw_name),
                ("recipient_cod_pais", raw_cod_pais),
                ("recipient_cod_mun", raw_cod_mun),
                ("recipient_address", raw_address),
            )
            if val
        ]
        if orphaned:
            return (
                None,
                [
                    {
                        "field": f"{field_prefix}recipient_cnpj",
                        "reason": (
                            "CNPJ do tomador B2B (recipient_cnpj) é obrigatório quando dados de participante "
                            f"(0150) são informados ({', '.join(orphaned)})."
                        ),
                    }
                ],
            )
        return None, []

    errors: list[dict[str, str]] = []
    cnpj = ""
    try:
        cnpj = normalize_and_validate_cnpj(raw_cnpj)
    except ValueError as exc:
        errors.append({"field": f"{field_prefix}recipient_cnpj", "reason": str(exc)})

    name = raw_name
    if not name:
        errors.append(
            {
                "field": f"{field_prefix}recipient_name",
                "reason": "Razão social/nome real do tomador B2B (0150.NOME) é obrigatória.",
            }
        )

    cod_pais = raw_cod_pais
    if not re.fullmatch(r"\d{5}", cod_pais):
        errors.append(
            {
                "field": f"{field_prefix}recipient_cod_pais",
                "reason": "Código do país real do tomador B2B (0150.COD_PAIS, 5 dígitos, ex: 01058) é obrigatório.",
            }
        )
    elif cod_pais != BRAZIL_BACEN_COD_PAIS:
        errors.append(
            {
                "field": f"{field_prefix}recipient_cod_pais",
                "reason": (
                    f"Para participante B2B com CNPJ (0150), COD_PAIS deve ser {BRAZIL_BACEN_COD_PAIS} (Brasil); "
                    "participantes domiciliados no exterior não podem informar CNPJ."
                ),
            }
        )

    cod_mun = raw_cod_mun
    if not re.fullmatch(r"\d{7}", cod_mun):
        errors.append(
            {
                "field": f"{field_prefix}recipient_cod_mun",
                "reason": "Código IBGE do município do tomador B2B (0150.COD_MUN, 7 dígitos) é obrigatório.",
            }
        )

    address = raw_address
    if not address:
        errors.append(
            {
                "field": f"{field_prefix}recipient_address",
                "reason": "Endereço/logradouro real do tomador B2B (0150.END) é obrigatório.",
            }
        )

    if errors:
        return None, errors

    return (
        {
            "cod_part": cnpj,
            "name": name,
            "cod_pais": cod_pais,
            "cnpj": cnpj,
            "cod_mun": cod_mun,
            "address": address,
        },
        [],
    )


def _quantize_money(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _quantize_rate(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)


def _fmt_money(value: Optional[Decimal]) -> str:
    if value is None:
        return ""
    quantized = _quantize_money(value)
    return f"{quantized:.2f}".replace(".", ",")


def _fmt_rate(value: Optional[Decimal]) -> str:
    if value is None:
        return ""
    quantized = _quantize_rate(value)
    return f"{quantized:.4f}".replace(".", ",")


def _consolidate_bloco_m(prepared_invoices: list[dict[str, Any]]) -> dict[str, Any]:
    """
    Consolidate Bloco M (M210/M610, M200/M600, M400/M410, M800/M810) using exact Decimal arithmetic.

    Per EFD-Contribuições Guia Prático v1.35:
    - M210/M610 VL_BC_CONT / VL_BC_CONT_AJUS sum exact 2-decimal document bases per (COD_CONT, ALIQ).
    - M210/M610 VL_CONT_APUR / VL_CONT_PER are calculated directly from the consolidated base and rate
      with explicit ROUND_HALF_UP to 2 decimals (never summing per-invoice rounded floats).
    - M200/M600 totals are the exact Decimal sum of the consolidated M210/M610 VL_CONT_PER lines.
    """
    pis_m210: dict[tuple[str, Decimal], dict[str, Decimal]] = {}
    cofins_m610: dict[tuple[str, Decimal], dict[str, Decimal]] = {}
    pis_m400: dict[str, dict[str, Decimal]] = {}
    cofins_m800: dict[str, dict[str, Decimal]] = {}

    for inv in prepared_invoices:
        total_val = inv["total_value"]
        if inv["cst_pis"] in TAXED_CST_TO_COD_CONT and inv["bc_pis"] is not None and inv["aliq_pis"] is not None:
            cod_cont = TAXED_CST_TO_COD_CONT[inv["cst_pis"]]
            key = (cod_cont, inv["aliq_pis"])
            bucket = pis_m210.setdefault(key, {"rec_brt": Decimal("0.00"), "bc": Decimal("0.00"), "cont": Decimal("0.00")})
            if total_val is not None:
                bucket["rec_brt"] += total_val
            bucket["bc"] += inv["bc_pis"]
        elif inv["cst_pis"] in NON_TAXED_M400_CSTS and total_val is not None:
            by_nat = pis_m400.setdefault(inv["cst_pis"], {})
            by_nat[inv["nat_rec"]] = by_nat.get(inv["nat_rec"], Decimal("0.00")) + total_val

        if inv["cst_cofins"] in TAXED_CST_TO_COD_CONT and inv["bc_cofins"] is not None and inv["aliq_cofins"] is not None:
            cod_cont = TAXED_CST_TO_COD_CONT[inv["cst_cofins"]]
            key = (cod_cont, inv["aliq_cofins"])
            bucket = cofins_m610.setdefault(
                key, {"rec_brt": Decimal("0.00"), "bc": Decimal("0.00"), "cont": Decimal("0.00")}
            )
            if total_val is not None:
                bucket["rec_brt"] += total_val
            bucket["bc"] += inv["bc_cofins"]
        elif inv["cst_cofins"] in NON_TAXED_M400_CSTS and total_val is not None:
            by_nat = cofins_m800.setdefault(inv["cst_cofins"], {})
            by_nat[inv["nat_rec"]] = by_nat.get(inv["nat_rec"], Decimal("0.00")) + total_val

    for (_cod_cont, aliq), bucket in pis_m210.items():
        bucket["rec_brt"] = _quantize_money(bucket["rec_brt"])
        bucket["bc"] = _quantize_money(bucket["bc"])
        bucket["cont"] = _quantize_money(bucket["bc"] * aliq / Decimal("100"))

    for (_cod_cont, aliq), bucket in cofins_m610.items():
        bucket["rec_brt"] = _quantize_money(bucket["rec_brt"])
        bucket["bc"] = _quantize_money(bucket["bc"])
        bucket["cont"] = _quantize_money(bucket["bc"] * aliq / Decimal("100"))

    tot_pis = sum((b["cont"] for b in pis_m210.values()), Decimal("0.00"))
    tot_cofins = sum((b["cont"] for b in cofins_m610.values()), Decimal("0.00"))
    return {
        "pis_m210": pis_m210,
        "cofins_m610": cofins_m610,
        "pis_m400": pis_m400,
        "cofins_m800": cofins_m800,
        "tot_pis": tot_pis,
        "tot_cofins": tot_cofins,
    }


class SpedGenerator:
    def __init__(
        self,
        tenant: Any,
        reference_month: str,
        invoices: list[Any],
        item_descriptions: Optional[dict[str, str]] = None,
    ):
        self.tenant = tenant
        self.reference_month = reference_month
        self.invoices = list(invoices or [])
        self.item_descriptions = item_descriptions or {}
        self.lines: list[str] = []
        self.record_counts: dict[str, int] = {}
        self.record_order: list[str] = []

    def add_line(self, register_type: str, fields: list[Any]) -> None:
        sanitized = [_sanitize_text(f) if isinstance(f, str) else ("" if f is None else str(f)) for f in fields]
        line = f"|{register_type}|" + "|".join(sanitized) + "|"
        self.lines.append(line)
        if register_type not in self.record_counts:
            self.record_order.append(register_type)
        self.record_counts[register_type] = self.record_counts.get(register_type, 0) + 1

    def _validate_and_prepare(self) -> tuple[int, int, dict[str, str], list[dict[str, Any]]]:
        errors: list[dict[str, str]] = []

        # 1. Reference month & NT RFB 13/2026 horizon gate (<= 2026-12)
        year, month = 0, 0
        try:
            year, month = parse_reference_month(self.reference_month)
            if year > SPED_MAX_YEAR:
                errors.append(
                    {
                        "field": "reference_month",
                        "reason": (
                            f"Exportação EFD-Contribuições suportada apenas até {SPED_MAX_YEAR}-12 "
                            "(períodos a partir de 2027-01 bloqueados conforme NT RFB 13/2026)."
                        ),
                    }
                )
        except ValueError as exc:
            errors.append({"field": "reference_month", "reason": str(exc)})

        # 2. Validate Tenant & Accountant metadata
        t = self.tenant
        if t is None or isinstance(t, int):
            errors.append({"field": "tenant", "reason": "Registro completo do tenant é obrigatório."})
            raise SpedValidationError(errors)

        tenant_name = _sanitize_text(getattr(t, "name", None), 100)
        if not tenant_name:
            errors.append({"field": "name", "reason": "Razão social da empresa é obrigatória."})

        tenant_cnpj = ""
        raw_cnpj = getattr(t, "cnpj", None)
        try:
            tenant_cnpj = normalize_and_validate_cnpj(raw_cnpj or "")
        except ValueError as exc:
            errors.append({"field": "cnpj", "reason": str(exc)})

        uf = _sanitize_text(getattr(t, "uf", None), 2).upper()
        if uf not in VALID_BRAZILIAN_UFS:
            errors.append({"field": "uf", "reason": "UF válida (2 letras) é obrigatória."})

        cod_mun = re.sub(r"\D", "", getattr(t, "cod_mun", None) or "")
        if len(cod_mun) != 7:
            errors.append({"field": "cod_mun", "reason": "Código IBGE do município (7 dígitos) é obrigatório."})

        errors.extend(
            validate_tenant_h2_scope(
                tax_regime=getattr(t, "tax_regime", None),
                ind_ativ=getattr(t, "ind_ativ", None),
                cprb_enabled=(
                    getattr(t, "cprb_enabled", False)
                    or getattr(t, "has_cprb", False)
                    or getattr(t, "applies_cprb", False)
                ),
                is_financial_institution=getattr(t, "is_financial_institution", False),
            )
        )

        acc_name = _sanitize_text(getattr(t, "accountant_name", None), 100)
        if not acc_name:
            errors.append({"field": "accountant_name", "reason": "Nome do contabilista (0100) é obrigatório."})

        acc_cpf = ""
        try:
            acc_cpf = normalize_and_validate_cpf(getattr(t, "accountant_cpf", None) or "")
        except ValueError as exc:
            errors.append({"field": "accountant_cpf", "reason": str(exc)})

        acc_crc = _sanitize_text(getattr(t, "accountant_crc", None), 15)
        if not acc_crc:
            errors.append(
                {"field": "accountant_crc", "reason": "Número de registro CRC do contabilista (0100) é obrigatório."}
            )

        acc_cnpj = ""
        raw_acc_cnpj = getattr(t, "accountant_cnpj", None)
        if raw_acc_cnpj and str(raw_acc_cnpj).strip():
            try:
                acc_cnpj = normalize_and_validate_cnpj(str(raw_acc_cnpj))
            except ValueError as exc:
                errors.append({"field": "accountant_cnpj", "reason": str(exc)})

        acc_cod_mun = ""
        raw_acc_mun = getattr(t, "accountant_cod_mun", None)
        if raw_acc_mun and str(raw_acc_mun).strip():
            acc_cod_mun = re.sub(r"\D", "", str(raw_acc_mun))
            if len(acc_cod_mun) != 7:
                errors.append({"field": "accountant_cod_mun", "reason": "Código IBGE do contabilista deve ter 7 dígitos."})

        pis_darf_cod_rec = ""
        raw_pis_darf = getattr(t, "pis_darf_cod_rec", None)
        if raw_pis_darf is not None and str(raw_pis_darf).strip():
            pis_darf_cod_rec = re.sub(r"\D", "", str(raw_pis_darf))
            if len(pis_darf_cod_rec) != 6:
                errors.append(
                    {"field": "pis_darf_cod_rec", "reason": "Código de receita DARF PIS (M205) deve ter 6 dígitos."}
                )

        cofins_darf_cod_rec = ""
        raw_cofins_darf = getattr(t, "cofins_darf_cod_rec", None)
        if raw_cofins_darf is not None and str(raw_cofins_darf).strip():
            cofins_darf_cod_rec = re.sub(r"\D", "", str(raw_cofins_darf))
            if len(cofins_darf_cod_rec) != 6:
                errors.append(
                    {
                        "field": "cofins_darf_cod_rec",
                        "reason": "Código de receita DARF COFINS (M605) deve ter 6 dígitos.",
                    }
                )

        acc_phone = re.sub(r"\D", "", getattr(t, "accountant_phone", None) or "")[:11]
        raw_acc_email = _sanitize_text(getattr(t, "accountant_email", None))
        if len(raw_acc_email) > 50:
            errors.append(
                {
                    "field": "accountant_email",
                    "reason": "E-mail do contabilista (0100) deve ter no máximo 50 caracteres.",
                }
            )
            acc_email = ""
        else:
            acc_email = raw_acc_email
        ie = _sanitize_text(getattr(t, "inscricao_estadual", None), 20)
        im = _sanitize_text(getattr(t, "inscricao_municipal", None), 20)
        suframa = _sanitize_text(getattr(t, "suframa", None), 9)

        # 3. Filter & validate eligible invoices (D6: exclude simulated; verify tenant, period & numeric finiteness)
        tenant_id = getattr(t, "id", None)
        prepared_invoices: list[dict[str, Any]] = []
        participants_by_code: dict[str, dict[str, str]] = {}

        for inv in self.invoices:
            inv_id = getattr(inv, "id", "?")
            inv_tenant_id = getattr(inv, "tenant_id", None)
            if tenant_id is not None and inv_tenant_id is not None and inv_tenant_id != tenant_id:
                errors.append(
                    {
                        "field": f"invoices[{inv_id}].tenant_id",
                        "reason": "Nota fiscal pertence a outro tenant.",
                    }
                )
                continue

            status_val = (getattr(inv, "status", None) or "").strip().upper()
            is_sim = bool(getattr(inv, "is_simulated", False)) or status_val == "SIMULADA"
            if is_sim:
                continue
            if status_val not in ELIGIBLE_INVOICE_STATUSES:
                continue

            inv_number = _sanitize_text(getattr(inv, "invoice_number", None), 60)
            if not inv_number:
                errors.append({"field": f"invoices[{inv_id}].invoice_number", "reason": "Número da nota é obrigatório."})

            issue_date = getattr(inv, "issue_date", None)
            if not isinstance(issue_date, datetime):
                errors.append(
                    {"field": f"invoices[{inv_id}].issue_date", "reason": "Data de emissão explícita é obrigatória."}
                )
            elif year > 0 and month > 0 and (issue_date.year != year or issue_date.month != month):
                errors.append(
                    {
                        "field": f"invoices[{inv_id}].issue_date",
                        "reason": (
                            f"Data de emissão ({issue_date.strftime('%Y-%m-%d')}) fora da competência "
                            f"solicitada ({year:04d}-{month:02d})."
                        ),
                    }
                )

            raw_total = getattr(inv, "total_value", None)
            total_dec = _parse_non_negative_decimal(raw_total)
            total_money_dec: Optional[Decimal] = None
            if total_dec is None:
                errors.append(
                    {
                        "field": f"invoices[{inv_id}].total_value",
                        "reason": "Valor total explícito, finito e não negativo (>= 0) é obrigatório.",
                    }
                )
            else:
                total_money_dec = _quantize_money(total_dec)

            cod_item = _sanitize_text(getattr(inv, "cod_item", None), 60)
            if not cod_item:
                errors.append(
                    {
                        "field": f"invoices[{inv_id}].cod_item",
                        "reason": "COD_ITEM explícito (Registro 0200/A170) é obrigatório.",
                    }
                )

            cst_pis = _sanitize_text(getattr(inv, "cst_pis", None), 2)
            if cst_pis not in VALID_REVENUE_CSTS:
                errors.append(
                    {
                        "field": f"invoices[{inv_id}].cst_pis",
                        "reason": (
                            f"CST_PIS {cst_pis!r} inválido ou não suportado no Lucro Presumido "
                            "(suportados: 01, 02, 04, 06, 07, 08, 09, 49)."
                        ),
                    }
                )

            cst_cofins = _sanitize_text(getattr(inv, "cst_cofins", None), 2)
            if cst_cofins not in VALID_REVENUE_CSTS:
                errors.append(
                    {
                        "field": f"invoices[{inv_id}].cst_cofins",
                        "reason": (
                            f"CST_COFINS {cst_cofins!r} inválido ou não suportado no Lucro Presumido "
                            "(suportados: 01, 02, 04, 06, 07, 08, 09, 49)."
                        ),
                    }
                )

            nat_rec = re.sub(r"\D", "", getattr(inv, "nat_rec", None) or "")
            needs_nat_rec = cst_pis in NON_TAXED_M400_CSTS or cst_cofins in NON_TAXED_M400_CSTS
            if needs_nat_rec and len(nat_rec) != 3:
                errors.append(
                    {
                        "field": f"invoices[{inv_id}].nat_rec",
                        "reason": (
                            "NAT_REC explícito (3 dígitos das Tabelas 4.3.10 a 4.3.16) é obrigatório "
                            "para emissão de M400/M410 e M800/M810 quando CST está em 04/06/07/08/09."
                        ),
                    }
                )

            # Validate optional numeric fields for finiteness & non-negativity across ALL CSTs (including non-taxed)
            raw_bc_pis = getattr(inv, "vl_bc_pis", None)
            parsed_bc_pis: Optional[Decimal] = None
            if raw_bc_pis is not None:
                parsed_bc_pis = _parse_non_negative_decimal(raw_bc_pis)
                if parsed_bc_pis is None:
                    errors.append(
                        {
                            "field": f"invoices[{inv_id}].vl_bc_pis",
                            "reason": "vl_bc_pis deve ser um número finito e não negativo (>= 0).",
                        }
                    )

            raw_bc_cofins = getattr(inv, "vl_bc_cofins", None)
            parsed_bc_cofins: Optional[Decimal] = None
            if raw_bc_cofins is not None:
                parsed_bc_cofins = _parse_non_negative_decimal(raw_bc_cofins)
                if parsed_bc_cofins is None:
                    errors.append(
                        {
                            "field": f"invoices[{inv_id}].vl_bc_cofins",
                            "reason": "vl_bc_cofins deve ser um número finito e não negativo (>= 0).",
                        }
                    )

            raw_iss = getattr(inv, "vl_iss", None)
            vl_iss_dec: Optional[Decimal] = None
            if raw_iss is not None:
                vl_iss_dec = _parse_non_negative_decimal(raw_iss)
                if vl_iss_dec is None:
                    errors.append(
                        {
                            "field": f"invoices[{inv_id}].vl_iss",
                            "reason": "vl_iss deve ser um número finito e não negativo (>= 0).",
                        }
                    )
                else:
                    vl_iss_dec = _quantize_money(vl_iss_dec)

            raw_aliq_pis = getattr(inv, "aliq_pis", None)
            parsed_aliq_pis: Optional[Decimal] = None
            if raw_aliq_pis is not None:
                parsed_aliq_pis = _parse_non_negative_decimal(raw_aliq_pis)
                if parsed_aliq_pis is None:
                    errors.append(
                        {
                            "field": f"invoices[{inv_id}].aliq_pis",
                            "reason": "aliq_pis deve ser um número finito e não negativo (>= 0).",
                        }
                    )

            raw_aliq_cofins = getattr(inv, "aliq_cofins", None)
            parsed_aliq_cofins: Optional[Decimal] = None
            if raw_aliq_cofins is not None:
                parsed_aliq_cofins = _parse_non_negative_decimal(raw_aliq_cofins)
                if parsed_aliq_cofins is None:
                    errors.append(
                        {
                            "field": f"invoices[{inv_id}].aliq_cofins",
                            "reason": "aliq_cofins deve ser um número finito e não negativo (>= 0).",
                        }
                    )

            aliq_pis_dec: Optional[Decimal] = None
            bc_pis_dec: Optional[Decimal] = None
            vl_pis_dec: Optional[Decimal] = None
            if cst_pis in TAXED_CST_TO_COD_CONT:
                if raw_aliq_pis is None:
                    errors.append(
                        {
                            "field": f"invoices[{inv_id}].aliq_pis",
                            "reason": f"ALIQ_PIS explícita, finita e não negativa é obrigatória para CST_PIS={cst_pis}.",
                        }
                    )
                elif parsed_aliq_pis is not None:
                    aliq_pis_dec = _quantize_rate(parsed_aliq_pis)
                    bc_pis_raw = parsed_bc_pis if raw_bc_pis is not None else total_dec
                    if bc_pis_raw is not None:
                        bc_pis_dec = _quantize_money(bc_pis_raw)
                        vl_pis_dec = _quantize_money(bc_pis_dec * aliq_pis_dec / Decimal("100"))

            aliq_cofins_dec: Optional[Decimal] = None
            bc_cofins_dec: Optional[Decimal] = None
            vl_cofins_dec: Optional[Decimal] = None
            if cst_cofins in TAXED_CST_TO_COD_CONT:
                if raw_aliq_cofins is None:
                    errors.append(
                        {
                            "field": f"invoices[{inv_id}].aliq_cofins",
                            "reason": (
                                f"ALIQ_COFINS explícita, finita e não negativa é obrigatória para CST_COFINS={cst_cofins}."
                            ),
                        }
                    )
                elif parsed_aliq_cofins is not None:
                    aliq_cofins_dec = _quantize_rate(parsed_aliq_cofins)
                    bc_cofins_raw = parsed_bc_cofins if raw_bc_cofins is not None else total_dec
                    if bc_cofins_raw is not None:
                        bc_cofins_dec = _quantize_money(bc_cofins_raw)
                        vl_cofins_dec = _quantize_money(bc_cofins_dec * aliq_cofins_dec / Decimal("100"))

            cod_lst = _sanitize_text(getattr(inv, "cod_lst", None), 5)
            description = _sanitize_text(getattr(inv, "description", None), 255)

            participant, participant_errors = validate_b2b_participant_fields(
                recipient_cnpj=getattr(inv, "recipient_cnpj", None),
                recipient_name=getattr(inv, "recipient_name", None),
                recipient_cod_pais=getattr(inv, "recipient_cod_pais", None),
                recipient_cod_mun=getattr(inv, "recipient_cod_mun", None),
                recipient_address=getattr(inv, "recipient_address", None),
                field_prefix=f"invoices[{inv_id}].",
            )
            errors.extend(participant_errors)

            cod_part = ""
            if participant is not None:
                cod_part = participant["cod_part"]
                existing_part = participants_by_code.get(cod_part)
                if existing_part is not None and existing_part != participant:
                    errors.append(
                        {
                            "field": f"invoices[{inv_id}].recipient_cnpj",
                            "reason": (
                                f"Dados divergentes para o mesmo participante B2B (CNPJ {cod_part}) no período."
                            ),
                        }
                    )
                else:
                    participants_by_code[cod_part] = participant

            prepared_invoices.append(
                {
                    "id": inv_id if isinstance(inv_id, int) else 0,
                    "invoice_number": inv_number,
                    "issue_date": issue_date,
                    "total_value": total_money_dec,
                    "description": description,
                    "cod_part": cod_part,
                    "cst_pis": cst_pis,
                    "bc_pis": bc_pis_dec,
                    "aliq_pis": aliq_pis_dec,
                    "vl_pis": vl_pis_dec,
                    "cst_cofins": cst_cofins,
                    "bc_cofins": bc_cofins_dec,
                    "aliq_cofins": aliq_cofins_dec,
                    "vl_cofins": vl_cofins_dec,
                    "vl_iss": vl_iss_dec,
                    "cod_item": cod_item,
                    "cod_lst": cod_lst,
                    "nat_rec": nat_rec,
                }
            )

        # 4. Consolidate Bloco M from bases & rates and require DARF codes whenever VL_CONT_CUM_REC > 0
        bloco_m = _consolidate_bloco_m(prepared_invoices)
        total_pis_payable = bloco_m["tot_pis"]
        total_cofins_payable = bloco_m["tot_cofins"]

        if total_pis_payable > Decimal("0.00") and len(pis_darf_cod_rec) != 6:
            if not any(e["field"] == "pis_darf_cod_rec" for e in errors):
                errors.append(
                    {
                        "field": "pis_darf_cod_rec",
                        "reason": (
                            "Código de receita DARF/DCTF (6 dígitos, Tabela 4.4.1) é obrigatório para o "
                            "Registro M205 quando M200.VL_CONT_CUM_REC > 0."
                        ),
                    }
                )
        if total_cofins_payable > Decimal("0.00") and len(cofins_darf_cod_rec) != 6:
            if not any(e["field"] == "cofins_darf_cod_rec" for e in errors):
                errors.append(
                    {
                        "field": "cofins_darf_cod_rec",
                        "reason": (
                            "Código de receita DARF/DCTF (6 dígitos, Tabela 4.4.2) é obrigatório para o "
                            "Registro M605 quando M600.VL_CONT_CUM_REC > 0."
                        ),
                    }
                )

        if errors:
            raise SpedValidationError(errors)

        prepared_invoices.sort(key=lambda item: (item["issue_date"], item["id"]))
        tenant_ctx = {
            "name": tenant_name,
            "cnpj": tenant_cnpj,
            "uf": uf,
            "cod_mun": cod_mun,
            "ie": ie,
            "im": im,
            "suframa": suframa,
            "acc_name": acc_name,
            "acc_cpf": acc_cpf,
            "acc_crc": acc_crc,
            "acc_cnpj": acc_cnpj,
            "acc_phone": acc_phone,
            "acc_email": acc_email,
            "acc_cod_mun": acc_cod_mun,
            "pis_darf_cod_rec": pis_darf_cod_rec,
            "cofins_darf_cod_rec": cofins_darf_cod_rec,
            "participants": [participants_by_code[k] for k in sorted(participants_by_code.keys())],
            "bloco_m": bloco_m,
        }
        return year, month, tenant_ctx, prepared_invoices

    def generate(self) -> str:
        self.lines = []
        self.record_counts = {}
        self.record_order = []

        year, month, t, invoices = self._validate_and_prepare()
        last_day = calendar.monthrange(year, month)[1]
        dt_ini = f"01{month:02d}{year:04d}"
        dt_fin = f"{last_day:02d}{month:02d}{year:04d}"

        has_diff_rate = any(inv["cst_pis"] == "02" or inv["cst_cofins"] == "02" for inv in invoices)
        cod_tipo_cont = "2" if has_diff_rate else "1"

        # --- BLOCO 0: Abertura, Identificação e Referências ---
        b0_start = len(self.lines)
        self.add_line(
            "0000",
            [
                COD_VER_EFD_CONTRIBUICOES,
                "0",
                "",
                "",
                dt_ini,
                dt_fin,
                t["name"],
                t["cnpj"],
                t["uf"],
                t["cod_mun"],
                t["suframa"],
                "00",
                "1",
            ],
        )
        self.add_line("0001", ["0"])
        self.add_line(
            "0100",
            [
                t["acc_name"],
                t["acc_cpf"],
                t["acc_crc"],
                t["acc_cnpj"],
                "",
                "",
                "",
                "",
                "",
                t["acc_phone"],
                "",
                t["acc_email"],
                t["acc_cod_mun"],
            ],
        )
        self.add_line("0110", ["2", "", cod_tipo_cont, "9"])
        self.add_line(
            "0140",
            ["MATRIZ", t["name"], t["cnpj"], t["uf"], t["ie"], t["cod_mun"], t["im"], t["suframa"]],
        )
        for p in t["participants"]:
            self.add_line(
                "0150",
                [
                    p["cod_part"],
                    p["name"],
                    p["cod_pais"],
                    p["cnpj"],
                    "",
                    "",
                    p["cod_mun"],
                    "",
                    p["address"],
                    "",
                    "",
                    "",
                ],
            )
        seen_items: dict[str, tuple[str, str]] = {}
        for inv in invoices:
            code = inv["cod_item"]
            if code not in seen_items:
                descr = self.item_descriptions.get(code) or inv["description"] or "SERVICO PRESTADO"
                seen_items[code] = (_sanitize_text(descr, 255), inv["cod_lst"])
        for code, (descr, cod_lst) in seen_items.items():
            self.add_line("0200", [code, descr, "", "", "", "09", "", "", "", cod_lst, ""])

        b0_count = (len(self.lines) - b0_start) + 1
        self.add_line("0990", [b0_count])

        # --- BLOCO A: Documentos Fiscais - Serviços (ISS) ---
        ba_start = len(self.lines)
        bloco_m = t["bloco_m"]
        pis_m210 = bloco_m["pis_m210"]
        cofins_m610 = bloco_m["cofins_m610"]
        pis_m400 = bloco_m["pis_m400"]
        cofins_m800 = bloco_m["cofins_m800"]

        if not invoices:
            self.add_line("A001", ["1"])
        else:
            self.add_line("A001", ["0"])
            self.add_line("A010", [t["cnpj"]])
            for inv in invoices:
                dt_doc = inv["issue_date"].strftime("%d%m%Y")
                vl_doc = _fmt_money(inv["total_value"])
                vl_bc_pis = _fmt_money(inv["bc_pis"])
                vl_pis = _fmt_money(inv["vl_pis"])
                aliq_pis = _fmt_rate(inv["aliq_pis"])
                vl_bc_cofins = _fmt_money(inv["bc_cofins"])
                vl_cofins = _fmt_money(inv["vl_cofins"])
                aliq_cofins = _fmt_rate(inv["aliq_cofins"])
                vl_iss = _fmt_money(inv["vl_iss"])

                self.add_line(
                    "A100",
                    [
                        "1",
                        "0",
                        inv["cod_part"],
                        "00",
                        "",
                        "",
                        inv["invoice_number"],
                        "",
                        dt_doc,
                        dt_doc,
                        vl_doc,
                        "9",
                        "",
                        vl_bc_pis,
                        vl_pis,
                        vl_bc_cofins,
                        vl_cofins,
                        "",
                        "",
                        vl_iss,
                    ],
                )
                self.add_line(
                    "A170",
                    [
                        "1",
                        inv["cod_item"],
                        inv["description"],
                        vl_doc,
                        "",
                        "",
                        "",
                        inv["cst_pis"],
                        vl_bc_pis,
                        aliq_pis,
                        vl_pis,
                        inv["cst_cofins"],
                        vl_bc_cofins,
                        aliq_cofins,
                        vl_cofins,
                        "",
                        "",
                    ],
                )

        ba_count = (len(self.lines) - ba_start) + 1
        self.add_line("A990", [ba_count])

        # --- BLOCOS C, D, F (Sem movimento) ---
        # Blocos I (instituições financeiras) e P (CPRB) são omitidos quando não aplicáveis.
        self.add_line("C001", ["1"])
        self.add_line("C990", ["2"])
        self.add_line("D001", ["1"])
        self.add_line("D990", ["2"])
        self.add_line("F001", ["1"])
        self.add_line("F990", ["2"])

        # --- BLOCO M: Apuração Consolidada PIS/COFINS (Guia Prático v1.35 / COD_VER=006) ---
        bm_start = len(self.lines)
        has_bloco_m = bool(pis_m210 or cofins_m610 or pis_m400 or cofins_m800)
        if not has_bloco_m:
            self.add_line("M001", ["1"])
        else:
            self.add_line("M001", ["0"])

            if pis_m210:
                tot_pis = bloco_m["tot_pis"]
                tot_pis_str = _fmt_money(tot_pis)
                self.add_line(
                    "M200",
                    ["0,00", "0,00", "0,00", "0,00", "0,00", "0,00", "0,00", tot_pis_str, "0,00", "0,00", tot_pis_str, tot_pis_str],
                )
                if tot_pis > Decimal("0.00"):
                    # M205 (4 fields): REG | NUM_CAMPO (12 = VL_CONT_CUM_REC) | COD_REC | VL_DEBITO
                    self.add_line("M205", ["12", t["pis_darf_cod_rec"], tot_pis_str])
                for (cod_cont, aliq), b in sorted(pis_m210.items(), key=lambda kv: (kv[0][0], kv[0][1])):
                    self.add_line(
                        "M210",
                        [
                            cod_cont,
                            _fmt_money(b["rec_brt"]),
                            _fmt_money(b["bc"]),
                            "0,00",
                            "0,00",
                            _fmt_money(b["bc"]),
                            _fmt_rate(aliq),
                            "",
                            "",
                            _fmt_money(b["cont"]),
                            "0,00",
                            "0,00",
                            "0,00",
                            "0,00",
                            _fmt_money(b["cont"]),
                        ],
                    )

            for cst, by_nat in sorted(pis_m400.items()):
                tot_cst = sum(by_nat.values(), Decimal("0.00"))
                self.add_line("M400", [cst, _fmt_money(tot_cst), "", ""])
                for nat_rec, val in sorted(by_nat.items()):
                    self.add_line("M410", [nat_rec, _fmt_money(val), "", ""])

            if cofins_m610:
                tot_cofins = bloco_m["tot_cofins"]
                tot_cofins_str = _fmt_money(tot_cofins)
                self.add_line(
                    "M600",
                    ["0,00", "0,00", "0,00", "0,00", "0,00", "0,00", "0,00", tot_cofins_str, "0,00", "0,00", tot_cofins_str, tot_cofins_str],
                )
                if tot_cofins > Decimal("0.00"):
                    # M605 (4 fields): REG | NUM_CAMPO (12 = VL_CONT_CUM_REC) | COD_REC | VL_DEBITO
                    self.add_line("M605", ["12", t["cofins_darf_cod_rec"], tot_cofins_str])
                for (cod_cont, aliq), b in sorted(cofins_m610.items(), key=lambda kv: (kv[0][0], kv[0][1])):
                    self.add_line(
                        "M610",
                        [
                            cod_cont,
                            _fmt_money(b["rec_brt"]),
                            _fmt_money(b["bc"]),
                            "0,00",
                            "0,00",
                            _fmt_money(b["bc"]),
                            _fmt_rate(aliq),
                            "",
                            "",
                            _fmt_money(b["cont"]),
                            "0,00",
                            "0,00",
                            "0,00",
                            "0,00",
                            _fmt_money(b["cont"]),
                        ],
                    )

            for cst, by_nat in sorted(cofins_m800.items()):
                tot_cst = sum(by_nat.values(), Decimal("0.00"))
                self.add_line("M800", [cst, _fmt_money(tot_cst), "", ""])
                for nat_rec, val in sorted(by_nat.items()):
                    self.add_line("M810", [nat_rec, _fmt_money(val), "", ""])

        bm_count = (len(self.lines) - bm_start) + 1
        self.add_line("M990", [bm_count])

        # --- BLOCO 1 (Sem movimento) ---
        self.add_line("1001", ["1"])
        self.add_line("1990", ["2"])

        # --- BLOCO 9: Controle e Encerramento do Arquivo Digital ---
        b9_start = len(self.lines)
        self.add_line("9001", ["0"])

        existing_regs = list(self.record_order)
        total_9900_lines = len(existing_regs) + 3
        for reg in existing_regs:
            self.add_line("9900", [reg, self.record_counts[reg]])
        self.add_line("9900", ["9900", total_9900_lines])
        self.add_line("9900", ["9990", 1])
        self.add_line("9900", ["9999", 1])

        b9_count = (len(self.lines) - b9_start) + 2
        self.add_line("9990", [b9_count])

        total_lines = len(self.lines) + 1
        self.add_line("9999", [total_lines])

        return "\r\n".join(self.lines)
