package com.nfse.saas.controllers;

import com.nfse.saas.dtos.ReportRequest;
import com.nfse.saas.dtos.ReportResponse;
import com.nfse.saas.exceptions.SpedValidationException;
import com.nfse.saas.models.app.Invoice;
import com.nfse.saas.models.app.Report;
import com.nfse.saas.models.auth.Tenant;
import com.nfse.saas.repositories.app.InvoiceRepository;
import com.nfse.saas.repositories.app.ReportRepository;
import com.nfse.saas.repositories.auth.TenantRepository;
import com.nfse.saas.security.UserDetailsImpl;
import com.nfse.saas.services.DocumentStorageService;
import com.nfse.saas.services.ReportService;
import com.nfse.saas.services.SpedGeneratorService;
import com.nfse.saas.validation.ReferenceMonthValidator;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.core.io.ByteArrayResource;
import org.springframework.core.io.FileSystemResource;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.web.bind.annotation.*;

import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.time.LocalDateTime;
import java.time.YearMonth;
import java.time.ZoneOffset;
import java.time.temporal.ChronoUnit;
import java.util.List;
import java.util.Map;
import java.util.Optional;

@RestController
@RequestMapping("/api/v1/reports")
@CrossOrigin(origins = "*")
public class ReportController {

    @Autowired
    private ReportRepository reportRepository;

    @Autowired
    private InvoiceRepository invoiceRepository;

    @Autowired
    private ReportService reportService;

    @Autowired
    private SpedGeneratorService spedGeneratorService;

    @Autowired
    private DocumentStorageService documentStorageService;

    @Autowired
    private TenantRepository tenantRepository;

    private Long currentTenantId() {
        UserDetailsImpl userDetails = (UserDetailsImpl) SecurityContextHolder.getContext().getAuthentication().getPrincipal();
        return userDetails.getTenantId();
    }

    @PostMapping("/")
    public ResponseEntity<ReportResponse> requestReport(@RequestBody ReportRequest request) {
        YearMonth ym = ReferenceMonthValidator.parse(request != null ? request.getReferenceMonth() : null);
        String normalizedMonth = ReferenceMonthValidator.format(ym);
        Long tenantId = currentTenantId();

        // Check cache (24 hours)
        LocalDateTime oneDayAgo = LocalDateTime.now(ZoneOffset.UTC).minusHours(24).truncatedTo(ChronoUnit.SECONDS);
        Report existing = reportRepository.findFirstByTenantIdAndReferenceMonthAndCreatedAtGreaterThanEqualOrderByCreatedAtDesc(
                tenantId, normalizedMonth, oneDayAgo);

        if (existing != null) {
            return ResponseEntity.ok(ReportResponse.fromEntity(existing));
        }

        Report newReport = new Report();
        newReport.setTenantId(tenantId);
        newReport.setReferenceMonth(normalizedMonth);
        newReport.setStatus("PENDING");
        newReport = reportRepository.save(newReport);

        reportService.generateMonthlyReportAsync(newReport.getId(), tenantId, normalizedMonth);

        return ResponseEntity.ok(ReportResponse.fromEntity(newReport));
    }

    @GetMapping("/")
    public ResponseEntity<List<ReportResponse>> listReports() {
        Long tenantId = currentTenantId();
        List<ReportResponse> reports = reportRepository.findTop12ByTenantIdOrderByCreatedAtDesc(tenantId).stream()
                .map(ReportResponse::fromEntity)
                .toList();
        return ResponseEntity.ok(reports);
    }

    @GetMapping("/{reportId}/download")
    public ResponseEntity<?> downloadReport(@PathVariable Long reportId) {
        Long tenantId = currentTenantId();
        Optional<Report> opt = reportRepository.findByIdAndTenantId(reportId, tenantId);
        if (opt.isEmpty() || opt.get().getFilePath() == null || opt.get().getFilePath().isBlank()) {
            return ResponseEntity.status(HttpStatus.NOT_FOUND)
                    .body(Map.of("detail", "Relatório não encontrado."));
        }
        Report report = opt.get();
        try {
            Path diskPath = documentStorageService.getExistingPath(report.getFilePath());
            String rawMonth = report.getReferenceMonth() != null ? report.getReferenceMonth() : "report";
            String safeMonth = rawMonth.replaceAll("[^0-9-]", "");
            if (safeMonth.isEmpty()) {
                safeMonth = "report";
            }
            return ResponseEntity.ok()
                    .header(HttpHeaders.CONTENT_DISPOSITION, "attachment; filename=\"report_" + safeMonth + "_" + report.getId() + ".pdf\"")
                    .header("X-Content-Type-Options", "nosniff")
                    .contentType(MediaType.APPLICATION_PDF)
                    .body(new FileSystemResource(diskPath));
        } catch (Exception e) {
            return ResponseEntity.status(HttpStatus.NOT_FOUND)
                    .body(Map.of("detail", "Arquivo do relatório não encontrado."));
        }
    }

    @GetMapping("/sped/{referenceMonth}")
    public ResponseEntity<ByteArrayResource> generateSped(@PathVariable String referenceMonth) {
        YearMonth ym = ReferenceMonthValidator.parseForSped(referenceMonth);
        String normalizedMonth = ReferenceMonthValidator.format(ym);
        Long tenantId = currentTenantId();

        Tenant tenant = tenantRepository.findById(tenantId)
                .orElseThrow(() -> new SpedValidationException(
                        "Organização não encontrada.",
                        List.of(Map.of("field", "tenant", "reason", "Tenant não encontrado."))
                ));

        LocalDateTime start = ReferenceMonthValidator.monthStart(ym);
        LocalDateTime endExclusive = ReferenceMonthValidator.nextMonthStart(ym);
        List<Invoice> monthInvoices = invoiceRepository.findForTenantInMonth(tenantId, start, endExclusive, true);

        String spedContent = spedGeneratorService.generateSped(tenant, normalizedMonth, monthInvoices);
        ByteArrayResource resource = new ByteArrayResource(spedContent.getBytes(StandardCharsets.UTF_8));

        return ResponseEntity.ok()
                .header(HttpHeaders.CONTENT_DISPOSITION, "attachment; filename=\"SPED_" + tenantId + "_" + normalizedMonth + ".txt\"")
                .header("X-Content-Type-Options", "nosniff")
                .contentType(MediaType.TEXT_PLAIN)
                .body(resource);
    }
}
