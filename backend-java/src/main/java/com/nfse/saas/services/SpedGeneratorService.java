package com.nfse.saas.services;

import com.nfse.saas.exceptions.SpedValidationException;
import com.nfse.saas.models.app.Invoice;
import com.nfse.saas.models.auth.Tenant;
import com.nfse.saas.validation.BrazilianTaxValidators;
import com.nfse.saas.validation.ReferenceMonthValidator;
import org.springframework.stereotype.Service;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.time.LocalDateTime;
import java.time.YearMonth;
import java.time.format.DateTimeFormatter;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Comparator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.Set;
import java.util.TreeMap;
import java.util.regex.Pattern;

@Service
public class SpedGeneratorService {

    public static final String COD_VER_EFD_CONTRIBUICOES = "006";
    public static final String SUPPORTED_TAX_REGIME = "LUCRO_PRESUMIDO";
    public static final String SUPPORTED_IND_ATIV = "1";
    public static final String BRAZIL_BACEN_COD_PAIS = "01058";
    public static final int SPED_MAX_YEAR = 2026;

    public static final Set<String> ELIGIBLE_INVOICE_STATUSES = Set.of(
            "PROCESSADO", "PROCESSED", "EMITIDA", "BILLED"
    );
    public static final Map<String, String> TAXED_CST_TO_COD_CONT = Map.of(
            "01", "51",
            "02", "52"
    );
    public static final Set<String> NON_TAXED_M400_CSTS = Set.of("04", "06", "07", "08", "09");
    public static final Set<String> OTHER_REVENUE_CSTS = Set.of("49");
    public static final Set<String> VALID_REVENUE_CSTS = Set.of("01", "02", "04", "06", "07", "08", "09", "49");

    private static final Pattern FIVE_DIGITS = Pattern.compile("^\\d{5}$");
    private static final Pattern SEVEN_DIGITS = Pattern.compile("^\\d{7}$");
    private static final List<String> FINANCIAL_TOKENS = List.of("FINANC", "BANCO", "SEGUR", "BLOCO_I", "BLOCO I");
    private static final DateTimeFormatter SPED_DATE_FMT = DateTimeFormatter.ofPattern("ddMMyyyy");

    public record B2bParticipant(
            String codPart,
            String name,
            String codPais,
            String cnpj,
            String codMun,
            String address
    ) {
    }

    public record B2bValidationResult(B2bParticipant participant, List<Map<String, String>> errors) {
    }

    private record BucketKey(String codCont, BigDecimal aliq) implements Comparable<BucketKey> {
        @Override
        public int compareTo(BucketKey other) {
            int c = this.codCont.compareTo(other.codCont);
            return c != 0 ? c : this.aliq.compareTo(other.aliq);
        }
    }

    private static final class BucketTotals {
        BigDecimal recBrt = BigDecimal.ZERO.setScale(2, RoundingMode.HALF_UP);
        BigDecimal bc = BigDecimal.ZERO.setScale(2, RoundingMode.HALF_UP);
        BigDecimal cont = BigDecimal.ZERO.setScale(2, RoundingMode.HALF_UP);
    }

    private record PreparedInvoice(
            long id,
            String invoiceNumber,
            LocalDateTime issueDate,
            BigDecimal totalValue,
            String description,
            String codPart,
            String cstPis,
            BigDecimal bcPis,
            BigDecimal aliqPis,
            BigDecimal vlPis,
            String cstCofins,
            BigDecimal bcCofins,
            BigDecimal aliqCofins,
            BigDecimal vlCofins,
            BigDecimal vlIss,
            String codItem,
            String codLst,
            String natRec
    ) {
    }

    private record BlocoM(
            Map<BucketKey, BucketTotals> pisM210,
            Map<BucketKey, BucketTotals> cofinsM610,
            Map<String, Map<String, BigDecimal>> pisM400,
            Map<String, Map<String, BigDecimal>> cofinsM800,
            BigDecimal totPis,
            BigDecimal totCofins
    ) {
    }

