"""Add tenant fiscal and accountant metadata for EFD-Contribuições (H2).

Revision ID: 0003_auth_tenant_fiscal
Revises: 0002_auth_remediation
Create Date: 2026-11-27
"""
import sqlalchemy as sa

from alembic import op

revision = "0003_auth_tenant_fiscal"
down_revision = "0002_auth_remediation"
branch_labels = None
depends_on = None

TENANT_FISCAL_COLUMNS = (
    ("uf", sa.String(length=2)),
    ("cod_mun", sa.String(length=7)),
    ("inscricao_municipal", sa.String(length=20)),
    ("inscricao_estadual", sa.String(length=20)),
    ("suframa", sa.String(length=9)),
    ("tax_regime", sa.String(length=32)),
    ("accountant_name", sa.String(length=100)),
    ("accountant_cpf", sa.String(length=11)),
    ("accountant_crc", sa.String(length=15)),
    ("accountant_cnpj", sa.String(length=14)),
    ("accountant_phone", sa.String(length=11)),
    ("accountant_email", sa.String(length=50)),
    ("accountant_cod_mun", sa.String(length=7)),
    ("pis_darf_cod_rec", sa.String(length=6)),
    ("cofins_darf_cod_rec", sa.String(length=6)),
)


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    existing_cols = {c["name"] for c in insp.get_columns("tenants")}

    with op.batch_alter_table("tenants") as batch_op:
        for col_name, col_type in TENANT_FISCAL_COLUMNS:
            if col_name not in existing_cols:
                batch_op.add_column(sa.Column(col_name, col_type, nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("tenants") as batch_op:
        for col_name, _ in reversed(TENANT_FISCAL_COLUMNS):
            batch_op.drop_column(col_name)
