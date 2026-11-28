package com.nfse.saas.dtos;

import com.nfse.saas.models.auth.Tenant;

public record TenantFiscalSettingsResponse(
        Long id,
        String name,
        String cnpj,
        String uf,
        String codMun,
        String inscricaoMunicipal,
        String inscricaoEstadual,
        String suframa,
        String taxRegime,
        String indAtiv,
        Boolean cprbEnabled,
        String accountantName,
        String accountantCpf,
        String accountantCrc,
        String accountantCnpj,
        String accountantPhone,
        String accountantEmail,
        String accountantCodMun,
        String pisDarfCodRec,
        String cofinsDarfCodRec
) {
    public static TenantFiscalSettingsResponse fromEntity(Tenant t) {
        return new TenantFiscalSettingsResponse(
                t.getId(),
                t.getName(),
                t.getCnpj(),
                t.getUf(),
                t.getCodMun(),
                t.getInscricaoMunicipal(),
                t.getInscricaoEstadual(),
                t.getSuframa(),
                t.getTaxRegime(),
                t.getIndAtiv(),
                t.getCprbEnabled(),
                t.getAccountantName(),
                t.getAccountantCpf(),
                t.getAccountantCrc(),
                t.getAccountantCnpj(),
                t.getAccountantPhone(),
                t.getAccountantEmail(),
                t.getAccountantCodMun(),
                t.getPisDarfCodRec(),
                t.getCofinsDarfCodRec()
        );
    }
}
