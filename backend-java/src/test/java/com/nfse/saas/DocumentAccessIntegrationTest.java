package com.nfse.saas;

import com.nfse.saas.models.app.Contract;
import com.nfse.saas.models.app.Invoice;
import com.nfse.saas.models.app.Report;
import com.nfse.saas.models.app.ServiceOrder;
import com.nfse.saas.models.auth.Tenant;
import com.nfse.saas.models.auth.User;
import com.nfse.saas.support.BaseJavaIntegrationTest;
import org.junit.jupiter.api.Test;
import org.springframework.test.web.servlet.MvcResult;

import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.header;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

class DocumentAccessIntegrationTest extends BaseJavaIntegrationTest {

    @Test
    void publicUploadsPathNeverServesFileBytes() throws Exception {
        Tenant tenant = createTenant("Uploads Test Tenant", "11222333000181", true);
        User user = createUser(tenant.getId(), "uploads@h1.test", "Pass12345!", "MEMBER", true, false);
        String token = bearerTokenFor(user);

        Path secretFile = uploadDirPath.resolve("leaked_secret.pdf");
        Files.write(secretFile, "%PDF-1.4 SECRET_BYTES".getBytes(StandardCharsets.UTF_8));

        // Anonymous request -> 401 or 404, never 200
        MvcResult anon = mockMvc.perform(get("/uploads/leaked_secret.pdf")).andReturn();
        assertThat(anon.getResponse().getStatus()).isIn(401, 404);
        assertThat(anon.getResponse().getContentAsString()).doesNotContain("SECRET_BYTES");

        // Authenticated request -> 404 (static resource handler removed!)
        MvcResult authed = mockMvc.perform(get("/uploads/leaked_secret.pdf")
                        .header("Authorization", token))
                .andReturn();
        assertThat(authed.getResponse().getStatus()).isEqualTo(404);
        assertThat(authed.getResponse().getContentAsString()).doesNotContain("SECRET_BYTES");
    }

