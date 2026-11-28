"""Add explicit invoice fiscal fields for EFD-Contribuições (H2).

Revision ID: 0003_app_invoice_fiscal
Revises: 0002_app_remediation
Create Date: 2026-11-27
"""
import sqlalchemy as sa

from alembic import op

revision = "0003_app_invoice_fiscal"
down_revision = "0002_app_remediation"
branch_labels = None
depends_on = None

INVOICE_FISCAL_COLUMNS = (
    ("cst_pis", sa.String(length=2)),
    ("cst_cofins", sa.String(length=2)),
    ("aliq_pis", sa.Float()),
    ("aliq_cofins", sa.Float()),
    ("vl_bc_pis", sa.Float()),
    ("vl_bc_cofins", sa.Float()),
    ("vl_iss", sa.Float()),
    ("cod_item", sa.String(length=60)),
    ("cod_lst", sa.String(length=5)),
    ("nat_rec", sa.String(length=3)),
)


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    existing_cols = {c["name"] for c in insp.get_columns("invoices")}

    with op.batch_alter_table("invoices") as batch_op:
        for col_name, col_type in INVOICE_FISCAL_COLUMNS:
            if col_name not in existing_cols:
                batch_op.add_column(sa.Column(col_name, col_type, nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("invoices") as batch_op:
        for col_name, _ in reversed(INVOICE_FISCAL_COLUMNS):
            batch_op.drop_column(col_name)
