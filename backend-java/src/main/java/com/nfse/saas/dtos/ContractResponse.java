package com.nfse.saas.dtos;

import com.nfse.saas.models.app.Contract;
import java.time.LocalDateTime;

public record ContractResponse(
        Long id,
        Long tenantId,
        String clientName,
        String clientCnpj,
        LocalDateTime startDate,
        LocalDateTime endDate,
        Double totalValue,
        String status,
        LocalDateTime createdAt
) {
    public static ContractResponse fromEntity(Contract c) {
        return new ContractResponse(
                c.getId(),
                c.getTenantId(),
                c.getClientName(),
                c.getClientCnpj(),
                c.getStartDate(),
                c.getEndDate(),
                c.getTotalValue(),
                c.getStatus(),
                c.getCreatedAt()
        );
    }
}
