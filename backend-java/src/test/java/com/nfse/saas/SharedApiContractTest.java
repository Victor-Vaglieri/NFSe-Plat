package com.nfse.saas;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.nfse.saas.models.app.Invoice;
import com.nfse.saas.models.auth.Tenant;
import com.nfse.saas.models.auth.User;
import com.nfse.saas.support.AlembicTestHelper;
import com.nfse.saas.support.BaseJavaIntegrationTest;
import org.apache.pdfbox.pdmodel.PDDocument;
import org.apache.pdfbox.pdmodel.PDPage;
import org.apache.pdfbox.pdmodel.PDPageContentStream;
import org.apache.pdfbox.pdmodel.font.PDType1Font;
import org.apache.pdfbox.pdmodel.font.Standard14Fonts;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.http.MediaType;
import org.springframework.mock.web.MockMultipartFile;
import org.springframework.test.web.servlet.MvcResult;

import javax.imageio.ImageIO;
import java.awt.image.BufferedImage;
import java.io.ByteArrayOutputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.LocalDateTime;
import java.util.LinkedHashMap;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.multipart;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.patch;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.put;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.header;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

class SharedApiContractTest extends BaseJavaIntegrationTest {

    @Autowired
    private ObjectMapper objectMapper;

    private JsonNode loadSharedContract() throws Exception {
        Path contractPath = AlembicTestHelper.resolveBackendPythonDir()
                .getParent()
                .resolve("contracts")
                .resolve("api-contract.json")
                .normalize();
        assertThat(Files.exists(contractPath))
                .as("Shared contract fixture must exist at %s", contractPath)
                .isTrue();
        return objectMapper.readTree(Files.readString(contractPath, StandardCharsets.UTF_8));
    }

    private static byte[] createValidPdf(String text) throws Exception {
        try (PDDocument doc = new PDDocument(); ByteArrayOutputStream out = new ByteArrayOutputStream()) {
            PDPage page = new PDPage();
            doc.addPage(page);
            try (PDPageContentStream cs = new PDPageContentStream(doc, page)) {
                cs.beginText();
                cs.setFont(new PDType1Font(Standard14Fonts.FontName.HELVETICA), 12);
                cs.newLineAtOffset(50, 700);
                for (String line : text.split("\n")) {
                    cs.showText(line);
                    cs.newLineAtOffset(0, -16);
                }
                cs.endText();
            }
            doc.save(out);
            return out.toByteArray();
        }
    }

    private static byte[] createValidPng() throws Exception {
        BufferedImage img = new BufferedImage(16, 16, BufferedImage.TYPE_INT_RGB);
        try (ByteArrayOutputStream out = new ByteArrayOutputStream()) {
            ImageIO.write(img, "png", out);
            return out.toByteArray();
        }
    }

    private static Map<String, Object> validFiscalSettingsPayload() {
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("uf", "SP");
        body.put("cod_mun", "3550308");
        body.put("inscricao_municipal", "987654");
        body.put("inscricao_estadual", "123456789");
        body.put("suframa", null);
        body.put("tax_regime", "LUCRO_PRESUMIDO");
        body.put("ind_ativ", "1");
        body.put("cprb_enabled", false);
        body.put("is_financial_institution", false);
        body.put("accountant_name", "Maria Contadora");
        body.put("accountant_cpf", "52998224725");
        body.put("accountant_crc", "1SP123456/O-1");
        body.put("accountant_cnpj", "11444777000161");
        body.put("accountant_phone", "11988887777");
        body.put("accountant_email", "maria@contabil.com.br");
        body.put("accountant_cod_mun", "3550308");
        body.put("pis_darf_cod_rec", "810902");
        body.put("cofins_darf_cod_rec", "217201");
        return body;
    }

