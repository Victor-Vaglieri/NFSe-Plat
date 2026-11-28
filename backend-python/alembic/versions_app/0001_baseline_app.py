"""Baseline App DB schema (preserves existing pre-remediation tables/data).

Revision ID: 0001_baseline_app
Revises:
Create Date: 2026-11-27
"""
import sqlalchemy as sa

from alembic import op

revision = "0001_baseline_app"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    existing_tables = set(sa.inspect(bind).get_table_names())

    if "contracts" not in existing_tables:
        op.create_table(
            "contracts",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("tenant_id", sa.Integer(), nullable=True),
            sa.Column("client_name", sa.String(), nullable=True),
            sa.Column("client_cnpj", sa.String(), nullable=True),
            sa.Column("start_date", sa.DateTime(), nullable=True),
            sa.Column("end_date", sa.DateTime(), nullable=True),
            sa.Column("total_value", sa.Float(), nullable=True),
            sa.Column("status", sa.String(), server_default="ACTIVE", nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=True),
        )
        op.create_index("ix_contracts_id", "contracts", ["id"], unique=False)
        op.create_index("ix_contracts_tenant_id", "contracts", ["tenant_id"], unique=False)
        op.create_index("ix_contracts_client_name", "contracts", ["client_name"], unique=False)
        op.create_index("ix_contracts_client_cnpj", "contracts", ["client_cnpj"], unique=False)

    if "service_orders" not in existing_tables:
        op.create_table(
            "service_orders",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("tenant_id", sa.Integer(), nullable=True),
            sa.Column("contract_id", sa.Integer(), sa.ForeignKey("contracts.id"), nullable=True),
            sa.Column("description", sa.Text(), nullable=True),
            sa.Column("execution_date", sa.DateTime(), nullable=True),
            sa.Column("value", sa.Float(), nullable=True),
            sa.Column("status", sa.String(), server_default="PENDING", nullable=True),
            sa.Column("file_path", sa.String(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=True),
        )
        op.create_index("ix_service_orders_id", "service_orders", ["id"], unique=False)
        op.create_index("ix_service_orders_tenant_id", "service_orders", ["tenant_id"], unique=False)

    if "invoices" not in existing_tables:
        op.create_table(
            "invoices",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("tenant_id", sa.Integer(), nullable=True),
            sa.Column("document_type", sa.String(), server_default="NFS-e", nullable=True),
            sa.Column("invoice_number", sa.String(), nullable=True),
            sa.Column("issuer_cnpj", sa.String(), nullable=True),
            sa.Column("issuer_name", sa.String(), nullable=True),
            sa.Column("recipient_cnpj", sa.String(), nullable=True),
            sa.Column("description", sa.String(), nullable=True),
            sa.Column("total_value", sa.Float(), nullable=True),
            sa.Column("issue_date", sa.DateTime(), nullable=True),
            sa.Column("status", sa.String(), server_default="PENDING", nullable=True),
            sa.Column("file_path", sa.String(), nullable=True),
            sa.Column("raw_extracted_text", sa.Text(), nullable=True),
            sa.Column("service_order_id", sa.Integer(), sa.ForeignKey("service_orders.id"), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=True),
        )
        op.create_index("ix_invoices_id", "invoices", ["id"], unique=False)
        op.create_index("ix_invoices_tenant_id", "invoices", ["tenant_id"], unique=False)
        op.create_index("ix_invoices_invoice_number", "invoices", ["invoice_number"], unique=False)
        op.create_index("ix_invoices_issuer_cnpj", "invoices", ["issuer_cnpj"], unique=False)
        op.create_index("ix_invoices_recipient_cnpj", "invoices", ["recipient_cnpj"], unique=False)

    if "reports" not in existing_tables:
        op.create_table(
            "reports",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("tenant_id", sa.Integer(), nullable=True),
            sa.Column("reference_month", sa.String(), nullable=True),
            sa.Column("status", sa.String(), server_default="PENDING", nullable=True),
            sa.Column("file_path", sa.String(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=True),
        )
        op.create_index("ix_reports_id", "reports", ["id"], unique=False)
        op.create_index("ix_reports_tenant_id", "reports", ["tenant_id"], unique=False)
        op.create_index("ix_reports_reference_month", "reports", ["reference_month"], unique=False)


def downgrade() -> None:
    op.drop_table("reports")
    op.drop_table("invoices")
    op.drop_table("service_orders")
    op.drop_table("contracts")
