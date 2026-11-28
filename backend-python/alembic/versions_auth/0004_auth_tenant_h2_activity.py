"""Add H2 activity and CPRB flags to tenants for EFD-Contribuições scope enforcement.

Revision ID: 0004_auth_tenant_h2_activity
Revises: 0003_auth_tenant_fiscal
Create Date: 2026-11-27
"""
import sqlalchemy as sa

from alembic import op

revision = "0004_auth_tenant_h2_activity"
down_revision = "0003_auth_tenant_fiscal"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    existing_cols = {c["name"] for c in insp.get_columns("tenants")}

    with op.batch_alter_table("tenants") as batch_op:
        if "ind_ativ" not in existing_cols:
            batch_op.add_column(sa.Column("ind_ativ", sa.String(length=1), nullable=False, server_default="1"))
        if "cprb_enabled" not in existing_cols:
            batch_op.add_column(
                sa.Column("cprb_enabled", sa.Boolean(), nullable=False, server_default=sa.false())
            )


def downgrade() -> None:
    with op.batch_alter_table("tenants") as batch_op:
        batch_op.drop_column("cprb_enabled")
        batch_op.drop_column("ind_ativ")