    @Test
    void bearerLoginUploadsOsMultipartContractIsoDateAndAuthenticatedDownloadsMatchContract() throws Exception {
        JsonNode contract = loadSharedContract();
        Tenant tenant = createTenant("Contract Java Org", "11222333000181", true);
        createUser(tenant.getId(), "contract-java@empresa.com", "StrongPass123!", "TENANT_ADMIN", true, false);

        // 1. Bearer login returns access_token JSON and NO Set-Cookie
        String loginPath = "/api/v1" + contract.at("/authModes/bearer/login/path").asText();
        MvcResult loginRes = mockMvc.perform(post(loginPath)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(objectMapper.writeValueAsString(Map.of(
                                "email", "contract-java@empresa.com",
                                "password", "StrongPass123!"
                        ))))
                .andExpect(status().isOk())
                .andReturn();
        assertThat(loginRes.getResponse().getHeaders("Set-Cookie")).isEmpty();
        String jwt = objectMapper.readTree(loginRes.getResponse().getContentAsString()).get("access_token").asText();
        assertThat(jwt).isNotBlank();
        String authHeader = "Bearer " + jwt;

        // 2. Contract creation accepts ISO LocalDateTime YYYY-MM-DDTHH:MM:SS
        MvcResult contractRes = mockMvc.perform(post("/api/v1/contracts/")
                        .header("Authorization", authHeader)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(objectMapper.writeValueAsString(Map.of(
                                "client_name", "ACME Java",
                                "client_cnpj", "11444777000161",
                                "total_value", 3000.0,
                                "start_date", "2026-05-10T00:00:00"
                        ))))
                .andExpect(status().isOk())
                .andReturn();
        long contractId = objectMapper.readTree(contractRes.getResponse().getContentAsString()).get("id").asLong();

        // 3. Service Order multipart upload + authenticated PNG download with nosniff
        String osPath = contract.at("/uploads/serviceOrder/path").asText();
        MockMultipartFile pngFile = new MockMultipartFile("file", "anexo.png", "image/png", createValidPng());
        MvcResult osRes = mockMvc.perform(multipart(osPath)
                        .file(pngFile)
                        .param("contract_id", String.valueOf(contractId))
                        .param("description", "Consultoria")
                        .param("value", "750.0")
                        .header("Authorization", authHeader))
                .andExpect(status().isOk())
                .andReturn();
        JsonNode osJson = objectMapper.readTree(osRes.getResponse().getContentAsString());
        assertThat(osJson.get("status").asText()).isEqualTo("PENDING");
        long osId = osJson.get("id").asLong();

        mockMvc.perform(get("/api/v1/service-orders/" + osId + "/file").header("Authorization", authHeader))
                .andExpect(status().isOk())
                .andExpect(header().string("X-Content-Type-Options", "nosniff"))
                .andExpect(header().string("Content-Type", MediaType.IMAGE_PNG_VALUE));

        // 4. Invoice upload: canonical path (no trailing slash) succeeds for PDF, trailing slash -> 404, .xml -> 415
        String uploadPath = contract.at("/uploads/invoice/path").asText();
        byte[] pdfBytes = createValidPdf("NOTA FISCAL N 54321\nCNPJ 11.222.333/0001-81\n10/05/2026\n1.500,00");

        mockMvc.perform(multipart(uploadPath + "/")
                        .file(new MockMultipartFile("file", "nota.pdf", "application/pdf", pdfBytes))
                        .header("Authorization", authHeader))
                .andExpect(status().isNotFound());

        mockMvc.perform(multipart(uploadPath)
                        .file(new MockMultipartFile("file", "nota.xml", "application/xml", "<nfse/>".getBytes(StandardCharsets.UTF_8)))
                        .header("Authorization", authHeader))
                .andExpect(status().isUnsupportedMediaType());

        MvcResult uploadRes = mockMvc.perform(multipart(uploadPath)
                        .file(new MockMultipartFile("file", "nota.pdf", "application/pdf", pdfBytes))
                        .header("Authorization", authHeader))
                .andExpect(status().isOk())
                .andReturn();
        long invId = objectMapper.readTree(uploadRes.getResponse().getContentAsString()).get("invoice_id").asLong();

        // 5. Paginated invoice list returns X-Total-Count, authenticated PDF download returns nosniff, /uploads/* rejected
        mockMvc.perform(get("/api/v1/invoices/?limit=50&offset=0").header("Authorization", authHeader))
                .andExpect(status().isOk())
                .andExpect(header().exists("X-Total-Count"));

        mockMvc.perform(get("/api/v1/invoices/" + invId + "/file").header("Authorization", authHeader))
                .andExpect(status().isOk())
                .andExpect(header().string("X-Content-Type-Options", "nosniff"));

        MvcResult publicUploadsRes = mockMvc.perform(get(contract.at("/downloads/forbiddenPrefix").asText() + "secret.pdf"))
                .andReturn();
        assertThat(publicUploadsRes.getResponse().getStatus()).isIn(401, 404);
    }

