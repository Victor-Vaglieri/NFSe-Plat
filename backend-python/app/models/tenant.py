import sqlalchemy as sa
from sqlalchemy import Boolean, Column, DateTime, Integer, String
from sqlalchemy.sql import func

from app.database import BaseAuth


class Tenant(BaseAuth):
    __tablename__ = "tenants"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, index=True)
    cnpj = Column(String, unique=True, index=True)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    # EFD-Contribuições (H2) fiscal & accountant metadata
    uf = Column(String(2), nullable=True)
    cod_mun = Column(String(7), nullable=True)
    inscricao_municipal = Column(String(20), nullable=True)
    inscricao_estadual = Column(String(20), nullable=True)
    suframa = Column(String(9), nullable=True)
    tax_regime = Column(String(32), nullable=True)
    ind_ativ = Column(String(1), nullable=False, default="1", server_default="1")
    cprb_enabled = Column(Boolean, nullable=False, default=False, server_default=sa.false())

    accountant_name = Column(String(100), nullable=True)
    accountant_cpf = Column(String(11), nullable=True)
    accountant_crc = Column(String(15), nullable=True)
    accountant_cnpj = Column(String(14), nullable=True)
    accountant_phone = Column(String(11), nullable=True)
    accountant_email = Column(String(50), nullable=True)
    accountant_cod_mun = Column(String(7), nullable=True)
    pis_darf_cod_rec = Column(String(6), nullable=True)
    cofins_darf_cod_rec = Column(String(6), nullable=True)