    public static List<Map<String, String>> validateTenantH2Scope(
            String taxRegime,
            String indAtiv,
            Boolean cprbEnabled,
            Boolean isFinancialInstitution
    ) {
        List<Map<String, String>> errors = new ArrayList<>();

        String regime = BrazilianTaxValidators.sanitizeText(taxRegime).toUpperCase();
        if (regime.isEmpty()) {
            errors.add(err("tax_regime", "Regime tributário é obrigatório (LUCRO_PRESUMIDO)."));
        } else if (regime.contains("CPRB")) {
            errors.add(err("tax_regime",
                    "Regime tributário '" + regime + "' com CPRB (Bloco P / 0145) não é suportado; apenas "
                            + SUPPORTED_TAX_REGIME + " é suportado."));
        } else if (FINANCIAL_TOKENS.stream().anyMatch(regime::contains)) {
            errors.add(err("tax_regime",
                    "Regime/atividade de instituição financeira '" + regime + "' (Bloco I) não é suportado; apenas "
                            + SUPPORTED_TAX_REGIME + " é suportado."));
        } else if (!SUPPORTED_TAX_REGIME.equals(regime)) {
            errors.add(err("tax_regime",
                    "Regime tributário '" + regime + "' não suportado; apenas "
                            + SUPPORTED_TAX_REGIME + " é suportado."));
        }

        if (indAtiv != null) {
            String ativ = indAtiv.trim();
            if (ativ.isEmpty()) {
                errors.add(err("ind_ativ",
                        "Indicador de atividade IND_ATIV não pode estar em branco; apenas IND_ATIV="
                                + SUPPORTED_IND_ATIV + " (Prestador de serviços) é suportado."));
            } else if ("3".equals(ativ)) {
                errors.add(err("ind_ativ",
                        "Atividade de instituição financeira ou equiparada (IND_ATIV=3 / Bloco I) não é suportada."));
            } else if (!SUPPORTED_IND_ATIV.equals(ativ)) {
                errors.add(err("ind_ativ",
                        "Indicador de atividade IND_ATIV='" + ativ + "' não suportado; apenas IND_ATIV="
                                + SUPPORTED_IND_ATIV + " (Prestador de serviços) é suportado."));
            }
        }

        if (Boolean.TRUE.equals(cprbEnabled)) {
            errors.add(err("cprb_enabled", "Apuração de CPRB (Bloco P / Registro 0145) não é suportada."));
        }

        if (Boolean.TRUE.equals(isFinancialInstitution)) {
            errors.add(err("is_financial_institution",
                    "Atividade de instituição financeira ou equiparada (Bloco I) não é suportada."));
        }

        return errors;
    }

    public static B2bValidationResult validateB2bParticipantFields(
            String recipientCnpj,
            String recipientName,
            String recipientCodPais,
            String recipientCodMun,
            String recipientAddress,
            String fieldPrefix
    ) {
        String prefix = fieldPrefix != null ? fieldPrefix : "";
        String rawCnpj = BrazilianTaxValidators.sanitizeText(recipientCnpj);
        String rawName = BrazilianTaxValidators.sanitizeText(recipientName, 100);
        String rawCodPais = BrazilianTaxValidators.sanitizeText(recipientCodPais);
        String rawCodMun = BrazilianTaxValidators.sanitizeText(recipientCodMun);
        String rawAddress = BrazilianTaxValidators.sanitizeText(recipientAddress, 60);

        if (rawCnpj.isEmpty()) {
            List<String> orphaned = new ArrayList<>();
            if (!rawName.isEmpty()) orphaned.add("recipient_name");
            if (!rawCodPais.isEmpty()) orphaned.add("recipient_cod_pais");
            if (!rawCodMun.isEmpty()) orphaned.add("recipient_cod_mun");
            if (!rawAddress.isEmpty()) orphaned.add("recipient_address");
            if (!orphaned.isEmpty()) {
                return new B2bValidationResult(null, List.of(err(
                        prefix + "recipient_cnpj",
                        "CNPJ do tomador B2B (recipient_cnpj) é obrigatório quando dados de participante (0150) são informados ("
                                + String.join(", ", orphaned) + ")."
                )));
            }
            return new B2bValidationResult(null, List.of());
        }

        List<Map<String, String>> errors = new ArrayList<>();
        String cnpj = "";
        try {
            cnpj = BrazilianTaxValidators.normalizeAndValidateCnpj(rawCnpj);
        } catch (IllegalArgumentException ex) {
            errors.add(err(prefix + "recipient_cnpj", ex.getMessage()));
        }

        if (rawName.isEmpty()) {
            errors.add(err(prefix + "recipient_name",
                    "Razão social/nome real do tomador B2B (0150.NOME) é obrigatória."));
        }

        if (!FIVE_DIGITS.matcher(rawCodPais).matches()) {
            errors.add(err(prefix + "recipient_cod_pais",
                    "Código do país real do tomador B2B (0150.COD_PAIS, 5 dígitos, ex: 01058) é obrigatório."));
        } else if (!BRAZIL_BACEN_COD_PAIS.equals(rawCodPais)) {
            errors.add(err(prefix + "recipient_cod_pais",
                    "Para participante B2B com CNPJ (0150), COD_PAIS deve ser " + BRAZIL_BACEN_COD_PAIS
                            + " (Brasil); participantes domiciliados no exterior não podem informar CNPJ."));
        }

        if (!SEVEN_DIGITS.matcher(rawCodMun).matches()) {
            errors.add(err(prefix + "recipient_cod_mun",
                    "Código IBGE do município do tomador B2B (0150.COD_MUN, 7 dígitos) é obrigatório."));
        }

        if (rawAddress.isEmpty()) {
            errors.add(err(prefix + "recipient_address",
                    "Endereço/logradouro real do tomador B2B (0150.END) é obrigatório."));
        }

        if (!errors.isEmpty()) {
            return new B2bValidationResult(null, errors);
        }

        return new B2bValidationResult(
                new B2bParticipant(cnpj, rawName, rawCodPais, cnpj, rawCodMun, rawAddress),
                List.of()
        );
    }

    public String generateSped(Tenant tenant, String referenceMonth, List<Invoice> invoices) {
        return generateSped(tenant, referenceMonth, invoices, Collections.emptyMap());
    }

