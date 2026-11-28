package com.nfse.saas.dtos;

import com.nfse.saas.models.app.Invoice;
import java.time.LocalDateTime;

public record InvoiceResponse(
        Long id,
        Long tenantId,
        String documentType,
        String invoiceNumber,
        String issuerCnpj,
        String issuerName,
        String recipientCnpj,
        String recipientName,
        String recipientCodPais,
        String recipientCodMun,
        String recipientAddress,
        String description,
        Double totalValue,
        LocalDateTime issueDate,
        String status,
        Boolean isSimulated,
        String environment,
        String filePath,
        String xmlFilePath,
        String cstPis,
        String cstCofins,
        Double aliqPis,
        Double aliqCofins,
        Double vlBcPis,
        Double vlBcCofins,
        Double vlIss,
        String codItem,
        String codLst,
        String natRec,
        Long serviceOrderId,
        LocalDateTime createdAt
) {
    public static InvoiceResponse fromEntity(Invoice inv) {
        return new InvoiceResponse(
                inv.getId(),
                inv.getTenantId(),
                inv.getDocumentType(),
                inv.getInvoiceNumber(),
                inv.getIssuerCnpj(),
                inv.getIssuerName(),
                inv.getRecipientCnpj(),
                inv.getRecipientName(),
                inv.getRecipientCodPais(),
                inv.getRecipientCodMun(),
                inv.getRecipientAddress(),
                inv.getDescription(),
                inv.getTotalValue(),
                inv.getIssueDate(),
                inv.getStatus(),
                inv.getIsSimulated(),
                inv.getEnvironment(),
                inv.getFilePath(),
                inv.getXmlFilePath(),
                inv.getCstPis(),
                inv.getCstCofins(),
                inv.getAliqPis(),
                inv.getAliqCofins(),
                inv.getVlBcPis(),
                inv.getVlBcCofins(),
                inv.getVlIss(),
                inv.getCodItem(),
                inv.getCodLst(),
                inv.getNatRec(),
                inv.getServiceOrder() != null ? inv.getServiceOrder().getId() : null,
                inv.getCreatedAt()
        );
    }
}
