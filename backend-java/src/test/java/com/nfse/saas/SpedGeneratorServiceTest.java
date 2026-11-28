package com.nfse.saas;

import com.nfse.saas.exceptions.SpedValidationException;
import com.nfse.saas.models.app.Invoice;
import com.nfse.saas.models.auth.Tenant;
import com.nfse.saas.services.SpedGeneratorService;
import com.nfse.saas.support.AlembicTestHelper;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;

import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.time.LocalDateTime;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

class SpedGeneratorServiceTest {

    private final SpedGeneratorService service = new SpedGeneratorService();

    private static final Map<String, Integer> EXPECTED_FIELD_COUNTS = Map.ofEntries(
            Map.entry("0000", 14), Map.entry("0001", 2), Map.entry("0100", 14), Map.entry("0110", 5),
            Map.entry("0140", 9), Map.entry("0150", 13), Map.entry("0200", 12), Map.entry("0990", 2),
            Map.entry("A001", 2), Map.entry("A010", 2), Map.entry("A100", 21), Map.entry("A170", 18),
            Map.entry("A990", 2), Map.entry("C001", 2), Map.entry("C990", 2), Map.entry("D001", 2),
            Map.entry("D990", 2), Map.entry("F001", 2), Map.entry("F990", 2), Map.entry("M001", 2),
            Map.entry("M200", 13), Map.entry("M205", 4), Map.entry("M210", 16), Map.entry("M400", 5),
            Map.entry("M410", 5), Map.entry("M600", 13), Map.entry("M605", 4), Map.entry("M610", 16),
            Map.entry("M800", 5), Map.entry("M810", 5), Map.entry("M990", 2), Map.entry("1001", 2),
            Map.entry("1990", 2), Map.entry("9001", 2), Map.entry("9900", 3), Map.entry("9990", 2),
            Map.entry("9999", 2)
    );

    @Test
    void goldenFixtureByteForByteMatchLeapYearLucroPresumido() throws Exception {
        Tenant tenant = validTenant();

        Invoice inv1 = validInvoice(1L, "NF-2024-001", LocalDateTime.of(2024, 2, 10, 10, 0), 1000.0);
        inv1.setDescription("CONSULTORIA EM ENGENHARIA");
        inv1.setRecipientCnpj("11.444.777/0001-61");
        inv1.setRecipientName("CLIENTE TOMADOR B2B LTDA");
        inv1.setRecipientCodPais("01058");
        inv1.setRecipientCodMun("3550308");
        inv1.setRecipientAddress("AV PAULISTA 1000");

        Invoice inv2 = validInvoice(2L, "NF-2024-002", LocalDateTime.of(2024, 2, 29, 18, 0), 500.0);
        inv2.setDescription("SERVICO EXPORTADO ALIQUOTA ZERO");
        inv2.setRecipientCnpj(null);
        inv2.setCstPis("06");
        inv2.setCstCofins("06");
        inv2.setAliqPis(null);
        inv2.setAliqCofins(null);
        inv2.setVlBcPis(null);
        inv2.setVlBcCofins(null);
        inv2.setVlIss(null);
        inv2.setCodItem("SRV002");
        inv2.setCodLst("01.02");
        inv2.setNatRec("101");

        // Simulated invoice MUST be excluded
        Invoice simInv = validInvoice(3L, "SIM-3", LocalDateTime.of(2024, 2, 15, 12, 0), 9999.0);
        simInv.setStatus("SIMULADA");
        simInv.setIsSimulated(true);

        List<String> expectedLines = Files.readAllLines(AlembicTestHelper.resolveGoldenSpedFixture(), StandardCharsets.UTF_8);
        String expected = String.join("\r\n", expectedLines);

        String actual = service.generateSped(
                tenant,
                "2024-02",
                List.of(inv1, inv2, simInv),
                Map.of("SRV001", "SERVICOS DE TECNOLOGIA", "SRV002", "EXPORTACAO DE SERVICOS")
        );

        assertStructuralInvariants(actual);
        assertThat(actual).isEqualTo(expected);
        assertThat(actual.getBytes(StandardCharsets.UTF_8)).isEqualTo(expected.getBytes(StandardCharsets.UTF_8));
    }