    @Test
    void tenantFiscalSettingsInvoiceFiscalPatchAndSpedEnvelopeMatchContract() throws Exception {
        JsonNode contract = loadSharedContract();
        Tenant tenantA = createTenant("Contract Fiscal A", "19131243000197", true);
        Tenant tenantB = createTenant("Contract Fiscal B", "27865757000102", true);

        User adminA = createUser(tenantA.getId(), "contract-fa@empresa.com", "StrongPass123!", "TENANT_ADMIN", true, false);
        User memberA = createUser(tenantA.getId(), "contract-fm@empresa.com", "StrongPass123!", "MEMBER", true, false);
        User adminB = createUser(tenantB.getId(), "contract-fb@empresa.com", "StrongPass123!", "TENANT_ADMIN", true, false);

        String adminATok = bearerTokenFor(adminA);
        String memberATok = bearerTokenFor(memberA);
        String adminBTok = bearerTokenFor(adminB);

        String fsGet = contract.at("/tenantFiscalSettings/routes/get").asText();
        String fsPut = contract.at("/tenantFiscalSettings/routes/put").asText();
        int nonAdminStatus = contract.at("/tenantFiscalSettings/nonAdminStatus").asInt();

        // MEMBER -> 403
        mockMvc.perform(get(fsGet).header("Authorization", memberATok))
                .andExpect(status().is(nonAdminStatus));
        mockMvc.perform(put(fsPut)
                        .header("Authorization", memberATok)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(objectMapper.writeValueAsString(validFiscalSettingsPayload())))
                .andExpect(status().is(nonAdminStatus));

        // H2 scope violation -> 422 structured envelope
        Map<String, Object> badH2 = validFiscalSettingsPayload();
        badH2.put("tax_regime", "SIMPLES_NACIONAL");
        badH2.put("cprb_enabled", true);
        MvcResult h2Err = mockMvc.perform(put(fsPut)
                        .header("Authorization", adminATok)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(objectMapper.writeValueAsString(badH2)))
                .andExpect(status().isUnprocessableEntity())
                .andReturn();
        assertThat(objectMapper.readTree(h2Err.getResponse().getContentAsString()).at("/detail/errors").isArray()).isTrue();

        // Valid PUT updates Tenant A only
        Map<String, Object> validPut = validFiscalSettingsPayload();
        validPut.put("tenant_id", tenantB.getId());
        MvcResult okPut = mockMvc.perform(put(fsPut)
                        .header("Authorization", adminATok)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(objectMapper.writeValueAsString(validPut)))
                .andExpect(status().isOk())
                .andReturn();
        assertThat(objectMapper.readTree(okPut.getResponse().getContentAsString()).get("id").asLong()).isEqualTo(tenantA.getId());

        // Seed eligible + SIMULADA invoice in Tenant A
        Invoice inv = new Invoice();
        inv.setTenantId(tenantA.getId());
        inv.setInvoiceNumber("NF-J-100");
        inv.setTotalValue(1000.0);
        inv.setStatus("PROCESSADO");
        inv.setIsSimulated(false);
        inv = invoiceRepository.save(inv);

        Invoice sim = new Invoice();
        sim.setTenantId(tenantA.getId());
        sim.setInvoiceNumber("SIM-J-100");
        sim.setTotalValue(500.0);
        sim.setIssueDate(LocalDateTime.of(2026, 5, 10, 0, 0));
        sim.setStatus("SIMULADA");
        sim.setIsSimulated(true);
        sim = invoiceRepository.save(sim);

        // SIMULADA -> 422
        mockMvc.perform(patch("/api/v1/invoices/" + sim.getId() + "/fiscal-data")
                        .header("Authorization", adminATok)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"cst_pis\":\"01\"}"))
                .andExpect(status().is(contract.at("/invoiceFiscalData/simulatedBlockedStatus").asInt()));

        // B2B 0150 update + atomic recipient_cnpj: null clear
        Map<String, Object> b2bPatch = new LinkedHashMap<>();
        b2bPatch.put("issue_date", "2026-05-10");
        b2bPatch.put("cst_pis", "01");
        b2bPatch.put("cst_cofins", "01");
        b2bPatch.put("aliq_pis", 0.65);
        b2bPatch.put("aliq_cofins", 3.0);
        b2bPatch.put("recipient_cnpj", "11444777000161");
        b2bPatch.put("recipient_name", "Tomador Java SA");
        b2bPatch.put("recipient_cod_pais", contract.at("/invoiceFiscalData/b2bParticipant/requiredCodPais").asText());
        b2bPatch.put("recipient_cod_mun", "3550308");
        b2bPatch.put("recipient_address", "Av Paulista 1000");

        mockMvc.perform(patch("/api/v1/invoices/" + inv.getId() + "/fiscal-data")
                        .header("Authorization", adminATok)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(objectMapper.writeValueAsString(b2bPatch)))
                .andExpect(status().isOk());

        MvcResult clearRes = mockMvc.perform(patch("/api/v1/invoices/" + inv.getId() + "/fiscal-data")
                        .header("Authorization", adminATok)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"recipient_cnpj\":null}"))
                .andExpect(status().isOk())
                .andReturn();
        JsonNode cleared = objectMapper.readTree(clearRes.getResponse().getContentAsString());
        assertThat(cleared.get("recipient_cnpj").isNull()).isTrue();
        assertThat(cleared.get("recipient_name").isNull()).isTrue();

        // Cross-tenant PATCH -> 404 & Tenant B fiscal settings untouched
        mockMvc.perform(patch("/api/v1/invoices/" + inv.getId() + "/fiscal-data")
                        .header("Authorization", adminBTok)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"cst_pis\":\"01\"}"))
                .andExpect(status().is(contract.at("/invoiceFiscalData/crossTenantStatus").asInt()));

        MvcResult getB = mockMvc.perform(get(fsGet).header("Authorization", adminBTok))
                .andExpect(status().isOk())
                .andReturn();
        assertThat(objectMapper.readTree(getB.getResponse().getContentAsString()).get("uf").isNull()).isTrue();

        // SPED 2027-01 -> 422 structured envelope
        MvcResult spedErr = mockMvc.perform(get("/api/v1/reports/sped/2027-01").header("Authorization", adminATok))
                .andExpect(status().isUnprocessableEntity())
                .andReturn();
        assertThat(objectMapper.readTree(spedErr.getResponse().getContentAsString()).at("/detail/errors").isArray()).isTrue();
    }
}
