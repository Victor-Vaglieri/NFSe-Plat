package com.nfse.saas.dtos;

import com.nfse.saas.models.app.ServiceOrder;
import java.time.LocalDateTime;

public record ServiceOrderResponse(
        Long id,
        Long tenantId,
        Long contractId,
        String description,
        LocalDateTime executionDate,
        Double value,
        String status,
        String filePath,
        LocalDateTime createdAt
) {
    public static ServiceOrderResponse fromEntity(ServiceOrder os) {
        return new ServiceOrderResponse(
                os.getId(),
                os.getTenantId(),
                os.getContract() != null ? os.getContract().getId() : null,
                os.getDescription(),
                os.getExecutionDate(),
                os.getValue(),
                os.getStatus(),
                os.getFilePath(),
                os.getCreatedAt()
        );
    }
}