    @ParameterizedTest
    @ValueSource(strings = {"2027-01", "2027-12", "2028-06", "2100-12"})
    void rejects2027AndLaterPeriodsWithStructuredError(String futureMonth) {
        assertThatThrownBy(() -> service.generateSped(validTenant(), futureMonth, List.of()))
                .isInstanceOf(SpedValidationException.class)
                .satisfies(ex -> {
                    SpedValidationException sve = (SpedValidationException) ex;
                    assertThat(sve.getErrors()).anyMatch(e -> "reference_month".equals(e.get("field")));
                });
    }

    @Test
    void acceptsCutoffMonth202612WithEmptyMovementBlocks() {
        String output = service.generateSped(validTenant(), "2026-12", List.of());
        String[] lines = assertStructuralInvariants(output);
        assertThat(lines[0]).contains("|0000|006|0|||01122026|31122026|");
        assertThat(List.of(lines)).contains("|A001|1|", "|A990|2|", "|M001|1|", "|M990|2|");
    }

    @Test
    void rejectsInvalidTenantAccountantCprbIndAtiv3FinancialInstitutionAndLongEmail() {
        Tenant bad = validTenant();
        bad.setUf("XX");
        bad.setCodMun("123");
        bad.setTaxRegime("LUCRO_PRESUMIDO_CPRB");
        bad.setIndAtiv("3");
        bad.setCprbEnabled(true);
        bad.setAccountantCpf("11111111111");
        bad.setAccountantEmail("a".repeat(45) + "@example.com");

        assertThatThrownBy(() -> service.generateSped(bad, "2024-02", List.of()))
                .isInstanceOf(SpedValidationException.class)
                .satisfies(ex -> {
                    SpedValidationException sve = (SpedValidationException) ex;
                    List<String> fields = sve.getErrors().stream().map(e -> e.get("field")).toList();
                    assertThat(fields).contains("uf", "cod_mun", "tax_regime", "ind_ativ", "cprb_enabled", "accountant_cpf", "accountant_email");
                });

        // Financial institution regime rejected
        Tenant finTenant = validTenant();
        finTenant.setTaxRegime("INSTITUICAO_FINANCEIRA");
        assertThatThrownBy(() -> service.generateSped(finTenant, "2024-02", List.of()))
                .isInstanceOf(SpedValidationException.class);

        // Blank/whitespace ind_ativ rejected
        for (String blankAtiv : new String[]{"", "   "}) {
            Tenant blankAtivTenant = validTenant();
            blankAtivTenant.setIndAtiv(blankAtiv);
            assertThatThrownBy(() -> service.generateSped(blankAtivTenant, "2024-02", List.of()))
                    .isInstanceOf(SpedValidationException.class)
                    .satisfies(ex -> assertThat(((SpedValidationException) ex).getErrors())
                            .anyMatch(e -> "ind_ativ".equals(e.get("field"))));
        }
    }

