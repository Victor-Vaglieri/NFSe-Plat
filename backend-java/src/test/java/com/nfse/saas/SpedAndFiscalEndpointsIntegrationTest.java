package com.nfse.saas;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.nfse.saas.models.app.Invoice;
import com.nfse.saas.models.auth.Tenant;
import com.nfse.saas.models.auth.User;
import com.nfse.saas.support.AlembicTestHelper;
import com.nfse.saas.support.BaseJavaIntegrationTest;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.http.MediaType;
import org.springframework.test.web.servlet.MvcResult;

import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.time.LocalDateTime;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.patch;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.put;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.header;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

class SpedAndFiscalEndpointsIntegrationTest extends BaseJavaIntegrationTest {

    @Autowired
    private ObjectMapper objectMapper;

    @Test
    void tenantFiscalSettingsRbacValidationAndCrossTenantIsolation() throws Exception {
        Tenant tenantA = createTenant("EMPRESA EXEMPLO SERVICOS LTDA", "11222333000181", true);
        Tenant tenantB = createTenant("OUTRA EMPRESA LTDA", "11444777000161", true);

        User adminA = createUser(tenantA.getId(), "admin-a@h2.test", "Pass12345!", "TENANT_ADMIN", true, false);
        User memberA = createUser(tenantA.getId(), "member-a@h2.test", "Pass12345!", "MEMBER", true, false);
        User superB = createUser(tenantB.getId(), "super-b@h2.test", "Pass12345!", "MEMBER", true, true);

        String adminTok = bearerTokenFor(adminA);
        String memberTok = bearerTokenFor(memberA);
        String superBTok = bearerTokenFor(superB);

        // MEMBER -> 403 on GET & PUT
        mockMvc.perform(get("/api/v1/tenant/fiscal-settings").header("Authorization", memberTok))
                .andExpect(status().isForbidden());
        mockMvc.perform(put("/api/v1/tenant/fiscal-settings")
                        .header("Authorization", memberTok)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(objectMapper.writeValueAsString(validFiscalPayload())))
                .andExpect(status().isForbidden());

        // TENANT_ADMIN -> 200 GET & PUT
        mockMvc.perform(get("/api/v1/tenant/fiscal-settings").header("Authorization", adminTok))
                .andExpect(status().isOk());

        // Reject CPRB, IND_ATIV=3, financial institution, invalid UF, email > 50 chars -> 422
        Map<String, Object> cprbPayload = validFiscalPayload();
        cprbPayload.put("cprb_enabled", true);
        mockMvc.perform(put("/api/v1/tenant/fiscal-settings")
                        .header("Authorization", adminTok)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(objectMapper.writeValueAsString(cprbPayload)))
                .andExpect(status().isUnprocessableEntity());

        Map<String, Object> indAtiv3 = validFiscalPayload();
        indAtiv3.put("ind_ativ", "3");
        mockMvc.perform(put("/api/v1/tenant/fiscal-settings")
                        .header("Authorization", adminTok)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(objectMapper.writeValueAsString(indAtiv3)))
                .andExpect(status().isUnprocessableEntity());

        // Blank, whitespace, explicit null, non-string, and unsupported ind_ativ values MUST return 422 and never persist
        for (Object badIndAtiv : new Object[]{"", "   ", "\t\n", null, 1, true, "0", "2", "4", "11", "abc"}) {
            Map<String, Object> badIndAtivPayload = validFiscalPayload();
            badIndAtivPayload.put("ind_ativ", badIndAtiv);
            MvcResult badRes = mockMvc.perform(put("/api/v1/tenant/fiscal-settings")
                            .header("Authorization", adminTok)
                            .contentType(MediaType.APPLICATION_JSON)
                            .content(objectMapper.writeValueAsString(badIndAtivPayload)))
                    .andExpect(status().isUnprocessableEntity())
                    .andReturn();
            JsonNode errRoot = objectMapper.readTree(badRes.getResponse().getContentAsString());
            assertThat(errRoot.path("detail").path("errors").toString()).contains("\"ind_ativ\"");
        }
        assertThat(tenantRepository.findById(tenantA.getId()).orElseThrow().getIndAtiv()).isEqualTo("1");

        // Omitting ind_ativ defaults cleanly to "1"
        Map<String, Object> omittedIndAtiv = validFiscalPayload();
        omittedIndAtiv.remove("ind_ativ");
        MvcResult omittedRes = mockMvc.perform(put("/api/v1/tenant/fiscal-settings")
                        .header("Authorization", adminTok)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(objectMapper.writeValueAsString(omittedIndAtiv)))
                .andExpect(status().isOk())
                .andReturn();
        assertThat(objectMapper.readTree(omittedRes.getResponse().getContentAsString()).get("ind_ativ").asText())
                .isEqualTo("1");

        Map<String, Object> finInst = validFiscalPayload();
        finInst.put("is_financial_institution", true);
        mockMvc.perform(put("/api/v1/tenant/fiscal-settings")
                        .header("Authorization", adminTok)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(objectMapper.writeValueAsString(finInst)))
                .andExpect(status().isUnprocessableEntity());

        Map<String, Object> longEmail = validFiscalPayload();
        longEmail.put("accountant_email", "a".repeat(42) + "@example.com"); // > 50 chars
        mockMvc.perform(put("/api/v1/tenant/fiscal-settings")
                        .header("Authorization", adminTok)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(objectMapper.writeValueAsString(longEmail)))
                .andExpect(status().isUnprocessableEntity());

        // Valid PUT updates ONLY tenantA (tenant_id override ignored)
        Map<String, Object> valid = validFiscalPayload();
        valid.put("tenant_id", tenantB.getId());
        MvcResult putRes = mockMvc.perform(put("/api/v1/tenant/fiscal-settings")
                        .header("Authorization", adminTok)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(objectMapper.writeValueAsString(valid)))
                .andExpect(status().isOk())
                .andReturn();
        JsonNode savedA = objectMapper.readTree(putRes.getResponse().getContentAsString());
        assertThat(savedA.get("id").asLong()).isEqualTo(tenantA.getId());
        assertThat(savedA.get("uf").asText()).isEqualTo("SP");
        assertThat(savedA.get("pis_darf_cod_rec").asText()).isEqualTo("810902");

        // is_superuser on Tenant B -> 200 and Tenant B was NOT mutated by Tenant A's PUT
        MvcResult getB = mockMvc.perform(get("/api/v1/tenant/fiscal-settings").header("Authorization", superBTok))
                .andExpect(status().isOk())
                .andReturn();
        JsonNode nodeB = objectMapper.readTree(getB.getResponse().getContentAsString());
        assertThat(nodeB.get("id").asLong()).isEqualTo(tenantB.getId());
        assertThat(nodeB.get("uf").isNull()).isTrue();
    }

