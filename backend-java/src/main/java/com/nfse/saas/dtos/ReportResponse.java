package com.nfse.saas.dtos;

import com.nfse.saas.models.app.Report;
import java.time.LocalDateTime;

public record ReportResponse(
        Long id,
        Long tenantId,
        String referenceMonth,
        String status,
        String filePath,
        LocalDateTime createdAt
) {
    public static ReportResponse fromEntity(Report r) {
        return new ReportResponse(
                r.getId(),
                r.getTenantId(),
                r.getReferenceMonth(),
                r.getStatus(),
                r.getFilePath(),
                r.getCreatedAt()
        );
    }
}