    @Test
    void rejectsMissingOrInvalidInvoiceFiscalFieldsAndAcceptsExplicitZeroRateOnNonTaxedCst() {
        // Missing cod_item, invalid CST, missing aliq_*, out-of-period issue_date, negative/NaN/Inf numerics
        Invoice bad = validInvoice(10L, "NF-BAD", LocalDateTime.of(2024, 3, 1, 0, 0), -5.0);
        bad.setCodItem(null);
        bad.setCstPis("99");
        bad.setCstCofins("01");
        bad.setAliqCofins(null);
        bad.setVlIss(Double.NaN);
        bad.setVlBcPis(Double.POSITIVE_INFINITY);

        assertThatThrownBy(() -> service.generateSped(validTenant(), "2024-02", List.of(bad)))
                .isInstanceOf(SpedValidationException.class)
                .satisfies(ex -> {
                    SpedValidationException sve = (SpedValidationException) ex;
                    List<String> fields = sve.getErrors().stream().map(e -> e.get("field")).toList();
                    assertThat(fields).contains(
                            "invoices[10].issue_date",
                            "invoices[10].total_value",
                            "invoices[10].cod_item",
                            "invoices[10].cst_pis",
                            "invoices[10].aliq_cofins",
                            "invoices[10].vl_iss",
                            "invoices[10].vl_bc_pis"
                    );
                });

        // Missing 3-digit nat_rec on CST 06 -> 422
        Invoice noNatRec = validInvoice(11L, "NF-NAT", LocalDateTime.of(2024, 2, 10, 10, 0), 100.0);
        noNatRec.setCstPis("06");
        noNatRec.setCstCofins("06");
        noNatRec.setNatRec(null);
        assertThatThrownBy(() -> service.generateSped(validTenant(), "2024-02", List.of(noNatRec)))
                .isInstanceOf(SpedValidationException.class)
                .satisfies(ex -> assertThat(((SpedValidationException) ex).getErrors())
                        .anyMatch(e -> "invoices[11].nat_rec".equals(e.get("field"))));

        // Non-taxed CST with negative aliq_pis rejected, while explicit 0.0 is accepted!
        Invoice negOnNonTaxed = validInvoice(12L, "NF-NEG", LocalDateTime.of(2024, 2, 10, 10, 0), 100.0);
        negOnNonTaxed.setCstPis("06");
        negOnNonTaxed.setCstCofins("06");
        negOnNonTaxed.setNatRec("101");
        negOnNonTaxed.setAliqPis(-0.5);
        assertThatThrownBy(() -> service.generateSped(validTenant(), "2024-02", List.of(negOnNonTaxed)))
                .isInstanceOf(SpedValidationException.class);

        Invoice zeroOnNonTaxed = validInvoice(13L, "NF-ZERO", LocalDateTime.of(2024, 2, 10, 10, 0), 100.0);
        zeroOnNonTaxed.setCstPis("06");
        zeroOnNonTaxed.setCstCofins("06");
        zeroOnNonTaxed.setNatRec("101");
        zeroOnNonTaxed.setAliqPis(0.0);
        zeroOnNonTaxed.setAliqCofins(0.0);
        String ok = service.generateSped(validTenant(), "2024-02", List.of(zeroOnNonTaxed));
        assertStructuralInvariants(ok);

        // Missing DARF codes when payable > 0.00 -> 422
        Tenant noDarf = validTenant();
        noDarf.setPisDarfCodRec(null);
        noDarf.setCofinsDarfCodRec(null);
        Invoice taxed = validInvoice(14L, "NF-TAX", LocalDateTime.of(2024, 2, 10, 10, 0), 1000.0);
        assertThatThrownBy(() -> service.generateSped(noDarf, "2024-02", List.of(taxed)))
                .isInstanceOf(SpedValidationException.class)
                .satisfies(ex -> {
                    List<String> fields = ((SpedValidationException) ex).getErrors().stream().map(e -> e.get("field")).toList();
                    assertThat(fields).contains("pis_darf_cod_rec", "cofins_darf_cod_rec");
                });
    }

