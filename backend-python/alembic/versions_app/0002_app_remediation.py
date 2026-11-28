"""App remediation: simulation columns, XML path, and composite invoice indexes.

Revision ID: 0002_app_remediation
Revises: 0001_baseline_app
Create Date: 2026-11-27
"""
import sqlalchemy as sa

from alembic import op

revision = "0002_app_remediation"
down_revision = "0001_baseline_app"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    inv_cols = {c["name"] for c in insp.get_columns("invoices")}
    inv_indexes = {idx["name"] for idx in insp.get_indexes("invoices")}

    with op.batch_alter_table("invoices") as batch_op:
        if "is_simulated" not in inv_cols:
            batch_op.add_column(
                sa.Column("is_simulated", sa.Boolean(), nullable=False, server_default=sa.false())
            )
        if "environment" not in inv_cols:
            batch_op.add_column(
                sa.Column("environment", sa.String(), nullable=False, server_default="UPLOAD")
            )
        if "xml_file_path" not in inv_cols:
            batch_op.add_column(sa.Column("xml_file_path", sa.String(), nullable=True))

    if "ix_invoices_tenant_issue_date" not in inv_indexes:
        op.create_index("ix_invoices_tenant_issue_date", "invoices", ["tenant_id", "issue_date"], unique=False)
    if "ix_invoices_tenant_created_at" not in inv_indexes:
        op.create_index("ix_invoices_tenant_created_at", "invoices", ["tenant_id", "created_at"], unique=False)
    if "ix_invoices_tenant_status" not in inv_indexes:
        op.create_index("ix_invoices_tenant_status", "invoices", ["tenant_id", "status"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_invoices_tenant_status", table_name="invoices")
    op.drop_index("ix_invoices_tenant_created_at", table_name="invoices")
    op.drop_index("ix_invoices_tenant_issue_date", table_name="invoices")
    with op.batch_alter_table("invoices") as batch_op:
        batch_op.drop_column("xml_file_path")
        batch_op.drop_column("environment")
        batch_op.drop_column("is_simulated")
