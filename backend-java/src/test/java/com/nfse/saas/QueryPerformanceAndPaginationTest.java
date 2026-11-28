package com.nfse.saas;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.nfse.saas.models.app.Contract;
import com.nfse.saas.models.app.Invoice;
import com.nfse.saas.models.app.Report;
import com.nfse.saas.models.auth.Tenant;
import com.nfse.saas.models.auth.User;
import com.nfse.saas.services.DocumentStorageService;
import com.nfse.saas.services.ReportService;
import com.nfse.saas.support.BaseJavaIntegrationTest;
import org.apache.pdfbox.Loader;
import org.apache.pdfbox.pdmodel.PDDocument;
import org.apache.pdfbox.text.PDFTextStripper;
import org.hibernate.resource.jdbc.spi.StatementInspector;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.TestConfiguration;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Import;
import org.springframework.http.MediaType;
import org.springframework.test.web.servlet.MvcResult;

import java.nio.file.Path;
import java.time.LocalDateTime;
import java.util.List;
import java.util.Map;
import java.util.concurrent.CopyOnWriteArrayList;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.multipart;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.header;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@Import(QueryPerformanceAndPaginationTest.SqlCaptureConfig.class)
class QueryPerformanceAndPaginationTest extends BaseJavaIntegrationTest {

    @TestConfiguration
    static class SqlCaptureConfig {
        @Bean
        CapturingStatementInspector capturingStatementInspector() {
            return new CapturingStatementInspector();
        }
    }

    static class CapturingStatementInspector implements StatementInspector {
        private final List<String> statements = new CopyOnWriteArrayList<>();

        @Override
        public String inspect(String sql) {
            statements.add(sql);
            return sql;
        }

        void clear() {
            statements.clear();
        }

        List<String> getStatements() {
            return List.copyOf(statements);
        }
    }

    @Autowired
    private ObjectMapper objectMapper;

    @Autowired
    private CapturingStatementInspector sqlInspector;

    @Autowired
    private ReportService reportService;

    @Autowired
    private DocumentStorageService documentStorageService;

    @Test
    void invoicePaginationReturnsArrayWithTotalCountHeaderAndEnforcesBoundsAndTenantIsolation() throws Exception {
        invoiceRepository.deleteAll();
        Tenant t1 = createTenant("Pag T1", "11222333000181", true);
        Tenant t2 = createTenant("Pag T2", "11444777000161", true);
        User u1 = createUser(t1.getId(), "pag1@m3.test", "Pass12345!", "MEMBER", true, false);
        User u2 = createUser(t2.getId(), "pag2@m3.test", "Pass12345!", "MEMBER", true, false);
        String tok1 = bearerTokenFor(u1);
        String tok2 = bearerTokenFor(u2);

        for (int i = 1; i <= 65; i++) {
            Invoice inv = new Invoice();
            inv.setTenantId(t1.getId());
            inv.setInvoiceNumber("T1-" + i);
            inv.setTotalValue(10.0 * i);
            inv.setStatus("PROCESSADO");
            inv.setCreatedAt(LocalDateTime.of(2024, 1, 1, 0, 0).plusMinutes(i));
            invoiceRepository.save(inv);
        }
        for (int i = 1; i <= 10; i++) {
            Invoice inv = new Invoice();
            inv.setTenantId(t2.getId());
            inv.setInvoiceNumber("T2-" + i);
            inv.setTotalValue(20.0 * i);
            inv.setStatus("PROCESSADO");
            invoiceRepository.save(inv);
        }

        // Default limit=50, offset=0 -> JSON array of 50 + X-Total-Count: 65
        MvcResult def = mockMvc.perform(get("/api/v1/invoices/").header("Authorization", tok1))
                .andExpect(status().isOk())
                .andExpect(header().string("X-Total-Count", "65"))
                .andReturn();
        JsonNode arr1 = objectMapper.readTree(def.getResponse().getContentAsString());
        assertThat(arr1.isArray()).isTrue();
        assertThat(arr1.size()).isEqualTo(50);
        assertThat(arr1.get(0).get("invoice_number").asText()).isEqualTo("T1-65");

        // Arbitrary offset limit=20&offset=50 -> 15 items + X-Total-Count: 65
        MvcResult page = mockMvc.perform(get("/api/v1/invoices/?limit=20&offset=50").header("Authorization", tok1))
                .andExpect(status().isOk())
                .andExpect(header().string("X-Total-Count", "65"))
                .andReturn();
        JsonNode arr2 = objectMapper.readTree(page.getResponse().getContentAsString());
        assertThat(arr2.isArray()).isTrue();
        assertThat(arr2.size()).isEqualTo(15);

        // Tenant 2 sees only its 10 rows
        MvcResult t2Res = mockMvc.perform(get("/api/v1/invoices/").header("Authorization", tok2))
                .andExpect(status().isOk())
                .andExpect(header().string("X-Total-Count", "10"))
                .andReturn();
        assertThat(objectMapper.readTree(t2Res.getResponse().getContentAsString()).size()).isEqualTo(10);

        // Out-of-bounds -> 422
        mockMvc.perform(get("/api/v1/invoices/?limit=0").header("Authorization", tok1))
                .andExpect(status().isUnprocessableEntity());
        mockMvc.perform(get("/api/v1/invoices/?limit=201").header("Authorization", tok1))
                .andExpect(status().isUnprocessableEntity());
        mockMvc.perform(get("/api/v1/invoices/?offset=-1").header("Authorization", tok1))
                .andExpect(status().isUnprocessableEntity());
    }