    @Test
    void invoiceFiscalPatchPartialUpdateClearDependentsSimuladaRejectionAndEndToEndSped() throws Exception {
        Tenant tenant = createTenant("EMPRESA EXEMPLO SERVICOS LTDA", "19131243000197", true);
        Tenant otherTenant = createTenant("OTHER H2 LTDA", "27865757000102", true);
        User admin = createUser(tenant.getId(), "e2e-admin@h2.test", "Pass12345!", "TENANT_ADMIN", true, false);
        User otherUser = createUser(otherTenant.getId(), "e2e-other@h2.test", "Pass12345!", "TENANT_ADMIN", true, false);
        String adminTok = bearerTokenFor(admin);
        String otherTok = bearerTokenFor(otherUser);

        // Configure tenant fiscal settings via API
        mockMvc.perform(put("/api/v1/tenant/fiscal-settings")
                        .header("Authorization", adminTok)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(objectMapper.writeValueAsString(validFiscalPayload())))
                .andExpect(status().isOk());

        // Create eligible invoice + simulated invoice
        Invoice inv = new Invoice();
        inv.setTenantId(tenant.getId());
        inv.setInvoiceNumber("NF-2024-001");
        inv.setTotalValue(1000.0);
        inv.setDescription("CONSULTORIA EM ENGENHARIA");
        inv.setStatus("PROCESSADO");
        inv.setIsSimulated(false);
        inv = invoiceRepository.save(inv);

        Invoice simInv = new Invoice();
        simInv.setTenantId(tenant.getId());
        simInv.setInvoiceNumber("SIM-2024-001");
        simInv.setTotalValue(9999.0);
        simInv.setIssueDate(LocalDateTime.of(2024, 2, 15, 10, 0));
        simInv.setStatus("SIMULADA");
        simInv.setIsSimulated(true);
        simInv = invoiceRepository.save(simInv);

        // Cross-tenant PATCH -> 404
        mockMvc.perform(patch("/api/v1/invoices/" + inv.getId() + "/fiscal-data")
                        .header("Authorization", otherTok)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"cod_item\":\"SRV001\"}"))
                .andExpect(status().isNotFound());

