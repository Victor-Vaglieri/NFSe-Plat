import sqlalchemy as sa
from sqlalchemy import Boolean, Column, DateTime, Float, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from app.database import BaseApp


class Invoice(BaseApp):
    __tablename__ = "invoices"
    __table_args__ = (
        Index("ix_invoices_tenant_issue_date", "tenant_id", "issue_date"),
        Index("ix_invoices_tenant_created_at", "tenant_id", "created_at"),
        Index("ix_invoices_tenant_status", "tenant_id", "status"),
    )

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, index=True)

    document_type = Column(String, default="NFS-e")  # NF-e, NFS-e, CT-e
    invoice_number = Column(String, index=True)
    issuer_cnpj = Column(String, index=True)
    issuer_name = Column(String)
    recipient_cnpj = Column(String, index=True)
    recipient_name = Column(String(100), nullable=True)
    recipient_cod_pais = Column(String(5), nullable=True)
    recipient_cod_mun = Column(String(7), nullable=True)
    recipient_address = Column(String(60), nullable=True)
    description = Column(String)

    total_value = Column(Float)
    issue_date = Column(DateTime)

    status = Column(String, default="PENDING")  # PENDING, PROCESSADO, SIMULADA, EMITIDA, ERRO
    is_simulated = Column(Boolean, nullable=False, default=False, server_default=sa.false())
    environment = Column(String, nullable=False, default="UPLOAD", server_default="UPLOAD")
    file_path = Column(String)  # Private storage key for PDF
    xml_file_path = Column(String, nullable=True)  # Private storage key for signed XML
    raw_extracted_text = Column(Text, nullable=True)  # OCR dump or signed XML payload

    service_order_id = Column(Integer, ForeignKey("service_orders.id"), nullable=True)

    # Explicit EFD-Contribuições (H2) fiscal fields (never invented/hardcoded)
    cst_pis = Column(String(2), nullable=True)
    cst_cofins = Column(String(2), nullable=True)
    aliq_pis = Column(Float, nullable=True)
    aliq_cofins = Column(Float, nullable=True)
    vl_bc_pis = Column(Float, nullable=True)
    vl_bc_cofins = Column(Float, nullable=True)
    vl_iss = Column(Float, nullable=True)
    cod_item = Column(String(60), nullable=True)
    cod_lst = Column(String(5), nullable=True)
    nat_rec = Column(String(3), nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now())

    # Relationships
    service_order = relationship("ServiceOrder", back_populates="invoices")