    @Test
    void bigDecimalConsolidatedBaseByRatePreventsSubCentDriftAndSumsMultiBucketM200M600() {
        // 3 invoices of 10.00 at 0.65% PIS: per-invoice 0.065 -> 0.07 * 3 = 0.21,
        // consolidated 30.00 * 0.65% = 0.195 -> 0.20 (HALF_UP)!
        // Plus 1 invoice with CST 02 at 1.25% PIS (base 100.00 -> 1.25) -> total M200 = 1.45!
        Invoice i1 = validInvoice(1L, "NF-1", LocalDateTime.of(2024, 2, 1, 10, 0), 10.0);
        i1.setVlBcPis(10.0);
        i1.setVlBcCofins(10.0);
        Invoice i2 = validInvoice(2L, "NF-2", LocalDateTime.of(2024, 2, 2, 10, 0), 10.0);
        i2.setVlBcPis(10.0);
        i2.setVlBcCofins(10.0);
        Invoice i3 = validInvoice(3L, "NF-3", LocalDateTime.of(2024, 2, 3, 10, 0), 10.0);
        i3.setVlBcPis(10.0);
        i3.setVlBcCofins(10.0);
        Invoice i4 = validInvoice(4L, "NF-4", LocalDateTime.of(2024, 2, 4, 10, 0), 100.0);
        i4.setCstPis("02");
        i4.setAliqPis(1.25);
        i4.setVlBcPis(100.0);
        i4.setCstCofins("02");
        i4.setAliqCofins(4.0);
        i4.setVlBcCofins(100.0);

        String output = service.generateSped(validTenant(), "2024-02", List.of(i1, i2, i3, i4));
        String[] lines = assertStructuralInvariants(output);
        List<String> list = List.of(lines);

        assertThat(list).contains("|0110|2||2|9|"); // COD_TIPO_CONT=2 when CST 02 present
        assertThat(list).contains("|M210|51|30,00|30,00|0,00|0,00|30,00|0,6500|||0,20|0,00|0,00|0,00|0,00|0,20|");
        assertThat(list).contains("|M210|52|100,00|100,00|0,00|0,00|100,00|1,2500|||1,25|0,00|0,00|0,00|0,00|1,25|");
        assertThat(list).contains("|M200|0,00|0,00|0,00|0,00|0,00|0,00|0,00|1,45|0,00|0,00|1,45|1,45|");
        assertThat(list).contains("|M205|12|810902|1,45|");
        // COFINS: 30.00 * 3% = 0.90 + 100.00 * 4% = 4.00 => 4.90
        assertThat(list).contains("|M600|0,00|0,00|0,00|0,00|0,00|0,00|0,00|4,90|0,00|0,00|4,90|4,90|");
        assertThat(list).contains("|M605|12|217201|4,90|");
    }

    @Test
    void b2b0150DeduplicationValidationPipeSanitizationAndCrossTenantRejection() {
        // Deduplication + pipe/newline sanitization preserving pipe counts
        Invoice b1 = validInvoice(1L, "NF-B1", LocalDateTime.of(2024, 2, 5, 10, 0), 100.0);
        b1.setDescription("SERVICO | COM\nQUEBRA\r\nDE LINHA");
        b1.setRecipientCnpj("11.444.777/0001-61");
        b1.setRecipientName("TOMADOR | PIPES LTDA");
        b1.setRecipientCodPais("01058");
        b1.setRecipientCodMun("3550308");
        b1.setRecipientAddress("RUA A | 100");

        Invoice b2 = validInvoice(2L, "NF-B2", LocalDateTime.of(2024, 2, 6, 10, 0), 200.0);
        b2.setRecipientCnpj("11444777000161");
        b2.setRecipientName("TOMADOR | PIPES LTDA");
        b2.setRecipientCodPais("01058");
        b2.setRecipientCodMun("3550308");
        b2.setRecipientAddress("RUA A | 100");

        String dedupOut = service.generateSped(validTenant(), "2024-02", List.of(b1, b2));
        String[] lines = assertStructuralInvariants(dedupOut);
        long count0150 = List.of(lines).stream().filter(l -> l.startsWith("|0150|")).count();
        assertThat(count0150).isEqualTo(1L);
        assertThat(dedupOut).contains("TOMADOR - PIPES LTDA");

        // Divergent participant data for same CNPJ -> 422
        b2.setRecipientName("NOME DIVERGENTE LTDA");
        assertThatThrownBy(() -> service.generateSped(validTenant(), "2024-02", List.of(b1, b2)))
                .isInstanceOf(SpedValidationException.class);

        // Foreign COD_PAIS with CNPJ -> 422
        Invoice foreign = validInvoice(3L, "NF-FOR", LocalDateTime.of(2024, 2, 6, 10, 0), 100.0);
        foreign.setRecipientCnpj("11444777000161");
        foreign.setRecipientName("FOREIGN CORP");
        foreign.setRecipientCodPais("02496");
        foreign.setRecipientCodMun("3550308");
        foreign.setRecipientAddress("MAIN ST");
        assertThatThrownBy(() -> service.generateSped(validTenant(), "2024-02", List.of(foreign)))
                .isInstanceOf(SpedValidationException.class);

        // Orphan participant field without CNPJ -> 422
        Invoice orphan = validInvoice(4L, "NF-ORP", LocalDateTime.of(2024, 2, 6, 10, 0), 100.0);
        orphan.setRecipientName("ORPHAN NAME");
        assertThatThrownBy(() -> service.generateSped(validTenant(), "2024-02", List.of(orphan)))
                .isInstanceOf(SpedValidationException.class);

        // Cross-tenant invoice -> 422
        Invoice crossTenant = validInvoice(5L, "NF-CROSS", LocalDateTime.of(2024, 2, 6, 10, 0), 100.0);
        crossTenant.setTenantId(999L);
        assertThatThrownBy(() -> service.generateSped(validTenant(), "2024-02", List.of(crossTenant)))
                .isInstanceOf(SpedValidationException.class)
                .satisfies(ex -> assertThat(((SpedValidationException) ex).getErrors())
                        .anyMatch(e -> "invoices[5].tenant_id".equals(e.get("field"))));
    }