        // SIMULADA PATCH -> 422
        mockMvc.perform(patch("/api/v1/invoices/" + simInv.getId() + "/fiscal-data")
                        .header("Authorization", adminTok)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"cod_item\":\"SRV001\"}"))
                .andExpect(status().isUnprocessableEntity());

        // Invalid issue_date types (number/bool) -> 422
        mockMvc.perform(patch("/api/v1/invoices/" + inv.getId() + "/fiscal-data")
                        .header("Authorization", adminTok)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"issue_date\": 20240210}"))
                .andExpect(status().isUnprocessableEntity());

        // First PATCH sets fiscal fields + B2B participant + explicit issue_date
        Map<String, Object> patch1 = new LinkedHashMap<>();
        patch1.put("issue_date", "2024-02-10");
        patch1.put("cod_item", "SRV001");
        patch1.put("cod_lst", "01.01");
        patch1.put("cst_pis", "01");
        patch1.put("cst_cofins", "01");
        patch1.put("aliq_pis", 0.65);
        patch1.put("aliq_cofins", 3.0);
        patch1.put("vl_bc_pis", 1000.0);
        patch1.put("vl_bc_cofins", 1000.0);
        patch1.put("vl_iss", 50.0);
        patch1.put("recipient_cnpj", "11.444.777/0001-61");
        patch1.put("recipient_name", "CLIENTE TOMADOR B2B LTDA");
        patch1.put("recipient_cod_pais", "01058");
        patch1.put("recipient_cod_mun", "3550308");
        patch1.put("recipient_address", "AV PAULISTA 1000");

        MvcResult p1Res = mockMvc.perform(patch("/api/v1/invoices/" + inv.getId() + "/fiscal-data")
                        .header("Authorization", adminTok)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(objectMapper.writeValueAsString(patch1)))
                .andExpect(status().isOk())
                .andReturn();
        JsonNode p1Json = objectMapper.readTree(p1Res.getResponse().getContentAsString());
        assertThat(p1Json.get("recipient_cnpj").asText()).isEqualTo("11444777000161");

        // Second partial PATCH omits participant fields -> keeps them untouched!
        mockMvc.perform(patch("/api/v1/invoices/" + inv.getId() + "/fiscal-data")
                        .header("Authorization", adminTok)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"vl_iss\": 55.0}"))
                .andExpect(status().isOk());
        Invoice afterPartial = invoiceRepository.findById(inv.getId()).orElseThrow();
        assertThat(afterPartial.getVlIss()).isEqualTo(55.0);
        assertThat(afterPartial.getRecipientName()).isEqualTo("CLIENTE TOMADOR B2B LTDA");

        // Third PATCH sets explicit recipient_cnpj: null -> clears dependent participant fields!
        Map<String, Object> clearParticipant = new HashMap<>();
        clearParticipant.put("recipient_cnpj", null);
        MvcResult clearedRes = mockMvc.perform(patch("/api/v1/invoices/" + inv.getId() + "/fiscal-data")
                        .header("Authorization", adminTok)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(objectMapper.writeValueAsString(clearParticipant)))
                .andExpect(status().isOk())
                .andReturn();
        JsonNode clearedJson = objectMapper.readTree(clearedRes.getResponse().getContentAsString());
        assertThat(clearedJson.get("recipient_cnpj").isNull()).isTrue();
        assertThat(clearedJson.get("recipient_name").isNull()).isTrue();
        assertThat(clearedJson.get("recipient_address").isNull()).isTrue();

        // Restore B2B participant and call GET /api/v1/reports/sped/2024-02 -> 200 + nosniff + excludes SIMULADA
        mockMvc.perform(patch("/api/v1/invoices/" + inv.getId() + "/fiscal-data")
                        .header("Authorization", adminTok)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(objectMapper.writeValueAsString(patch1)))
                .andExpect(status().isOk());

        MvcResult spedRes = mockMvc.perform(get("/api/v1/reports/sped/2024-02")
                        .header("Authorization", adminTok))
                .andExpect(status().isOk())
                .andExpect(header().string("X-Content-Type-Options", "nosniff"))
                .andExpect(header().string("Content-Disposition", "attachment; filename=\"SPED_" + tenant.getId() + "_2024-02.txt\""))
                .andReturn();

        String spedContent = spedRes.getResponse().getContentAsString(StandardCharsets.UTF_8);
        assertThat(spedContent).startsWith("|0000|006|0|||01022024|29022024|");
        assertThat(spedContent).contains("|0150|11444777000161|CLIENTE TOMADOR B2B LTDA|01058|");
        assertThat(spedContent).contains("|M205|12|810902|6,50|");
        assertThat(spedContent).contains("|M605|12|217201|30,00|");
        assertThat(spedContent).doesNotContain("SIM-2024-001");
        assertThat(spedContent).doesNotEndWith("\r\n");
    }

    private Map<String, Object> validFiscalPayload() {
        Map<String, Object> m = new LinkedHashMap<>();
        m.put("uf", "SP");
        m.put("cod_mun", "3550308");
        m.put("inscricao_municipal", "98765432");
        m.put("inscricao_estadual", "123456789012");
        m.put("suframa", null);
        m.put("tax_regime", "LUCRO_PRESUMIDO");
        m.put("ind_ativ", "1");
        m.put("cprb_enabled", false);
        m.put("is_financial_institution", false);
        m.put("accountant_name", "MARIA CONTADORA");
        m.put("accountant_cpf", "52998224725");
        m.put("accountant_crc", "1SP123456/O-0");
        m.put("accountant_cnpj", "11444777000161");
        m.put("accountant_phone", "11988887777");
        m.put("accountant_email", "maria@contabilidade.com.br");
        m.put("accountant_cod_mun", "3550308");
        m.put("pis_darf_cod_rec", "810902");
        m.put("cofins_darf_cod_rec", "217201");
        return m;
    }
}
