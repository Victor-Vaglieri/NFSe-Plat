"""Add minimum real B2B participant fields to invoices for EFD-Contribuições 0150/A100.

Revision ID: 0004_app_invoice_participant
Revises: 0003_app_invoice_fiscal
Create Date: 2026-11-27
"""
import sqlalchemy as sa

from alembic import op

revision = "0004_app_invoice_participant"
down_revision = "0003_app_invoice_fiscal"
branch_labels = None
depends_on = None

INVOICE_PARTICIPANT_COLUMNS = (
    ("recipient_name", sa.String(length=100)),
    ("recipient_cod_pais", sa.String(length=5)),
    ("recipient_cod_mun", sa.String(length=7)),
    ("recipient_address", sa.String(length=60)),
)


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    existing_cols = {c["name"] for c in insp.get_columns("invoices")}

    with op.batch_alter_table("invoices") as batch_op:
        for col_name, col_type in INVOICE_PARTICIPANT_COLUMNS:
            if col_name not in existing_cols:
                batch_op.add_column(sa.Column(col_name, col_type, nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("invoices") as batch_op:
        for col_name, _ in reversed(INVOICE_PARTICIPANT_COLUMNS):
            batch_op.drop_column(col_name)