    public String generateSped(
            Tenant tenant,
            String referenceMonth,
            List<Invoice> invoices,
            Map<String, String> itemDescriptions
    ) {
        List<Map<String, String>> errors = new ArrayList<>();

        // 1. Reference month & NT RFB 13/2026 horizon gate (<= 2026-12)
        int year = 0;
        int month = 0;
        YearMonth ym = null;
        try {
            ym = ReferenceMonthValidator.parse(referenceMonth);
            year = ym.getYear();
            month = ym.getMonthValue();
            if (year > SPED_MAX_YEAR) {
                errors.add(err("reference_month",
                        "Exportação EFD-Contribuições suportada apenas até " + SPED_MAX_YEAR
                                + "-12 (períodos a partir de 2027-01 bloqueados conforme NT RFB 13/2026)."));
            }
        } catch (RuntimeException ex) {
            errors.add(err("reference_month", "reference_month inválido. Use o formato YYYY-MM (mês entre 01 e 12)."));
        }

        // 2. Tenant & Accountant metadata
        if (tenant == null) {
            errors.add(err("tenant", "Registro completo do tenant é obrigatório."));
            throw new SpedValidationException(errors);
        }

        String tenantName = BrazilianTaxValidators.sanitizeText(tenant.getName(), 100);
        if (tenantName.isEmpty()) {
            errors.add(err("name", "Razão social da empresa é obrigatória."));
        }

        String tenantCnpj = "";
        try {
            tenantCnpj = BrazilianTaxValidators.normalizeAndValidateCnpj(tenant.getCnpj() != null ? tenant.getCnpj() : "");
        } catch (IllegalArgumentException ex) {
            errors.add(err("cnpj", ex.getMessage()));
        }

        String uf = BrazilianTaxValidators.sanitizeText(tenant.getUf(), 2).toUpperCase();
        if (!BrazilianTaxValidators.VALID_BRAZILIAN_UFS.contains(uf)) {
            errors.add(err("uf", "UF válida (2 letras) é obrigatória."));
        }

        String codMun = BrazilianTaxValidators.digitsOnly(tenant.getCodMun());
        if (codMun.length() != 7) {
            errors.add(err("cod_mun", "Código IBGE do município (7 dígitos) é obrigatório."));
        }

        errors.addAll(validateTenantH2Scope(
                tenant.getTaxRegime(),
                tenant.getIndAtiv(),
                tenant.getCprbEnabled(),
                false
        ));

        String accName = BrazilianTaxValidators.sanitizeText(tenant.getAccountantName(), 100);
        if (accName.isEmpty()) {
            errors.add(err("accountant_name", "Nome do contabilista (0100) é obrigatório."));
        }

        String accCpf = "";
        try {
            accCpf = BrazilianTaxValidators.normalizeAndValidateCpf(
                    tenant.getAccountantCpf() != null ? tenant.getAccountantCpf() : "");
        } catch (IllegalArgumentException ex) {
            errors.add(err("accountant_cpf", ex.getMessage()));
        }

        String accCrc = BrazilianTaxValidators.sanitizeText(tenant.getAccountantCrc(), 15);
        if (accCrc.isEmpty()) {
            errors.add(err("accountant_crc", "Número de registro CRC do contabilista (0100) é obrigatório."));
        }

        String accCnpj = "";
        if (tenant.getAccountantCnpj() != null && !tenant.getAccountantCnpj().trim().isEmpty()) {
            try {
                accCnpj = BrazilianTaxValidators.normalizeAndValidateCnpj(tenant.getAccountantCnpj());
            } catch (IllegalArgumentException ex) {
                errors.add(err("accountant_cnpj", ex.getMessage()));
            }
        }

        String accCodMun = "";
        if (tenant.getAccountantCodMun() != null && !tenant.getAccountantCodMun().trim().isEmpty()) {
            accCodMun = BrazilianTaxValidators.digitsOnly(tenant.getAccountantCodMun());
            if (accCodMun.length() != 7) {
                errors.add(err("accountant_cod_mun", "Código IBGE do contabilista deve ter 7 dígitos."));
            }
        }

        String pisDarfCodRec = "";
        if (tenant.getPisDarfCodRec() != null && !tenant.getPisDarfCodRec().trim().isEmpty()) {
            pisDarfCodRec = BrazilianTaxValidators.digitsOnly(tenant.getPisDarfCodRec());
            if (pisDarfCodRec.length() != 6) {
                errors.add(err("pis_darf_cod_rec", "Código de receita DARF PIS (M205) deve ter 6 dígitos."));
            }
        }

        String cofinsDarfCodRec = "";
        if (tenant.getCofinsDarfCodRec() != null && !tenant.getCofinsDarfCodRec().trim().isEmpty()) {
            cofinsDarfCodRec = BrazilianTaxValidators.digitsOnly(tenant.getCofinsDarfCodRec());
            if (cofinsDarfCodRec.length() != 6) {
                errors.add(err("cofins_darf_cod_rec", "Código de receita DARF COFINS (M605) deve ter 6 dígitos."));
            }
        }

        String accPhone = BrazilianTaxValidators.digitsOnly(tenant.getAccountantPhone());
        if (accPhone.length() > 11) {
            accPhone = accPhone.substring(0, 11);
        }

        String rawAccEmail = BrazilianTaxValidators.sanitizeText(tenant.getAccountantEmail());
        String accEmail;
        if (rawAccEmail.length() > 50) {
            errors.add(err("accountant_email", "E-mail do contabilista (0100) deve ter no máximo 50 caracteres."));
            accEmail = "";
        } else {
            accEmail = rawAccEmail;
        }

        String ie = BrazilianTaxValidators.sanitizeText(tenant.getInscricaoEstadual(), 20);
        String im = BrazilianTaxValidators.sanitizeText(tenant.getInscricaoMunicipal(), 20);
        String suframa = BrazilianTaxValidators.sanitizeText(tenant.getSuframa(), 9);

        // 3. Filter & validate eligible invoices
        List<PreparedInvoice> prepared = new ArrayList<>();
        Map<String, B2bParticipant> participantsByCode = new TreeMap<>();
        Long tenantId = tenant.getId();

        List<Invoice> safeInvoices = invoices != null ? invoices : List.of();
        for (Invoice inv : safeInvoices) {
            String invIdStr = inv.getId() != null ? String.valueOf(inv.getId()) : "?";
            if (tenantId != null && inv.getTenantId() != null && !tenantId.equals(inv.getTenantId())) {
                errors.add(err("invoices[" + invIdStr + "].tenant_id", "Nota fiscal pertence a outro tenant."));
                continue;
            }

            String statusVal = inv.getStatus() != null ? inv.getStatus().trim().toUpperCase() : "";
            boolean isSim = Boolean.TRUE.equals(inv.getIsSimulated()) || "SIMULADA".equals(statusVal);
            if (isSim) {
                continue;
            }
            if (!ELIGIBLE_INVOICE_STATUSES.contains(statusVal)) {
                continue;
            }

            String invNumber = BrazilianTaxValidators.sanitizeText(inv.getInvoiceNumber(), 60);
            if (invNumber.isEmpty()) {
                errors.add(err("invoices[" + invIdStr + "].invoice_number", "Número da nota é obrigatório."));
            }

            LocalDateTime issueDate = inv.getIssueDate();
            if (issueDate == null) {
                errors.add(err("invoices[" + invIdStr + "].issue_date", "Data de emissão explícita é obrigatória."));
            } else if (year > 0 && month > 0 && (issueDate.getYear() != year || issueDate.getMonthValue() != month)) {
                errors.add(err("invoices[" + invIdStr + "].issue_date",
                        String.format("Data de emissão (%04d-%02d-%02d) fora da competência solicitada (%04d-%02d).",
                                issueDate.getYear(), issueDate.getMonthValue(), issueDate.getDayOfMonth(), year, month)));
            }

            BigDecimal totalDec = BrazilianTaxValidators.parseNonNegativeDecimal(inv.getTotalValue());
            BigDecimal totalMoneyDec = null;
            if (totalDec == null) {
                errors.add(err("invoices[" + invIdStr + "].total_value",
                        "Valor total explícito, finito e não negativo (>= 0) é obrigatório."));
            } else {
                totalMoneyDec = quantizeMoney(totalDec);
            }

            String codItem = BrazilianTaxValidators.sanitizeText(inv.getCodItem(), 60);
            if (codItem.isEmpty()) {
                errors.add(err("invoices[" + invIdStr + "].cod_item",
                        "COD_ITEM explícito (Registro 0200/A170) é obrigatório."));
            }

            String cstPis = BrazilianTaxValidators.sanitizeText(inv.getCstPis(), 2);
            if (!VALID_REVENUE_CSTS.contains(cstPis)) {
                errors.add(err("invoices[" + invIdStr + "].cst_pis",
                        "CST_PIS '" + cstPis + "' inválido ou não suportado no Lucro Presumido (suportados: 01, 02, 04, 06, 07, 08, 09, 49)."));
            }

            String cstCofins = BrazilianTaxValidators.sanitizeText(inv.getCstCofins(), 2);
            if (!VALID_REVENUE_CSTS.contains(cstCofins)) {
                errors.add(err("invoices[" + invIdStr + "].cst_cofins",
                        "CST_COFINS '" + cstCofins + "' inválido ou não suportado no Lucro Presumido (suportados: 01, 02, 04, 06, 07, 08, 09, 49)."));
            }

            String natRec = BrazilianTaxValidators.digitsOnly(inv.getNatRec());
            boolean needsNatRec = NON_TAXED_M400_CSTS.contains(cstPis) || NON_TAXED_M400_CSTS.contains(cstCofins);
            if (needsNatRec && natRec.length() != 3) {
                errors.add(err("invoices[" + invIdStr + "].nat_rec",
                        "NAT_REC explícito (3 dígitos das Tabelas 4.3.10 a 4.3.16) é obrigatório para emissão de M400/M410 e M800/M810 quando CST está em 04/06/07/08/09."));
            }

            // Validate numeric fields for finiteness & non-negativity across ALL CSTs
            BigDecimal parsedBcPis = null;
            if (inv.getVlBcPis() != null) {
                parsedBcPis = BrazilianTaxValidators.parseNonNegativeDecimal(inv.getVlBcPis());
                if (parsedBcPis == null) {
                    errors.add(err("invoices[" + invIdStr + "].vl_bc_pis",
                            "vl_bc_pis deve ser um número finito e não negativo (>= 0)."));
                }
            }

            BigDecimal parsedBcCofins = null;
            if (inv.getVlBcCofins() != null) {
                parsedBcCofins = BrazilianTaxValidators.parseNonNegativeDecimal(inv.getVlBcCofins());
                if (parsedBcCofins == null) {
                    errors.add(err("invoices[" + invIdStr + "].vl_bc_cofins",
                            "vl_bc_cofins deve ser um número finito e não negativo (>= 0)."));
                }
            }

            BigDecimal vlIssDec = null;
            if (inv.getVlIss() != null) {
                BigDecimal parsedIss = BrazilianTaxValidators.parseNonNegativeDecimal(inv.getVlIss());
                if (parsedIss == null) {
                    errors.add(err("invoices[" + invIdStr + "].vl_iss",
                            "vl_iss deve ser um número finito e não negativo (>= 0)."));
                } else {
                    vlIssDec = quantizeMoney(parsedIss);
                }
            }

            BigDecimal parsedAliqPis = null;
            if (inv.getAliqPis() != null) {
                parsedAliqPis = BrazilianTaxValidators.parseNonNegativeDecimal(inv.getAliqPis());
                if (parsedAliqPis == null) {
                    errors.add(err("invoices[" + invIdStr + "].aliq_pis",
                            "aliq_pis deve ser um número finito e não negativo (>= 0)."));
                }
            }

            BigDecimal parsedAliqCofins = null;
            if (inv.getAliqCofins() != null) {
                parsedAliqCofins = BrazilianTaxValidators.parseNonNegativeDecimal(inv.getAliqCofins());
                if (parsedAliqCofins == null) {
                    errors.add(err("invoices[" + invIdStr + "].aliq_cofins",
                            "aliq_cofins deve ser um número finito e não negativo (>= 0)."));
                }
            }

            BigDecimal aliqPisDec = null;
            BigDecimal bcPisDec = null;
            BigDecimal vlPisDec = null;
            if (TAXED_CST_TO_COD_CONT.containsKey(cstPis)) {
                if (inv.getAliqPis() == null) {
                    errors.add(err("invoices[" + invIdStr + "].aliq_pis",
                            "ALIQ_PIS explícita, finita e não negativa é obrigatória para CST_PIS=" + cstPis + "."));
                } else if (parsedAliqPis != null) {
                    aliqPisDec = quantizeRate(parsedAliqPis);
                    BigDecimal bcPisRaw = inv.getVlBcPis() != null ? parsedBcPis : totalDec;
                    if (bcPisRaw != null) {
                        bcPisDec = quantizeMoney(bcPisRaw);
                        vlPisDec = quantizeMoney(bcPisDec.multiply(aliqPisDec).movePointLeft(2));
                    }
                }
            }

            BigDecimal aliqCofinsDec = null;
            BigDecimal bcCofinsDec = null;
            BigDecimal vlCofinsDec = null;
            if (TAXED_CST_TO_COD_CONT.containsKey(cstCofins)) {
                if (inv.getAliqCofins() == null) {
                    errors.add(err("invoices[" + invIdStr + "].aliq_cofins",
                            "ALIQ_COFINS explícita, finita e não negativa é obrigatória para CST_COFINS=" + cstCofins + "."));
                } else if (parsedAliqCofins != null) {
                    aliqCofinsDec = quantizeRate(parsedAliqCofins);
                    BigDecimal bcCofinsRaw = inv.getVlBcCofins() != null ? parsedBcCofins : totalDec;
                    if (bcCofinsRaw != null) {
                        bcCofinsDec = quantizeMoney(bcCofinsRaw);
                        vlCofinsDec = quantizeMoney(bcCofinsDec.multiply(aliqCofinsDec).movePointLeft(2));
                    }
                }
            }

            String codLst = BrazilianTaxValidators.sanitizeText(inv.getCodLst(), 5);
            String description = BrazilianTaxValidators.sanitizeText(inv.getDescription(), 255);

            B2bValidationResult b2b = validateB2bParticipantFields(
                    inv.getRecipientCnpj(),
                    inv.getRecipientName(),
                    inv.getRecipientCodPais(),
                    inv.getRecipientCodMun(),
                    inv.getRecipientAddress(),
                    "invoices[" + invIdStr + "]."
            );
            errors.addAll(b2b.errors());

            String codPart = "";
            if (b2b.participant() != null) {
                codPart = b2b.participant().codPart();
                B2bParticipant existing = participantsByCode.get(codPart);
                if (existing != null && !existing.equals(b2b.participant())) {
                    errors.add(err("invoices[" + invIdStr + "].recipient_cnpj",
                            "Dados divergentes para o mesmo participante B2B (CNPJ " + codPart + ") no período."));
                } else {
                    participantsByCode.put(codPart, b2b.participant());
                }
            }

            prepared.add(new PreparedInvoice(
                    inv.getId() != null ? inv.getId() : 0L,
                    invNumber,
                    issueDate,
                    totalMoneyDec,
                    description,
                    codPart,
                    cstPis,
                    bcPisDec,
                    aliqPisDec,
                    vlPisDec,
                    cstCofins,
                    bcCofinsDec,
                    aliqCofinsDec,
                    vlCofinsDec,
                    vlIssDec,
                    codItem,
                    codLst,
                    natRec
            ));
        }

        // 4. Consolidate Bloco M and require DARF codes whenever payable > 0.00
        BlocoM blocoM = consolidateBlocoM(prepared);
        if (blocoM.totPis().compareTo(BigDecimal.ZERO) > 0 && pisDarfCodRec.length() != 6) {
            if (errors.stream().noneMatch(e -> "pis_darf_cod_rec".equals(e.get("field")))) {
                errors.add(err("pis_darf_cod_rec",
                        "Código de receita DARF/DCTF (6 dígitos, Tabela 4.4.1) é obrigatório para o Registro M205 quando M200.VL_CONT_CUM_REC > 0."));
            }
        }
        if (blocoM.totCofins().compareTo(BigDecimal.ZERO) > 0 && cofinsDarfCodRec.length() != 6) {
            if (errors.stream().noneMatch(e -> "cofins_darf_cod_rec".equals(e.get("field")))) {
                errors.add(err("cofins_darf_cod_rec",
                        "Código de receita DARF/DCTF (6 dígitos, Tabela 4.4.2) é obrigatório para o Registro M605 quando M600.VL_CONT_CUM_REC > 0."));
            }
        }

        if (!errors.isEmpty()) {
            throw new SpedValidationException(errors);
        }

        prepared.sort(Comparator.comparing(PreparedInvoice::issueDate).thenComparingLong(PreparedInvoice::id));

        // 5. Render SPED EFD-Contribuições lines
        SpedWriter w = new SpedWriter();
        int lastDay = Objects.requireNonNull(ym).lengthOfMonth();
        String dtIni = String.format("01%02d%04d", month, year);
        String dtFin = String.format("%02d%02d%04d", lastDay, month, year);

        boolean hasDiffRate = prepared.stream().anyMatch(i -> "02".equals(i.cstPis()) || "02".equals(i.cstCofins()));
        String codTipoCont = hasDiffRate ? "2" : "1";

        // --- BLOCO 0 ---
        int b0Start = w.lineCount();
        w.addLine("0000",
                COD_VER_EFD_CONTRIBUICOES, "0", "", "", dtIni, dtFin,
                tenantName, tenantCnpj, uf, codMun, suframa, "00", "1");
        w.addLine("0001", "0");
        w.addLine("0100",
                accName, accCpf, accCrc, accCnpj, "", "", "", "", "", accPhone, "", accEmail, accCodMun);
        w.addLine("0110", "2", "", codTipoCont, "9");
        w.addLine("0140", "MATRIZ", tenantName, tenantCnpj, uf, ie, codMun, im, suframa);
        for (B2bParticipant p : participantsByCode.values()) {
            w.addLine("0150",
                    p.codPart(), p.name(), p.codPais(), p.cnpj(), "", "", p.codMun(), "", p.address(), "", "", "");
        }
        Map<String, String[]> seenItems = new LinkedHashMap<>();
        Map<String, String> itemDescMap = itemDescriptions != null ? itemDescriptions : Collections.emptyMap();
        for (PreparedInvoice inv : prepared) {
            if (!seenItems.containsKey(inv.codItem())) {
                String descr = itemDescMap.get(inv.codItem());
                if (descr == null || descr.isEmpty()) {
                    descr = !inv.description().isEmpty() ? inv.description() : "SERVICO PRESTADO";
                }
                seenItems.put(inv.codItem(), new String[]{BrazilianTaxValidators.sanitizeText(descr, 255), inv.codLst()});
            }
        }
        for (Map.Entry<String, String[]> entry : seenItems.entrySet()) {
            w.addLine("0200", entry.getKey(), entry.getValue()[0], "", "", "", "09", "", "", "", entry.getValue()[1], "");
        }
        int b0Count = (w.lineCount() - b0Start) + 1;
        w.addLine("0990", String.valueOf(b0Count));

        // --- BLOCO A ---
        int baStart = w.lineCount();
        if (prepared.isEmpty()) {
            w.addLine("A001", "1");
        } else {
            w.addLine("A001", "0");
            w.addLine("A010", tenantCnpj);
            for (PreparedInvoice inv : prepared) {
                String dtDoc = inv.issueDate().format(SPED_DATE_FMT);
                String vlDoc = fmtMoney(inv.totalValue());
                String vlBcPis = fmtMoney(inv.bcPis());
                String vlPis = fmtMoney(inv.vlPis());
                String aliqPis = fmtRate(inv.aliqPis());
                String vlBcCofins = fmtMoney(inv.bcCofins());
                String vlCofins = fmtMoney(inv.vlCofins());
                String aliqCofins = fmtRate(inv.aliqCofins());
                String vlIss = fmtMoney(inv.vlIss());

                w.addLine("A100",
                        "1", "0", inv.codPart(), "00", "", "", inv.invoiceNumber(), "",
                        dtDoc, dtDoc, vlDoc, "9", "", vlBcPis, vlPis, vlBcCofins, vlCofins, "", "", vlIss);
                w.addLine("A170",
                        "1", inv.codItem(), inv.description(), vlDoc, "", "", "",
                        inv.cstPis(), vlBcPis, aliqPis, vlPis,
                        inv.cstCofins(), vlBcCofins, aliqCofins, vlCofins, "", "");
            }
        }
        int baCount = (w.lineCount() - baStart) + 1;
        w.addLine("A990", String.valueOf(baCount));

        // --- BLOCOS C, D, F (Sem movimento) ---
        w.addLine("C001", "1");
        w.addLine("C990", "2");
        w.addLine("D001", "1");
        w.addLine("D990", "2");
        w.addLine("F001", "1");
        w.addLine("F990", "2");

        // --- BLOCO M ---
        int bmStart = w.lineCount();
        boolean hasBlocoM = !blocoM.pisM210().isEmpty()
                || !blocoM.cofinsM610().isEmpty()
                || !blocoM.pisM400().isEmpty()
                || !blocoM.cofinsM800().isEmpty();
        if (!hasBlocoM) {
            w.addLine("M001", "1");
        } else {
            w.addLine("M001", "0");

            if (!blocoM.pisM210().isEmpty()) {
                String totPisStr = fmtMoney(blocoM.totPis());
                w.addLine("M200", "0,00", "0,00", "0,00", "0,00", "0,00", "0,00", "0,00",
                        totPisStr, "0,00", "0,00", totPisStr, totPisStr);
                if (blocoM.totPis().compareTo(BigDecimal.ZERO) > 0) {
                    w.addLine("M205", "12", pisDarfCodRec, totPisStr);
                }
                for (Map.Entry<BucketKey, BucketTotals> entry : blocoM.pisM210().entrySet()) {
                    BucketKey k = entry.getKey();
                    BucketTotals b = entry.getValue();
                    w.addLine("M210",
                            k.codCont(), fmtMoney(b.recBrt), fmtMoney(b.bc), "0,00", "0,00", fmtMoney(b.bc),
                            fmtRate(k.aliq()), "", "", fmtMoney(b.cont), "0,00", "0,00", "0,00", "0,00", fmtMoney(b.cont));
                }
            }

            for (Map.Entry<String, Map<String, BigDecimal>> cstEntry : blocoM.pisM400().entrySet()) {
                BigDecimal totCst = cstEntry.getValue().values().stream()
                        .reduce(BigDecimal.ZERO.setScale(2, RoundingMode.HALF_UP), BigDecimal::add);
                w.addLine("M400", cstEntry.getKey(), fmtMoney(totCst), "", "");
                for (Map.Entry<String, BigDecimal> natEntry : cstEntry.getValue().entrySet()) {
                    w.addLine("M410", natEntry.getKey(), fmtMoney(natEntry.getValue()), "", "");
                }
            }

            if (!blocoM.cofinsM610().isEmpty()) {
                String totCofinsStr = fmtMoney(blocoM.totCofins());
                w.addLine("M600", "0,00", "0,00", "0,00", "0,00", "0,00", "0,00", "0,00",
                        totCofinsStr, "0,00", "0,00", totCofinsStr, totCofinsStr);
                if (blocoM.totCofins().compareTo(BigDecimal.ZERO) > 0) {
                    w.addLine("M605", "12", cofinsDarfCodRec, totCofinsStr);
                }
                for (Map.Entry<BucketKey, BucketTotals> entry : blocoM.cofinsM610().entrySet()) {
                    BucketKey k = entry.getKey();
                    BucketTotals b = entry.getValue();
                    w.addLine("M610",
                            k.codCont(), fmtMoney(b.recBrt), fmtMoney(b.bc), "0,00", "0,00", fmtMoney(b.bc),
                            fmtRate(k.aliq()), "", "", fmtMoney(b.cont), "0,00", "0,00", "0,00", "0,00", fmtMoney(b.cont));
                }
            }

            for (Map.Entry<String, Map<String, BigDecimal>> cstEntry : blocoM.cofinsM800().entrySet()) {
                BigDecimal totCst = cstEntry.getValue().values().stream()
                        .reduce(BigDecimal.ZERO.setScale(2, RoundingMode.HALF_UP), BigDecimal::add);
                w.addLine("M800", cstEntry.getKey(), fmtMoney(totCst), "", "");
                for (Map.Entry<String, BigDecimal> natEntry : cstEntry.getValue().entrySet()) {
                    w.addLine("M810", natEntry.getKey(), fmtMoney(natEntry.getValue()), "", "");
                }
            }
        }
        int bmCount = (w.lineCount() - bmStart) + 1;
        w.addLine("M990", String.valueOf(bmCount));

        // --- BLOCO 1 (Sem movimento) ---
        w.addLine("1001", "1");
        w.addLine("1990", "2");

        // --- BLOCO 9 ---
        int b9Start = w.lineCount();
        w.addLine("9001", "0");

        List<String> existingRegs = new ArrayList<>(w.recordOrder);
        int total9900Lines = existingRegs.size() + 3;
        for (String reg : existingRegs) {
            w.addLine("9900", reg, String.valueOf(w.recordCounts.get(reg)));
        }
        w.addLine("9900", "9900", String.valueOf(total9900Lines));
        w.addLine("9900", "9990", "1");
        w.addLine("9900", "9999", "1");

        int b9Count = (w.lineCount() - b9Start) + 2;
        w.addLine("9990", String.valueOf(b9Count));

        int totalLines = w.lineCount() + 1;
        w.addLine("9999", String.valueOf(totalLines));

        return String.join("\r\n", w.lines);
    }