    private String[] assertStructuralInvariants(String spedText) {
        assertThat(spedText).contains("\r\n");
        assertThat(spedText).doesNotEndWith("\r\n");
        String[] lines = spedText.split("\r\n", -1);
        assertThat(lines.length).isGreaterThanOrEqualTo(10);

        Map<String, Integer> counts = new LinkedHashMap<>();
        Map<String, Integer> declared9900 = new LinkedHashMap<>();
        Map<Character, Integer> blockCounts = new LinkedHashMap<>();

        for (String line : lines) {
            assertThat(line).startsWith("|").endsWith("|");
            String[] fields = line.substring(1, line.length() - 1).split("\\|", -1);
            String reg = fields[0];
            assertThat(EXPECTED_FIELD_COUNTS).containsKey(reg);
            assertThat(fields.length)
                    .as("Field count for register %s in line: %s", reg, line)
                    .isEqualTo(EXPECTED_FIELD_COUNTS.get(reg));
            counts.merge(reg, 1, Integer::sum);
            blockCounts.merge(reg.charAt(0), 1, Integer::sum);
            if ("9900".equals(reg)) {
                declared9900.put(fields[1], Integer.parseInt(fields[2]));
            }
        }

        assertThat(declared9900).isEqualTo(counts);
        assertThat(spedText).doesNotContain("MOCK NFSE SAAS LTDA", "00000000000191", "CONTADOR TESTE");
        return lines;
    }

    private Tenant validTenant() {
        Tenant t = new Tenant();
        t.setId(1L);
        t.setName("EMPRESA EXEMPLO SERVICOS LTDA");
        t.setCnpj("11222333000181");
        t.setUf("SP");
        t.setCodMun("3550308");
        t.setInscricaoEstadual("123456789012");
        t.setInscricaoMunicipal("98765432");
        t.setSuframa(null);
        t.setTaxRegime("LUCRO_PRESUMIDO");
        t.setIndAtiv("1");
        t.setCprbEnabled(false);
        t.setAccountantName("MARIA CONTADORA");
        t.setAccountantCpf("52998224725");
        t.setAccountantCrc("1SP123456/O-0");
        t.setAccountantCnpj("11444777000161");
        t.setAccountantPhone("11988887777");
        t.setAccountantEmail("maria@contabilidade.com.br");
        t.setAccountantCodMun("3550308");
        t.setPisDarfCodRec("810902");
        t.setCofinsDarfCodRec("217201");
        return t;
    }

    private Invoice validInvoice(Long id, String num, LocalDateTime issueDate, double totalValue) {
        Invoice inv = new Invoice();
        inv.setId(id);
        inv.setTenantId(1L);
        inv.setInvoiceNumber(num);
        inv.setIssueDate(issueDate);
        inv.setTotalValue(totalValue);
        inv.setDescription("CONSULTORIA EM ENGENHARIA");
        inv.setStatus("PROCESSADO");
        inv.setIsSimulated(false);
        inv.setCstPis("01");
        inv.setCstCofins("01");
        inv.setAliqPis(0.65);
        inv.setAliqCofins(3.0);
        inv.setVlBcPis(totalValue);
        inv.setVlBcCofins(totalValue);
        inv.setVlIss(50.0);
        inv.setCodItem("SRV001");
        inv.setCodLst("01.01");
        return inv;
    }
}
