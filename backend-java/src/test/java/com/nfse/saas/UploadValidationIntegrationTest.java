package com.nfse.saas;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.nfse.saas.models.app.Contract;
import com.nfse.saas.models.app.Invoice;
import com.nfse.saas.models.app.ServiceOrder;
import com.nfse.saas.models.auth.Tenant;
import com.nfse.saas.models.auth.User;
import com.nfse.saas.services.PdfExtractionService;
import com.nfse.saas.support.BaseJavaIntegrationTest;
import org.apache.pdfbox.pdmodel.PDDocument;
import org.apache.pdfbox.pdmodel.PDPage;
import org.apache.pdfbox.pdmodel.PDPageContentStream;
import org.apache.pdfbox.pdmodel.font.PDType1Font;
import org.apache.pdfbox.pdmodel.font.Standard14Fonts;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.mock.mockito.SpyBean;
import org.springframework.mock.web.MockMultipartFile;
import org.springframework.test.context.TestPropertySource;
import org.springframework.test.web.servlet.MvcResult;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.stream.Stream;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.doAnswer;
import static org.mockito.Mockito.reset;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.multipart;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@TestPropertySource(properties = {
        "app-config.max-upload-bytes=16384",
        "app-config.max-pdf-pages=2",
        "app-config.ocr-timeout-seconds=1"
})
class UploadValidationIntegrationTest extends BaseJavaIntegrationTest {

    @Autowired
    private ObjectMapper objectMapper;

    @SpyBean
    private PdfExtractionService pdfExtractionService;

    @Test
    void validLowerAndUpperCasePdfAndTraversalFilenameSucceedSafely() throws Exception {
        Tenant tenant = createTenant("Upload OK Tenant", "11222333000181", true);
        User user = createUser(tenant.getId(), "upload-ok@h4.test", "Pass12345!", "MEMBER", true, false);
        String token = bearerTokenFor(user);

        byte[] validPdf = createPdf(1, "NOTA FISCAL N 98765\nCNPJ 11.222.333/0001-81\n10/02/2024\n1.250,00");

        for (String name : new String[]{"nota.pdf", "NOTA_UPPER.PDF", "../../evil.pdf"}) {
            MockMultipartFile mf = new MockMultipartFile("file", name, "application/pdf", validPdf);
            MvcResult res = mockMvc.perform(multipart("/api/v1/invoices/upload")
                            .file(mf)
                            .header("Authorization", token))
                    .andExpect(status().isOk())
                    .andReturn();

            JsonNode json = objectMapper.readTree(res.getResponse().getContentAsString());
            long invId = json.get("invoice_id").asLong();
            assertThat(json.get("download_url").asText()).isEqualTo("/api/v1/invoices/" + invId + "/file");
            assertThat(json.get("extracted_data").get("invoice_number").asText()).isEqualTo("98765");

            Invoice saved = invoiceRepository.findById(invId).orElseThrow();
            assertThat(saved.getFilePath()).matches("^tenant_" + tenant.getId() + "/invoices/[a-f0-9]{32}\\.pdf$");
            assertThat(saved.getFilePath()).doesNotContain("evil").doesNotContain("..");
        }
    }

