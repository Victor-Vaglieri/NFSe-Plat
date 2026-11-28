package com.nfse.saas.models.app;

import jakarta.persistence.*;
import java.time.LocalDateTime;
import java.time.ZoneOffset;
import java.time.temporal.ChronoUnit;

@Entity
@Table(name = "invoices")
public class Invoice {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @Column(name = "tenant_id")
    private Long tenantId;

    @Column(name = "document_type")
    private String documentType = "NFS-e";

    @Column(name = "invoice_number")
    private String invoiceNumber;

    @Column(name = "issuer_cnpj")
    private String issuerCnpj;

    @Column(name = "issuer_name")
    private String issuerName;

    @Column(name = "recipient_cnpj")
    private String recipientCnpj;

    // Alembic 0004_app_invoice_participant
    @Column(name = "recipient_name", length = 100)
    private String recipientName;

    @Column(name = "recipient_cod_pais", length = 5)
    private String recipientCodPais;

    @Column(name = "recipient_cod_mun", length = 7)
    private String recipientCodMun;

    @Column(name = "recipient_address", length = 60)
    private String recipientAddress;

    private String description;

    @Column(name = "total_value")
    private Double totalValue;

    @Column(name = "issue_date")
    private LocalDateTime issueDate;

    private String status = "PENDING";

    // Alembic 0002_app_remediation
    @Column(name = "is_simulated", nullable = false)
    private Boolean isSimulated = false;

    @Column(name = "environment", nullable = false)
    private String environment = "UPLOAD";

    @Column(name = "file_path")
    private String filePath;

    @Column(name = "xml_file_path")
    private String xmlFilePath;

    @Column(name = "raw_extracted_text", columnDefinition = "TEXT")
    private String rawExtractedText;

    // Alembic 0003_app_invoice_fiscal
    @Column(name = "cst_pis", length = 2)
    private String cstPis;

    @Column(name = "cst_cofins", length = 2)
    private String cstCofins;

    @Column(name = "aliq_pis")
    private Double aliqPis;

    @Column(name = "aliq_cofins")
    private Double aliqCofins;

    @Column(name = "vl_bc_pis")
    private Double vlBcPis;

    @Column(name = "vl_bc_cofins")
    private Double vlBcCofins;

    @Column(name = "vl_iss")
    private Double vlIss;

    @Column(name = "cod_item", length = 60)
    private String codItem;

    @Column(name = "cod_lst", length = 5)
    private String codLst;

    @Column(name = "nat_rec", length = 3)
    private String natRec;

    @ManyToOne(fetch = FetchType.LAZY)
    @JoinColumn(name = "service_order_id")
    private ServiceOrder serviceOrder;

    @Column(name = "created_at", updatable = false)
    private LocalDateTime createdAt;

    @PrePersist
    protected void onCreate() {
        if (createdAt == null) {
            createdAt = LocalDateTime.now(ZoneOffset.UTC).truncatedTo(ChronoUnit.SECONDS);
        }
        if (isSimulated == null) {
            isSimulated = false;
        }
        if (environment == null || environment.isBlank()) {
            environment = "UPLOAD";
        }
    }

    public Long getId() { return id; }
    public void setId(Long id) { this.id = id; }
    public Long getTenantId() { return tenantId; }
    public void setTenantId(Long tenantId) { this.tenantId = tenantId; }
    public String getDocumentType() { return documentType; }
    public void setDocumentType(String documentType) { this.documentType = documentType; }
    public String getInvoiceNumber() { return invoiceNumber; }
    public void setInvoiceNumber(String invoiceNumber) { this.invoiceNumber = invoiceNumber; }
    public String getIssuerCnpj() { return issuerCnpj; }
    public void setIssuerCnpj(String issuerCnpj) { this.issuerCnpj = issuerCnpj; }
    public String getIssuerName() { return issuerName; }
    public void setIssuerName(String issuerName) { this.issuerName = issuerName; }
    public String getRecipientCnpj() { return recipientCnpj; }
    public void setRecipientCnpj(String recipientCnpj) { this.recipientCnpj = recipientCnpj; }
    public String getRecipientName() { return recipientName; }
    public void setRecipientName(String recipientName) { this.recipientName = recipientName; }
    public String getRecipientCodPais() { return recipientCodPais; }
    public void setRecipientCodPais(String recipientCodPais) { this.recipientCodPais = recipientCodPais; }
    public String getRecipientCodMun() { return recipientCodMun; }
    public void setRecipientCodMun(String recipientCodMun) { this.recipientCodMun = recipientCodMun; }
    public String getRecipientAddress() { return recipientAddress; }
    public void setRecipientAddress(String recipientAddress) { this.recipientAddress = recipientAddress; }
    public String getDescription() { return description; }
    public void setDescription(String description) { this.description = description; }
    public Double getTotalValue() { return totalValue; }
    public void setTotalValue(Double totalValue) { this.totalValue = totalValue; }
    public LocalDateTime getIssueDate() { return issueDate; }
    public void setIssueDate(LocalDateTime issueDate) { this.issueDate = issueDate; }
    public String getStatus() { return status; }
    public void setStatus(String status) { this.status = status; }
    public Boolean getIsSimulated() { return isSimulated; }
    public void setIsSimulated(Boolean isSimulated) { this.isSimulated = isSimulated; }
    public String getEnvironment() { return environment; }
    public void setEnvironment(String environment) { this.environment = environment; }
    public String getFilePath() { return filePath; }
    public void setFilePath(String filePath) { this.filePath = filePath; }
    public String getXmlFilePath() { return xmlFilePath; }
    public void setXmlFilePath(String xmlFilePath) { this.xmlFilePath = xmlFilePath; }
    public String getRawExtractedText() { return rawExtractedText; }
    public void setRawExtractedText(String rawExtractedText) { this.rawExtractedText = rawExtractedText; }
    public String getCstPis() { return cstPis; }
    public void setCstPis(String cstPis) { this.cstPis = cstPis; }
    public String getCstCofins() { return cstCofins; }
    public void setCstCofins(String cstCofins) { this.cstCofins = cstCofins; }
    public Double getAliqPis() { return aliqPis; }
    public void setAliqPis(Double aliqPis) { this.aliqPis = aliqPis; }
    public Double getAliqCofins() { return aliqCofins; }
    public void setAliqCofins(Double aliqCofins) { this.aliqCofins = aliqCofins; }
    public Double getVlBcPis() { return vlBcPis; }
    public void setVlBcPis(Double vlBcPis) { this.vlBcPis = vlBcPis; }
    public Double getVlBcCofins() { return vlBcCofins; }
    public void setVlBcCofins(Double vlBcCofins) { this.vlBcCofins = vlBcCofins; }
    public Double getVlIss() { return vlIss; }
    public void setVlIss(Double vlIss) { this.vlIss = vlIss; }
    public String getCodItem() { return codItem; }
    public void setCodItem(String codItem) { this.codItem = codItem; }
    public String getCodLst() { return codLst; }
    public void setCodLst(String codLst) { this.codLst = codLst; }
    public String getNatRec() { return natRec; }
    public void setNatRec(String natRec) { this.natRec = natRec; }
    public ServiceOrder getServiceOrder() { return serviceOrder; }
    public void setServiceOrder(ServiceOrder serviceOrder) { this.serviceOrder = serviceOrder; }
    public LocalDateTime getCreatedAt() { return createdAt; }
    public void setCreatedAt(LocalDateTime createdAt) { this.createdAt = createdAt; }
}
