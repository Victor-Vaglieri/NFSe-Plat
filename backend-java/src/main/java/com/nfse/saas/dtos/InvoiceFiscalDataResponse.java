package com.nfse.saas.dtos;

import com.nfse.saas.models.app.Invoice;
import java.time.LocalDateTime;

public record InvoiceFiscalDataResponse(
        Long id,
        Long tenantId,
        String invoiceNumber,
        LocalDateTime issueDate,
        String status,
        String recipientCnpj,
        String recipientName,
        String recipientCodPais,
        String recipientCodMun,
        String recipientAddress,
        String cstPis,
        String cstCofins,
        Double aliqPis,
        Double aliqCofins,
        Double vlBcPis,
        Double vlBcCofins,
        Double vlIss,
        String codItem,
        String codLst,
        String natRec
) {
    public static InvoiceFiscalDataResponse fromEntity(Invoice inv) {
        return new InvoiceFiscalDataResponse(
                inv.getId(),
                inv.getTenantId(),
                inv.getInvoiceNumber(),
                inv.getIssueDate(),
                inv.getStatus(),
                inv.getRecipientCnpj(),
                inv.getRecipientName(),
                inv.getRecipientCodPais(),
                inv.getRecipientCodMun(),
                inv.getRecipientAddress(),
                inv.getCstPis(),
                inv.getCstCofins(),
                inv.getAliqPis(),
                inv.getAliqCofins(),
                inv.getVlBcPis(),
                inv.getVlBcCofins(),
                inv.getVlIss(),
                inv.getCodItem(),
                inv.getCodLst(),
                inv.getNatRec()
        );
    }
}
