"""Baseline Auth DB schema (preserves existing pre-remediation tables/data).

Revision ID: 0001_baseline_auth
Revises:
Create Date: 2026-11-27
"""
import sqlalchemy as sa

from alembic import op

revision = "0001_baseline_auth"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    existing_tables = set(sa.inspect(bind).get_table_names())

    if "tenants" not in existing_tables:
        op.create_table(
            "tenants",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("name", sa.String(), nullable=True),
            sa.Column("cnpj", sa.String(), nullable=True),
            sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=True),
        )
        op.create_index("ix_tenants_id", "tenants", ["id"], unique=False)
        op.create_index("ix_tenants_name", "tenants", ["name"], unique=False)
        op.create_index("ix_tenants_cnpj", "tenants", ["cnpj"], unique=True)

    if "users" not in existing_tables:
        op.create_table(
            "users",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id"), nullable=True),
            sa.Column("email", sa.String(), nullable=False),
            sa.Column("hashed_password", sa.String(), nullable=False),
            sa.Column("full_name", sa.String(), nullable=True),
            sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=True),
            sa.Column("is_superuser", sa.Boolean(), server_default=sa.false(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=True),
        )
        op.create_index("ix_users_id", "users", ["id"], unique=False)
        op.create_index("ix_users_tenant_id", "users", ["tenant_id"], unique=False)
        op.create_index("ix_users_email", "users", ["email"], unique=True)

    if "api_keys" not in existing_tables:
        op.create_table(
            "api_keys",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("tenant_id", sa.Integer(), nullable=True),
            sa.Column("key_hash", sa.String(), nullable=True),
            sa.Column("name", sa.String(), nullable=True),
            sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=True),
        )
        op.create_index("ix_api_keys_id", "api_keys", ["id"], unique=False)
        op.create_index("ix_api_keys_tenant_id", "api_keys", ["tenant_id"], unique=False)
        op.create_index("ix_api_keys_key_hash", "api_keys", ["key_hash"], unique=True)


def downgrade() -> None:
    op.drop_table("api_keys")
    op.drop_table("users")
    op.drop_table("tenants")
