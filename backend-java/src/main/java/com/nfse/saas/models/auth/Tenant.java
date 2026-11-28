package com.nfse.saas.models.auth;

import jakarta.persistence.*;
import java.time.LocalDateTime;
import java.time.ZoneOffset;
import java.time.temporal.ChronoUnit;

@Entity
@Table(name = "tenants")
public class Tenant {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    private String name;

    @Column(unique = true)
    private String cnpj;

    @Column(name = "is_active")
    private Boolean isActive = true;

    @Column(name = "created_at", updatable = false)
    private LocalDateTime createdAt;

    // Alembic 0003_auth_tenant_fiscal
    @Column(name = "uf", length = 2)
    private String uf;

    @Column(name = "cod_mun", length = 7)
    private String codMun;

    @Column(name = "inscricao_municipal", length = 20)
    private String inscricaoMunicipal;

    @Column(name = "inscricao_estadual", length = 20)
    private String inscricaoEstadual;

    @Column(name = "suframa", length = 9)
    private String suframa;

    @Column(name = "tax_regime", length = 32)
    private String taxRegime;

    @Column(name = "accountant_name", length = 100)
    private String accountantName;

    @Column(name = "accountant_cpf", length = 11)
    private String accountantCpf;

    @Column(name = "accountant_crc", length = 15)
    private String accountantCrc;

    @Column(name = "accountant_cnpj", length = 14)
    private String accountantCnpj;

    @Column(name = "accountant_phone", length = 11)
    private String accountantPhone;

    @Column(name = "accountant_email", length = 50)
    private String accountantEmail;

    @Column(name = "accountant_cod_mun", length = 7)
    private String accountantCodMun;

    @Column(name = "pis_darf_cod_rec", length = 6)
    private String pisDarfCodRec;

    @Column(name = "cofins_darf_cod_rec", length = 6)
    private String cofinsDarfCodRec;

    // Alembic 0004_auth_tenant_h2_activity
    @Column(name = "ind_ativ", length = 1, nullable = false)
    private String indAtiv = "1";

    @Column(name = "cprb_enabled", nullable = false)
    private Boolean cprbEnabled = false;

    @PrePersist
    protected void onCreate() {
        if (createdAt == null) {
            createdAt = LocalDateTime.now(ZoneOffset.UTC).truncatedTo(ChronoUnit.SECONDS);
        }
        if (isActive == null) {
            isActive = true;
        }
        if (indAtiv == null || indAtiv.isBlank()) {
            indAtiv = "1";
        }
        if (cprbEnabled == null) {
            cprbEnabled = false;
        }
    }

    public Long getId() { return id; }
    public void setId(Long id) { this.id = id; }
    public String getName() { return name; }
    public void setName(String name) { this.name = name; }
    public String getCnpj() { return cnpj; }
    public void setCnpj(String cnpj) { this.cnpj = cnpj; }
    public Boolean getIsActive() { return isActive; }
    public void setIsActive(Boolean isActive) { this.isActive = isActive; }
    public LocalDateTime getCreatedAt() { return createdAt; }
    public void setCreatedAt(LocalDateTime createdAt) { this.createdAt = createdAt; }
    public String getUf() { return uf; }
    public void setUf(String uf) { this.uf = uf; }
    public String getCodMun() { return codMun; }
    public void setCodMun(String codMun) { this.codMun = codMun; }
    public String getInscricaoMunicipal() { return inscricaoMunicipal; }
    public void setInscricaoMunicipal(String inscricaoMunicipal) { this.inscricaoMunicipal = inscricaoMunicipal; }
    public String getInscricaoEstadual() { return inscricaoEstadual; }
    public void setInscricaoEstadual(String inscricaoEstadual) { this.inscricaoEstadual = inscricaoEstadual; }
    public String getSuframa() { return suframa; }
    public void setSuframa(String suframa) { this.suframa = suframa; }
    public String getTaxRegime() { return taxRegime; }
    public void setTaxRegime(String taxRegime) { this.taxRegime = taxRegime; }
    public String getAccountantName() { return accountantName; }
    public void setAccountantName(String accountantName) { this.accountantName = accountantName; }
    public String getAccountantCpf() { return accountantCpf; }
    public void setAccountantCpf(String accountantCpf) { this.accountantCpf = accountantCpf; }
    public String getAccountantCrc() { return accountantCrc; }
    public void setAccountantCrc(String accountantCrc) { this.accountantCrc = accountantCrc; }
    public String getAccountantCnpj() { return accountantCnpj; }
    public void setAccountantCnpj(String accountantCnpj) { this.accountantCnpj = accountantCnpj; }
    public String getAccountantPhone() { return accountantPhone; }
    public void setAccountantPhone(String accountantPhone) { this.accountantPhone = accountantPhone; }
    public String getAccountantEmail() { return accountantEmail; }
    public void setAccountantEmail(String accountantEmail) { this.accountantEmail = accountantEmail; }
    public String getAccountantCodMun() { return accountantCodMun; }
    public void setAccountantCodMun(String accountantCodMun) { this.accountantCodMun = accountantCodMun; }
    public String getPisDarfCodRec() { return pisDarfCodRec; }
    public void setPisDarfCodRec(String pisDarfCodRec) { this.pisDarfCodRec = pisDarfCodRec; }
    public String getCofinsDarfCodRec() { return cofinsDarfCodRec; }
    public void setCofinsDarfCodRec(String cofinsDarfCodRec) { this.cofinsDarfCodRec = cofinsDarfCodRec; }
    public String getIndAtiv() { return indAtiv; }
    public void setIndAtiv(String indAtiv) { this.indAtiv = indAtiv; }
    public Boolean getCprbEnabled() { return cprbEnabled; }
    public void setCprbEnabled(Boolean cprbEnabled) { this.cprbEnabled = cprbEnabled; }
}
