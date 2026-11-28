package com.nfse.saas.services;

import com.nfse.saas.models.app.Invoice;
import com.nfse.saas.models.app.Report;
import com.nfse.saas.models.app.ServiceOrder;
import com.nfse.saas.repositories.app.InvoiceRepository;
import com.nfse.saas.repositories.app.ReportRepository;
import com.nfse.saas.repositories.app.ServiceOrderRepository;
import com.nfse.saas.validation.ReferenceMonthValidator;
import org.apache.pdfbox.pdmodel.PDDocument;
import org.apache.pdfbox.pdmodel.PDPage;
import org.apache.pdfbox.pdmodel.PDPageContentStream;
import org.apache.pdfbox.pdmodel.font.PDType1Font;
import org.apache.pdfbox.pdmodel.font.Standard14Fonts.FontName;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.scheduling.annotation.Async;
import org.springframework.stereotype.Service;

import java.io.ByteArrayOutputStream;
import java.time.LocalDateTime;
import java.time.YearMonth;
import java.time.ZoneOffset;
import java.time.format.DateTimeFormatter;
import java.util.List;
import java.util.Locale;
import java.util.Set;

@Service
public class ReportService {

    private static final Set<String> CONFIRMED_FISCAL_STATUSES = Set.of(
            "PROCESSED", "PROCESSADO", "EMITIDA", "BILLED"
    );
    private static final List<String> PENDING_OS_STATUSES = List.of("PENDING", "PENDENTE");

    @Autowired
    private ReportRepository reportRepository;

    @Autowired
    private InvoiceRepository invoiceRepository;

    @Autowired
    private ServiceOrderRepository serviceOrderRepository;

    @Autowired
    private DocumentStorageService documentStorageService;

    @Async
    public void generateMonthlyReportAsync(Long reportId, Long tenantId, String referenceMonth) {
        generateMonthlyReport(reportId, tenantId, referenceMonth);
    }

    public void generateMonthlyReport(Long reportId, Long tenantId, String referenceMonth) {
        Report report = reportRepository.findByIdAndTenantId(reportId, tenantId).orElse(null);
        if (report == null) {
            return;
        }

        try {
            YearMonth ym = ReferenceMonthValidator.parse(referenceMonth);
            LocalDateTime start = ReferenceMonthValidator.monthStart(ym);
            LocalDateTime endExclusive = ReferenceMonthValidator.nextMonthStart(ym);

            // M3: Push month range & pending OS filtering to SQL
            List<Invoice> monthInvoices = invoiceRepository.findForTenantInMonth(tenantId, start, endExclusive, false);
            List<ServiceOrder> pendingOs = serviceOrderRepository
                    .findByTenantIdAndStatusInOrderByExecutionDateAscIdAsc(tenantId, PENDING_OS_STATUSES);

            double totalGross = monthInvoices.stream()
                    .mapToDouble(i -> i.getTotalValue() != null ? i.getTotalValue() : 0.0)
                    .sum();

            // Exclude SIMULADA / is_simulated=true from Faturamento Fiscal Confirmado
            double confirmedFiscalRevenue = monthInvoices.stream()
                    .filter(i -> !Boolean.TRUE.equals(i.getIsSimulated()))
                    .filter(i -> i.getStatus() != null && CONFIRMED_FISCAL_STATUSES.contains(i.getStatus().trim().toUpperCase()))
                    .mapToDouble(i -> i.getTotalValue() != null ? i.getTotalValue() : 0.0)
                    .sum();

            byte[] pdfBytes = buildReportPdfBytes(
                    ReferenceMonthValidator.format(ym),
                    totalGross,
                    confirmedFiscalRevenue,
                    monthInvoices.size(),
                    pendingOs.size()
            );

            String storageKey = documentStorageService.saveBytes(tenantId, "reports", ".pdf", pdfBytes);
            report.setStatus("COMPLETED");
            report.setFilePath(storageKey);
            reportRepository.save(report);
        } catch (Exception e) {
            reportRepository.findByIdAndTenantId(reportId, tenantId).ifPresent(r -> {
                r.setStatus("ERROR");
                reportRepository.save(r);
            });
        }
    }

    protected byte[] buildReportPdfBytes(
            String referenceMonth,
            double totalGross,
            double confirmedFiscalRevenue,
            int totalInvoices,
            int pendingOsCount
    ) throws Exception {
        ByteArrayOutputStream baos = new ByteArrayOutputStream();
        try (PDDocument doc = new PDDocument()) {
            PDPage page = new PDPage();
            doc.addPage(page);

            try (PDPageContentStream contentStream = new PDPageContentStream(doc, page)) {
                contentStream.setFont(new PDType1Font(FontName.HELVETICA_BOLD), 20);
                contentStream.beginText();
                contentStream.newLineAtOffset(40, 750);
                contentStream.showText("VeVOn SaaS - Relatorio Gerencial");
                contentStream.endText();

                contentStream.setFont(new PDType1Font(FontName.HELVETICA), 12);
                contentStream.beginText();
                contentStream.newLineAtOffset(40, 720);
                contentStream.showText("Referencia: " + referenceMonth + " | Gerado em: "
                        + LocalDateTime.now(ZoneOffset.UTC).format(DateTimeFormatter.ofPattern("dd/MM/yyyy HH:mm")) + " UTC");
                contentStream.endText();

                contentStream.setFont(new PDType1Font(FontName.HELVETICA_BOLD), 14);
                contentStream.beginText();
                contentStream.newLineAtOffset(40, 680);
                contentStream.showText("Resumo Financeiro:");
                contentStream.endText();

                contentStream.setFont(new PDType1Font(FontName.HELVETICA), 12);
                contentStream.beginText();
                contentStream.newLineAtOffset(40, 655);
                contentStream.showText(String.format(Locale.US, "Volume Total Bruto: R$ %.2f", totalGross));
                contentStream.newLineAtOffset(0, -20);
                contentStream.showText(String.format(Locale.US, "Faturamento Fiscal Confirmado: R$ %.2f", confirmedFiscalRevenue));
                contentStream.newLineAtOffset(0, -20);
                contentStream.showText("Total de Notas: " + totalInvoices + " notas registradas");
                contentStream.newLineAtOffset(0, -20);
                contentStream.showText("OS Pendentes de Faturamento: " + pendingOsCount);
                contentStream.endText();
            }

            doc.save(baos);
        }
        return baos.toByteArray();
    }
}