    private static BlocoM consolidateBlocoM(List<PreparedInvoice> invoices) {
        Map<BucketKey, BucketTotals> pisM210 = new TreeMap<>();
        Map<BucketKey, BucketTotals> cofinsM610 = new TreeMap<>();
        Map<String, Map<String, BigDecimal>> pisM400 = new TreeMap<>();
        Map<String, Map<String, BigDecimal>> cofinsM800 = new TreeMap<>();

        for (PreparedInvoice inv : invoices) {
            BigDecimal totalVal = inv.totalValue();
            if (TAXED_CST_TO_COD_CONT.containsKey(inv.cstPis()) && inv.bcPis() != null && inv.aliqPis() != null) {
                BucketKey key = new BucketKey(TAXED_CST_TO_COD_CONT.get(inv.cstPis()), inv.aliqPis());
                BucketTotals bucket = pisM210.computeIfAbsent(key, k -> new BucketTotals());
                if (totalVal != null) {
                    bucket.recBrt = bucket.recBrt.add(totalVal);
                }
                bucket.bc = bucket.bc.add(inv.bcPis());
            } else if (NON_TAXED_M400_CSTS.contains(inv.cstPis()) && totalVal != null) {
                Map<String, BigDecimal> byNat = pisM400.computeIfAbsent(inv.cstPis(), k -> new TreeMap<>());
                byNat.merge(inv.natRec(), totalVal, BigDecimal::add);
            }

            if (TAXED_CST_TO_COD_CONT.containsKey(inv.cstCofins()) && inv.bcCofins() != null && inv.aliqCofins() != null) {
                BucketKey key = new BucketKey(TAXED_CST_TO_COD_CONT.get(inv.cstCofins()), inv.aliqCofins());
                BucketTotals bucket = cofinsM610.computeIfAbsent(key, k -> new BucketTotals());
                if (totalVal != null) {
                    bucket.recBrt = bucket.recBrt.add(totalVal);
                }
                bucket.bc = bucket.bc.add(inv.bcCofins());
            } else if (NON_TAXED_M400_CSTS.contains(inv.cstCofins()) && totalVal != null) {
                Map<String, BigDecimal> byNat = cofinsM800.computeIfAbsent(inv.cstCofins(), k -> new TreeMap<>());
                byNat.merge(inv.natRec(), totalVal, BigDecimal::add);
            }
        }

        BigDecimal totPis = BigDecimal.ZERO.setScale(2, RoundingMode.HALF_UP);
        for (Map.Entry<BucketKey, BucketTotals> entry : pisM210.entrySet()) {
            BucketTotals b = entry.getValue();
            b.recBrt = quantizeMoney(b.recBrt);
            b.bc = quantizeMoney(b.bc);
            b.cont = quantizeMoney(b.bc.multiply(entry.getKey().aliq()).movePointLeft(2));
            totPis = totPis.add(b.cont);
        }

        BigDecimal totCofins = BigDecimal.ZERO.setScale(2, RoundingMode.HALF_UP);
        for (Map.Entry<BucketKey, BucketTotals> entry : cofinsM610.entrySet()) {
            BucketTotals b = entry.getValue();
            b.recBrt = quantizeMoney(b.recBrt);
            b.bc = quantizeMoney(b.bc);
            b.cont = quantizeMoney(b.bc.multiply(entry.getKey().aliq()).movePointLeft(2));
            totCofins = totCofins.add(b.cont);
        }

        return new BlocoM(pisM210, cofinsM610, pisM400, cofinsM800, totPis, totCofins);
    }