    @Test
    void allFourDownloadEndpointsEnforceAuthTenantIsolationAndSafeHeaders() throws Exception {
        Tenant tenantA = createTenant("Tenant A H1", "11444777000161", true);
        Tenant tenantB = createTenant("Tenant B H1", "19131243000197", true);
        User userA = createUser(tenantA.getId(), "a@h1.test", "Pass12345!", "MEMBER", true, false);
        User userB = createUser(tenantB.getId(), "b@h1.test", "Pass12345!", "MEMBER", true, false);
        String tokenA = bearerTokenFor(userA);
        String tokenB = bearerTokenFor(userB);

        byte[] pdfBytes = "%PDF-1.4 INVOICE_PDF_CONTENT".getBytes(StandardCharsets.UTF_8);
        byte[] xmlBytes = "<NFSe><Numero>123</Numero></NFSe>".getBytes(StandardCharsets.UTF_8);
        byte[] pngBytes = new byte[]{(byte) 0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A, 0x01, 0x02};
        byte[] reportBytes = "%PDF-1.4 REPORT_PDF_CONTENT".getBytes(StandardCharsets.UTF_8);

        String invPdfKey = "tenant_" + tenantA.getId() + "/invoices/inv_a.pdf";
        String invXmlKey = "tenant_" + tenantA.getId() + "/xml/inv_a.xml";
        String osPngKey = "tenant_" + tenantA.getId() + "/service_orders/os_a.png";
        String repPdfKey = "tenant_" + tenantA.getId() + "/reports/rep_a.pdf";

        writeUploadFile(invPdfKey, pdfBytes);
        writeUploadFile(invXmlKey, xmlBytes);
        writeUploadFile(osPngKey, pngBytes);
        writeUploadFile(repPdfKey, reportBytes);

        Contract contractA = new Contract();
        contractA.setTenantId(tenantA.getId());
        contractA.setClientName("Client A");
        contractA = contractRepository.save(contractA);

        ServiceOrder osA = new ServiceOrder();
        osA.setTenantId(tenantA.getId());
        osA.setContract(contractA);
        osA.setDescription("OS A");
        osA.setValue(100.0);
        osA.setFilePath(osPngKey);
        osA = serviceOrderRepository.save(osA);

        Invoice invA = new Invoice();
        invA.setTenantId(tenantA.getId());
        invA.setInvoiceNumber("NF-H1-1");
        invA.setTotalValue(100.0);
        invA.setStatus("PROCESSADO");
        invA.setFilePath(invPdfKey);
        invA.setXmlFilePath(invXmlKey);
        invA = invoiceRepository.save(invA);

        Report repA = new Report();
        repA.setTenantId(tenantA.getId());
        repA.setReferenceMonth("2024-02");
        repA.setStatus("COMPLETED");
        repA.setFilePath(repPdfKey);
        repA = reportRepository.save(repA);

        String[] urls = {
                "/api/v1/invoices/" + invA.getId() + "/file",
                "/api/v1/invoices/" + invA.getId() + "/xml",
                "/api/v1/service-orders/" + osA.getId() + "/file",
                "/api/v1/reports/" + repA.getId() + "/download"
        };

        // Anonymous -> 401; Tenant B -> 404
        for (String url : urls) {
            mockMvc.perform(get(url)).andExpect(status().isUnauthorized());
            mockMvc.perform(get(url).header("Authorization", tokenB)).andExpect(status().isNotFound());
        }

        // Tenant A owner -> 200 with exact bytes & headers
        MvcResult r1 = mockMvc.perform(get(urls[0]).header("Authorization", tokenA))
                .andExpect(status().isOk())
                .andExpect(header().string("X-Content-Type-Options", "nosniff"))
                .andExpect(header().string("Content-Type", "application/pdf"))
                .andExpect(header().string("Content-Disposition", "inline; filename=\"invoice_" + invA.getId() + ".pdf\""))
                .andReturn();
        assertThat(r1.getResponse().getContentAsByteArray()).isEqualTo(pdfBytes);

        MvcResult r2 = mockMvc.perform(get(urls[1]).header("Authorization", tokenA))
                .andExpect(status().isOk())
                .andExpect(header().string("X-Content-Type-Options", "nosniff"))
                .andExpect(header().string("Content-Type", "application/xml"))
                .andExpect(header().string("Content-Disposition", "attachment; filename=\"invoice_" + invA.getId() + ".xml\""))
                .andReturn();
        assertThat(r2.getResponse().getContentAsByteArray()).isEqualTo(xmlBytes);

        MvcResult r3 = mockMvc.perform(get(urls[2]).header("Authorization", tokenA))
                .andExpect(status().isOk())
                .andExpect(header().string("X-Content-Type-Options", "nosniff"))
                .andExpect(header().string("Content-Type", "image/png"))
                .andExpect(header().string("Content-Disposition", "attachment; filename=\"service_order_" + osA.getId() + ".png\""))
                .andReturn();
        assertThat(r3.getResponse().getContentAsByteArray()).isEqualTo(pngBytes);

        MvcResult r4 = mockMvc.perform(get(urls[3]).header("Authorization", tokenA))
                .andExpect(status().isOk())
                .andExpect(header().string("X-Content-Type-Options", "nosniff"))
                .andExpect(header().string("Content-Type", "application/pdf"))
                .andExpect(header().string("Content-Disposition", "attachment; filename=\"report_2024-02_" + repA.getId() + ".pdf\""))
                .andReturn();
        assertThat(r4.getResponse().getContentAsByteArray()).isEqualTo(reportBytes);

        // Cross-tenant listing isolation across contracts, service orders, invoices, and reports
        MvcResult listContractsB = mockMvc.perform(get("/api/v1/contracts/").header("Authorization", tokenB))
                .andExpect(status().isOk()).andReturn();
        assertThat(listContractsB.getResponse().getContentAsString()).isEqualTo("[]");

        MvcResult listOsB = mockMvc.perform(get("/api/v1/service-orders/").header("Authorization", tokenB))
                .andExpect(status().isOk()).andReturn();
        assertThat(listOsB.getResponse().getContentAsString()).isEqualTo("[]");

        MvcResult listInvB = mockMvc.perform(get("/api/v1/invoices/").header("Authorization", tokenB))
                .andExpect(status().isOk()).andReturn();
        assertThat(listInvB.getResponse().getContentAsString()).isEqualTo("[]");

        MvcResult listRepB = mockMvc.perform(get("/api/v1/reports/").header("Authorization", tokenB))
                .andExpect(status().isOk()).andReturn();
        assertThat(listRepB.getResponse().getContentAsString()).isEqualTo("[]");
    }

    private void writeUploadFile(String relativeKey, byte[] content) throws Exception {
        Path dest = uploadDirPath.resolve(relativeKey);
        Files.createDirectories(dest.getParent());
        Files.write(dest, content);
    }
}