    @Test
    void invoiceUploadRejectsOversizeNonPdfSpoofedCorruptTooManyPagesAndTimeoutWithZeroArtifacts() throws Exception {
        Tenant tenant = createTenant("Upload Reject Tenant", "11444777000161", true);
        User user = createUser(tenant.getId(), "upload-bad@h4.test", "Pass12345!", "MEMBER", true, false);
        String token = bearerTokenFor(user);

        long initialCount = invoiceRepository.count();
        long initialFiles = countUploadFiles();

        // 1. Oversize -> 413
        byte[] oversize = new byte[20_000];
        System.arraycopy("%PDF-1.4\n".getBytes(StandardCharsets.UTF_8), 0, oversize, 0, 9);
        mockMvc.perform(multipart("/api/v1/invoices/upload")
                        .file(new MockMultipartFile("file", "big.pdf", "application/pdf", oversize))
                        .header("Authorization", token))
                .andExpect(status().isPayloadTooLarge());

        // 2. Non-PDF extensions -> 415
        for (String badName : new String[]{"doc.txt", "virus.exe", "page.html"}) {
            mockMvc.perform(multipart("/api/v1/invoices/upload")
                            .file(new MockMultipartFile("file", badName, "text/plain", "hello".getBytes(StandardCharsets.UTF_8)))
                            .header("Authorization", token))
                    .andExpect(status().isUnsupportedMediaType());
        }

        // 3. Spoofed .pdf with non-PDF magic bytes -> 415
        mockMvc.perform(multipart("/api/v1/invoices/upload")
                        .file(new MockMultipartFile("file", "fake.pdf", "application/pdf", "<html>not a pdf</html>".getBytes(StandardCharsets.UTF_8)))
                        .header("Authorization", token))
                .andExpect(status().isUnsupportedMediaType());

        // 4. Corrupt PDF with %PDF- magic -> 422
        mockMvc.perform(multipart("/api/v1/invoices/upload")
                        .file(new MockMultipartFile("file", "corrupt.pdf", "application/pdf", "%PDF-1.4\ncorrupted-garbage".getBytes(StandardCharsets.UTF_8)))
                        .header("Authorization", token))
                .andExpect(status().isUnprocessableEntity());

        // 5. Too many pages (3 > max 2) -> 422
        byte[] threePages = createPdf(3, "Page content");
        mockMvc.perform(multipart("/api/v1/invoices/upload")
                        .file(new MockMultipartFile("file", "many.pdf", "application/pdf", threePages))
                        .header("Authorization", token))
                .andExpect(status().isUnprocessableEntity());

        // 6. Simulated PDFBox extraction timeout -> 504 with file cleaned up
        byte[] validPdf = createPdf(1, "Timeout test");
        doAnswer(inv -> {
            Thread.sleep(2500);
            return "";
        }).when(pdfExtractionService).extractTextFromPdf(any(File.class));
        try {
            mockMvc.perform(multipart("/api/v1/invoices/upload")
                            .file(new MockMultipartFile("file", "slow.pdf", "application/pdf", validPdf))
                            .header("Authorization", token))
                    .andExpect(status().isGatewayTimeout());
        } finally {
            reset(pdfExtractionService);
        }

        assertThat(invoiceRepository.count()).isEqualTo(initialCount);
        assertThat(countUploadFiles()).isEqualTo(initialFiles);
    }