    private static BigDecimal quantizeMoney(BigDecimal value) {
        return value.setScale(2, RoundingMode.HALF_UP);
    }

    private static BigDecimal quantizeRate(BigDecimal value) {
        return value.setScale(4, RoundingMode.HALF_UP);
    }

    private static String fmtMoney(BigDecimal value) {
        if (value == null) {
            return "";
        }
        return quantizeMoney(value).toPlainString().replace('.', ',');
    }

    private static String fmtRate(BigDecimal value) {
        if (value == null) {
            return "";
        }
        return quantizeRate(value).toPlainString().replace('.', ',');
    }

    private static Map<String, String> err(String field, String reason) {
        Map<String, String> m = new LinkedHashMap<>();
        m.put("field", field);
        m.put("reason", reason);
        return m;
    }

    private static final class SpedWriter {
        final List<String> lines = new ArrayList<>();
        final Map<String, Integer> recordCounts = new LinkedHashMap<>();
        final List<String> recordOrder = new ArrayList<>();

        int lineCount() {
            return lines.size();
        }

        void addLine(String registerType, String... fields) {
            StringBuilder sb = new StringBuilder();
            sb.append('|').append(registerType).append('|');
            for (int i = 0; i < fields.length; i++) {
                String sanitized = BrazilianTaxValidators.sanitizeText(fields[i]);
                sb.append(sanitized).append('|');
            }
            lines.add(sb.toString());
            if (!recordCounts.containsKey(registerType)) {
                recordOrder.add(registerType);
            }
            recordCounts.merge(registerType, 1, Integer::sum);
        }
    }
}
