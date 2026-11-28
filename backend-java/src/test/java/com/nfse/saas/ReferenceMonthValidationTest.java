package com.nfse.saas;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.nfse.saas.models.auth.Tenant;
import com.nfse.saas.models.auth.User;
import com.nfse.saas.support.BaseJavaIntegrationTest;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.http.MediaType;
import org.springframework.test.web.servlet.MvcResult;

import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashMap;
import java.util.Map;
import java.util.stream.Stream;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

class ReferenceMonthValidationTest extends BaseJavaIntegrationTest {

    @Autowired
    private ObjectMapper objectMapper;

    private String authHeader;

    @BeforeEach
    void setUpUser() {
        reportRepository.deleteAll();
        User u = userRepository.findByEmail("month@m7.test").orElseGet(() -> {
            Tenant t = new Tenant();
            t.setName("EMPRESA MES VALIDO LTDA");
            t.setCnpj("11222333000181");
            t.setIsActive(true);
            t.setUf("SP");
            t.setCodMun("3550308");
            t.setTaxRegime("LUCRO_PRESUMIDO");
            t.setIndAtiv("1");
            t.setCprbEnabled(false);
            t.setAccountantName("MARIA CONTADORA");
            t.setAccountantCpf("52998224725");
            t.setAccountantCrc("1SP123456/O-0");
            t = tenantRepository.save(t);
            return createUser(t.getId(), "month@m7.test", "Pass12345!", "TENANT_ADMIN", true, false);
        });
        authHeader = bearerTokenFor(u);
    }

    @ParameterizedTest
    @ValueSource(strings = {"2000-01", "2024-02", "2026-12", "2100-12"})
    void validReferenceMonthsSucceedOnReportsAndSpedEnforces2026Horizon(String month) throws Exception {
        mockMvc.perform(post("/api/v1/reports/")
                        .header("Authorization", authHeader)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(objectMapper.writeValueAsString(Map.of("reference_month", month))))
                .andExpect(status().isOk());

        if ("2100-12".equals(month)) {
            mockMvc.perform(get("/api/v1/reports/sped/" + month)
                            .header("Authorization", authHeader))
                    .andExpect(status().isUnprocessableEntity());
        } else {
            mockMvc.perform(get("/api/v1/reports/sped/" + month)
                            .header("Authorization", authHeader))
                    .andExpect(status().isOk());
        }
    }

    @ParameterizedTest
    @ValueSource(strings = {"2026-9", "09-2026", "2026", "invalid", "2026-00", "2026-13", "1999-12", "2101-01", ""})
    void invalidReferenceMonthsReturnStructured422WithZeroSideEffects(String badMonth) throws Exception {
        long filesBefore = countUploadFiles();

        MvcResult reportRes = mockMvc.perform(post("/api/v1/reports/")
                        .header("Authorization", authHeader)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(objectMapper.writeValueAsString(Map.of("reference_month", badMonth))))
                .andExpect(status().isUnprocessableEntity())
                .andReturn();

        assertStructuredReferenceMonthError(reportRes.getResponse().getContentAsString());

        if (!badMonth.isEmpty()) {
            MvcResult spedRes = mockMvc.perform(get("/api/v1/reports/sped/" + badMonth)
                            .header("Authorization", authHeader))
                    .andExpect(status().isUnprocessableEntity())
                    .andReturn();
            assertStructuredReferenceMonthError(spedRes.getResponse().getContentAsString());
        }

        assertThat(reportRepository.count()).isZero();
        assertThat(countUploadFiles()).isEqualTo(filesBefore);
    }

    @Test
    void nullReferenceMonthReturnsStructured422WithZeroSideEffects() throws Exception {
        long filesBefore = countUploadFiles();
        Map<String, Object> body = new HashMap<>();
        body.put("reference_month", null);

        MvcResult reportRes = mockMvc.perform(post("/api/v1/reports/")
                        .header("Authorization", authHeader)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(objectMapper.writeValueAsString(body)))
                .andExpect(status().isUnprocessableEntity())
                .andReturn();

        assertStructuredReferenceMonthError(reportRes.getResponse().getContentAsString());
        assertThat(reportRepository.count()).isZero();
        assertThat(countUploadFiles()).isEqualTo(filesBefore);
    }

    private void assertStructuredReferenceMonthError(String responseBody) throws Exception {
        JsonNode root = objectMapper.readTree(responseBody);
        JsonNode detail = root.get("detail");
        assertThat(detail).isNotNull();
        assertThat(detail.get("message").asText()).isNotBlank();
        JsonNode errors = detail.get("errors");
        assertThat(errors).isNotNull();
        assertThat(errors.isArray()).isTrue();
        assertThat(errors.size()).isGreaterThanOrEqualTo(1);
        assertThat(errors.get(0).get("field").asText()).isEqualTo("reference_month");
        assertThat(errors.get(0).get("reason").asText()).isNotBlank();
    }

    private long countUploadFiles() throws Exception {
        if (!Files.exists(uploadDirPath)) {
            return 0;
        }
        try (Stream<Path> s = Files.walk(uploadDirPath)) {
            return s.filter(Files::isRegularFile).count();
        }
    }
}