    @Test
    void sqlMonthBoundariesCoalesceSimuladaExclusionAndSqlInspection() throws Exception {
        invoiceRepository.deleteAll();
        reportRepository.deleteAll();

        Tenant t1 = new Tenant();
        t1.setName("SQL T1 LTDA");
        t1.setCnpj("19131243000197");
        t1.setIsActive(true);
        t1.setUf("SP");
        t1.setCodMun("3550308");
        t1.setTaxRegime("LUCRO_PRESUMIDO");
        t1.setIndAtiv("1");
        t1.setCprbEnabled(false);
        t1.setAccountantName("MARIA CONTADORA");
        t1.setAccountantCpf("52998224725");
        t1.setAccountantCrc("1SP123456/O-0");
        t1 = tenantRepository.save(t1);

        Tenant t2 = createTenant("SQL T2 LTDA", "27865757000102", true);
        User u1 = createUser(t1.getId(), "sql1@m3.test", "Pass12345!", "TENANT_ADMIN", true, false);
        String tok1 = bearerTokenFor(u1);

        // Leap day 2024-02-29T23:59:59 INCLUDED
        Invoice leapDay = makeInvoice(t1.getId(), "LEAP-IN", 100.0, "PROCESSADO", false,
                LocalDateTime.of(2024, 2, 29, 23, 59, 59), LocalDateTime.of(2024, 3, 5, 10, 0));
        // Next month 2024-03-01T00:00:00 EXCLUDED
        makeInvoice(t1.getId(), "MAR-OUT", 200.0, "PROCESSADO", false,
                LocalDateTime.of(2024, 3, 1, 0, 0, 0), LocalDateTime.of(2024, 2, 15, 10, 0));
        // Null issue_date falls back to created_at inside Feb 2024 -> INCLUDED
        makeInvoice(t1.getId(), "FALLBACK-IN", 300.0, "PROCESSADO", false,
                null, LocalDateTime.of(2024, 2, 29, 23, 59, 59));
        // Null issue_date with created_at on March 1 -> EXCLUDED
        makeInvoice(t1.getId(), "FALLBACK-OUT", 400.0, "PROCESSADO", false,
                null, LocalDateTime.of(2024, 3, 1, 0, 0, 0));
        // SIMULADA invoice in Feb 2024 -> EXCLUDED from Faturamento Fiscal Confirmado
        makeInvoice(t1.getId(), "SIM-999", 9000.0, "SIMULADA", true,
                LocalDateTime.of(2024, 2, 15, 12, 0, 0), LocalDateTime.of(2024, 2, 15, 12, 0, 0));
        // Tenant 2 invoice in Feb 2024 -> EXCLUDED
        makeInvoice(t2.getId(), "OTHER-TENANT", 5000.0, "PROCESSADO", false,
                LocalDateTime.of(2024, 2, 15, 12, 0, 0), LocalDateTime.of(2024, 2, 15, 12, 0, 0));

        // Dec 31 -> Jan 1 rollover
        makeInvoice(t1.getId(), "DEC-IN", 150.0, "PROCESSADO", false,
                LocalDateTime.of(2024, 12, 31, 23, 59, 59), LocalDateTime.of(2025, 1, 1, 1, 0, 0));
        makeInvoice(t1.getId(), "JAN-OUT", 250.0, "PROCESSADO", false,
                LocalDateTime.of(2025, 1, 1, 0, 0, 0), LocalDateTime.of(2024, 12, 31, 23, 0, 0));

        // Generate monthly report via POST /api/v1/reports/ & verify SQL pushed predicates + SIMULADA excluded
        sqlInspector.clear();
        MvcResult createdRep = mockMvc.perform(post("/api/v1/reports/")
                        .header("Authorization", tok1)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(objectMapper.writeValueAsString(Map.of("reference_month", "2024-02"))))
                .andExpect(status().isOk())
                .andReturn();
        long repId = objectMapper.readTree(createdRep.getResponse().getContentAsString()).get("id").asLong();

        Report completed = awaitReportStatus(repId, "COMPLETED");

        List<String> reportSqls = sqlInspector.getStatements();
        assertThat(reportSqls.stream().anyMatch(s ->
                s.toLowerCase().contains("from invoices")
                        && s.toLowerCase().contains("tenant_id")
                        && s.toLowerCase().contains("issue_date")
                        && s.toLowerCase().contains("created_at")
        )).as("Monthly report must push tenant_id and date range predicates to SQL; saw: %s", reportSqls).isTrue();

        assertThat(completed.getStatus()).isEqualTo("COMPLETED");
        assertThat(completed.getFilePath()).matches("^tenant_" + t1.getId() + "/reports/[a-f0-9]{32}\\.pdf$");

        Path pdfPath = documentStorageService.getExistingPath(completed.getFilePath());
        try (PDDocument doc = Loader.loadPDF(pdfPath.toFile())) {
            String text = new PDFTextStripper().getText(doc);
            // Confirmed fiscal revenue must be 100 + 300 = 400.00 (excluding SIMULADA 9000.00 and other months/tenants!)
            assertThat(text).contains("Faturamento Fiscal Confirmado: R$ 400.00");
            assertThat(text).contains("Volume Total Bruto: R$ 9400.00");
        }

        // Also verify SPED SQL query pushes tenant_id, date range, and SIMULADA exclusion to SQL
        sqlInspector.clear();
        mockMvc.perform(get("/api/v1/reports/sped/2024-02").header("Authorization", tok1))
                .andReturn();
        List<String> spedSqls = sqlInspector.getStatements();
        assertThat(spedSqls.stream().anyMatch(s ->
                s.toLowerCase().contains("from invoices")
                        && s.toLowerCase().contains("tenant_id")
                        && s.toLowerCase().contains("issue_date")
                        && s.toLowerCase().contains("is_simulated")
        )).as("SPED query must push tenant_id, date range, and simulated exclusion to SQL; saw: %s", spedSqls).isTrue();

        // Verify GET /api/v1/reports/ emits SQL LIMIT 12
        for (int i = 0; i < 14; i++) {
            Report r = new Report();
            r.setTenantId(t1.getId());
            r.setReferenceMonth("2024-01");
            r.setStatus("COMPLETED");
            reportRepository.save(r);
        }

        sqlInspector.clear();
        MvcResult repList = mockMvc.perform(get("/api/v1/reports/").header("Authorization", tok1))
                .andExpect(status().isOk())
                .andReturn();
        assertThat(objectMapper.readTree(repList.getResponse().getContentAsString()).size()).isEqualTo(12);
        assertThat(sqlInspector.getStatements().stream().anyMatch(s ->
                s.toLowerCase().contains("from reports")
                        && (s.toLowerCase().contains("limit") || s.toLowerCase().contains("fetch"))
        )).as("GET /api/v1/reports/ must emit SQL LIMIT/FETCH 12").isTrue();

        // Verify 24h cache hit on POST /api/v1/reports/
        MvcResult cacheHit = mockMvc.perform(post("/api/v1/reports/")
                        .header("Authorization", tok1)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(objectMapper.writeValueAsString(Map.of("reference_month", "2024-02"))))
                .andExpect(status().isOk())
                .andReturn();
        assertThat(objectMapper.readTree(cacheHit.getResponse().getContentAsString()).get("id").asLong())
                .isEqualTo(completed.getId());

        // Verify open-in-view=false serialization across contracts, service orders, invoices, reports
        MvcResult createdContract = mockMvc.perform(post("/api/v1/contracts/")
                        .header("Authorization", tok1)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(objectMapper.writeValueAsString(Map.of("client_name", "ACME", "total_value", 500.0))))
                .andExpect(status().isOk())
                .andReturn();
        long contractId = objectMapper.readTree(createdContract.getResponse().getContentAsString()).get("id").asLong();
        mockMvc.perform(get("/api/v1/contracts/").header("Authorization", tok1)).andExpect(status().isOk());

        mockMvc.perform(multipart("/api/v1/service-orders/")
                        .param("contract_id", String.valueOf(contractId))
                        .param("description", "OS Serialization")
                        .param("value", "120.0")
                        .header("Authorization", tok1))
                .andExpect(status().isOk());
        mockMvc.perform(get("/api/v1/service-orders/").header("Authorization", tok1)).andExpect(status().isOk());

        // Verify Dec 31 -> Jan 1 boundary via report generation
        MvcResult decRes = mockMvc.perform(post("/api/v1/reports/")
                        .header("Authorization", tok1)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(objectMapper.writeValueAsString(Map.of("reference_month", "2024-12"))))
                .andExpect(status().isOk())
                .andReturn();
        long decRepId = objectMapper.readTree(decRes.getResponse().getContentAsString()).get("id").asLong();
        Report decDone = awaitReportStatus(decRepId, "COMPLETED");
        try (PDDocument doc = Loader.loadPDF(documentStorageService.getExistingPath(decDone.getFilePath()).toFile())) {
            String text = new PDFTextStripper().getText(doc);
            assertThat(text).contains("150").doesNotContain("400");
        }
        assertThat(leapDay.getId()).isNotNull();

        // Verify simulated generation exception sets ERROR scoped strictly to (reportId, tenantId)
        Report errRep = new Report();
        errRep.setTenantId(t1.getId());
        errRep.setReferenceMonth("2024-05");
        errRep.setStatus("PENDING");
        errRep = reportRepository.save(errRep);

        Report otherTenantRep = new Report();
        otherTenantRep.setTenantId(t2.getId());
        otherTenantRep.setReferenceMonth("2024-05");
        otherTenantRep.setStatus("PENDING");
        otherTenantRep = reportRepository.save(otherTenantRep);

        // Passing invalid referenceMonth directly triggers exception inside generateMonthlyReport
        reportService.generateMonthlyReport(errRep.getId(), t1.getId(), "INVALID-MONTH");
        assertThat(reportRepository.findById(errRep.getId()).orElseThrow().getStatus()).isEqualTo("ERROR");
        assertThat(reportRepository.findById(otherTenantRep.getId()).orElseThrow().getStatus()).isEqualTo("PENDING");
    }

    private Report awaitReportStatus(long reportId, String expectedStatus) throws InterruptedException {
        long deadline = System.currentTimeMillis() + 10_000;
        Report last = null;
        while (System.currentTimeMillis() < deadline) {
            last = reportRepository.findById(reportId).orElseThrow();
            if (expectedStatus.equals(last.getStatus()) || "ERROR".equals(last.getStatus())) {
                return last;
            }
            Thread.sleep(50);
        }
        return last;
    }

    private Invoice makeInvoice(Long tenantId, String num, double val, String status, boolean sim,
                                LocalDateTime issueDate, LocalDateTime createdAt) {
        Invoice inv = new Invoice();
        inv.setTenantId(tenantId);
        inv.setInvoiceNumber(num);
        inv.setTotalValue(val);
        inv.setStatus(status);
        inv.setIsSimulated(sim);
        inv.setIssueDate(issueDate);
        inv.setCreatedAt(createdAt);
        return invoiceRepository.save(inv);
    }
}