    @Test
    void crossTenantOrMissingServiceOrderAndContractReturn404AndOsAttachmentsAreValidated() throws Exception {
        Tenant tenantA = createTenant("OS Upload A", "19131243000197", true);
        Tenant tenantB = createTenant("OS Upload B", "27865757000102", true);
        User userA = createUser(tenantA.getId(), "os-a@h4.test", "Pass12345!", "MEMBER", true, false);
        String tokenA = bearerTokenFor(userA);

        Contract contractA = new Contract();
        contractA.setTenantId(tenantA.getId());
        contractA.setClientName("Client A");
        contractA = contractRepository.save(contractA);

        Contract contractB = new Contract();
        contractB.setTenantId(tenantB.getId());
        contractB.setClientName("Client B");
        contractB = contractRepository.save(contractB);

        ServiceOrder osB = new ServiceOrder();
        osB.setTenantId(tenantB.getId());
        osB.setContract(contractB);
        osB.setDescription("OS B");
        osB.setValue(100.0);
        osB = serviceOrderRepository.save(osB);

        byte[] validPdf = createPdf(1, "NFS-E N 12345");
        long filesBefore = countUploadFiles();

        // Cross-tenant & nonexistent service_order_id on invoice upload -> 404
        mockMvc.perform(multipart("/api/v1/invoices/upload")
                        .file(new MockMultipartFile("file", "ok.pdf", "application/pdf", validPdf))
                        .param("service_order_id", String.valueOf(osB.getId()))
                        .header("Authorization", tokenA))
                .andExpect(status().isNotFound());
        mockMvc.perform(multipart("/api/v1/invoices/upload")
                        .file(new MockMultipartFile("file", "ok.pdf", "application/pdf", validPdf))
                        .param("service_order_id", "999999")
                        .header("Authorization", tokenA))
                .andExpect(status().isNotFound());

        // Cross-tenant & nonexistent contract_id on OS creation -> 404
        mockMvc.perform(multipart("/api/v1/service-orders/")
                        .file(new MockMultipartFile("file", "ok.pdf", "application/pdf", validPdf))
                        .param("contract_id", String.valueOf(contractB.getId()))
                        .param("description", "Cross tenant")
                        .param("value", "50.0")
                        .header("Authorization", tokenA))
                .andExpect(status().isNotFound());
        mockMvc.perform(multipart("/api/v1/service-orders/")
                        .param("contract_id", "999999")
                        .param("description", "Missing contract")
                        .param("value", "50.0")
                        .header("Authorization", tokenA))
                .andExpect(status().isNotFound());

        assertThat(countUploadFiles()).isEqualTo(filesBefore);

        // OS invalid attachments: oversize -> 413; .exe / .svg / spoofed / mismatched MIME -> 415; too many pages PDF -> 422
        byte[] oversize = new byte[20_000];
        mockMvc.perform(multipart("/api/v1/service-orders/")
                        .file(new MockMultipartFile("file", "big.png", "image/png", oversize))
                        .param("contract_id", String.valueOf(contractA.getId()))
                        .param("description", "Big")
                        .param("value", "50.0")
                        .header("Authorization", tokenA))
                .andExpect(status().isPayloadTooLarge());

        mockMvc.perform(multipart("/api/v1/service-orders/")
                        .file(new MockMultipartFile("file", "bad.exe", "application/octet-stream", "MZ".getBytes(StandardCharsets.UTF_8)))
                        .param("contract_id", String.valueOf(contractA.getId()))
                        .param("description", "Exe")
                        .param("value", "50.0")
                        .header("Authorization", tokenA))
                .andExpect(status().isUnsupportedMediaType());

        mockMvc.perform(multipart("/api/v1/service-orders/")
                        .file(new MockMultipartFile("file", "xss.svg", "image/svg+xml", "<svg/>".getBytes(StandardCharsets.UTF_8)))
                        .param("contract_id", String.valueOf(contractA.getId()))
                        .param("description", "Svg")
                        .param("value", "50.0")
                        .header("Authorization", tokenA))
                .andExpect(status().isUnsupportedMediaType());

        mockMvc.perform(multipart("/api/v1/service-orders/")
                        .file(new MockMultipartFile("file", "spoof.png", "image/png", "NOT_A_PNG".getBytes(StandardCharsets.UTF_8)))
                        .param("contract_id", String.valueOf(contractA.getId()))
                        .param("description", "Spoof")
                        .param("value", "50.0")
                        .header("Authorization", tokenA))
                .andExpect(status().isUnsupportedMediaType());

        byte[] pngBytes = new byte[]{(byte) 0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A, 0x00, 0x00};
        mockMvc.perform(multipart("/api/v1/service-orders/")
                        .file(new MockMultipartFile("file", "mismatch.png", "application/pdf", pngBytes))
                        .param("contract_id", String.valueOf(contractA.getId()))
                        .param("description", "Mime mismatch")
                        .param("value", "50.0")
                        .header("Authorization", tokenA))
                .andExpect(status().isUnsupportedMediaType());

        byte[] tooManyPagesPdf = createPdf(3, "Too many");
        mockMvc.perform(multipart("/api/v1/service-orders/")
                        .file(new MockMultipartFile("file", "many.pdf", "application/pdf", tooManyPagesPdf))
                        .param("contract_id", String.valueOf(contractA.getId()))
                        .param("description", "Too many pages")
                        .param("value", "50.0")
                        .header("Authorization", tokenA))
                .andExpect(status().isUnprocessableEntity());

        assertThat(countUploadFiles()).isEqualTo(filesBefore);

        // Valid OS attachments: PDF, PNG, JPG succeed and download cleanly
        byte[] jpgBytes = new byte[]{(byte) 0xFF, (byte) 0xD8, (byte) 0xFF, (byte) 0xE0, 0x00, 0x10};
        Object[][] validAttachments = {
                {"att.pdf", "application/pdf", validPdf},
                {"att.png", "image/png", pngBytes},
                {"att.jpg", "image/jpeg", jpgBytes}
        };
        for (Object[] att : validAttachments) {
            MvcResult res = mockMvc.perform(multipart("/api/v1/service-orders/")
                            .file(new MockMultipartFile("file", (String) att[0], (String) att[1], (byte[]) att[2]))
                            .param("contract_id", String.valueOf(contractA.getId()))
                            .param("description", "Valid " + att[0])
                            .param("value", "100.0")
                            .header("Authorization", tokenA))
                    .andExpect(status().isOk())
                    .andReturn();
            long osId = objectMapper.readTree(res.getResponse().getContentAsString()).get("id").asLong();
            MvcResult dl = mockMvc.perform(get("/api/v1/service-orders/" + osId + "/file")
                            .header("Authorization", tokenA))
                    .andExpect(status().isOk())
                    .andReturn();
            assertThat(dl.getResponse().getContentAsByteArray()).isEqualTo((byte[]) att[2]);
            assertThat(dl.getResponse().getContentType()).isEqualTo((String) att[1]);
        }
    }

    private byte[] createPdf(int pages, String text) throws Exception {
        try (PDDocument doc = new PDDocument(); ByteArrayOutputStream baos = new ByteArrayOutputStream()) {
            for (int i = 0; i < pages; i++) {
                PDPage page = new PDPage();
                doc.addPage(page);
                if (i == 0 && text != null) {
                    try (PDPageContentStream cs = new PDPageContentStream(doc, page)) {
                        cs.setFont(new PDType1Font(Standard14Fonts.FontName.HELVETICA), 12);
                        float y = 700;
                        for (String line : text.split("\n")) {
                            cs.beginText();
                            cs.newLineAtOffset(50, y);
                            cs.showText(line);
                            cs.endText();
                            y -= 18;
                        }
                    }
                }
            }
            doc.save(baos);
            return baos.toByteArray();
        }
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
