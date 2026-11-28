"""Auth remediation: user roles, legacy CNPJ normalization, tenant invitations, revocable refresh & revoked tokens.

Revision ID: 0002_auth_remediation
Revises: 0001_baseline_auth
Create Date: 2026-11-27
"""
import re

import sqlalchemy as sa

from alembic import op

revision = "0002_auth_remediation"
down_revision = "0001_baseline_auth"
branch_labels = None
depends_on = None


def _normalize_legacy_tenant_cnpjs(bind) -> None:
    tenants_table = sa.table(
        "tenants",
        sa.column("id", sa.Integer),
        sa.column("cnpj", sa.String),
    )
    rows = bind.execute(sa.select(tenants_table.c.id, tenants_table.c.cnpj)).fetchall()

    by_normalized: dict[str, list[tuple[int, str]]] = {}
    updates: list[tuple[int, str]] = []
    for tenant_id, raw_cnpj in rows:
        if raw_cnpj is None:
            continue
        digits = re.sub(r"\D", "", str(raw_cnpj))
        if not digits:
            continue
        by_normalized.setdefault(digits, []).append((tenant_id, raw_cnpj))
        if raw_cnpj != digits:
            updates.append((tenant_id, digits))

    collisions = {cnpj: entries for cnpj, entries in by_normalized.items() if len(entries) > 1}
    if collisions:
        details = "; ".join(
            f"cnpj={cnpj} -> tenant_ids={[tid for tid, _ in entries]}"
            for cnpj, entries in sorted(collisions.items())
        )
        raise RuntimeError(
            f"Cannot normalize legacy tenants.cnpj due to duplicate CNPJ collision(s): {details}. "
            "Resolve duplicate tenant records manually before re-running migration."
        )

    for tenant_id, normalized_cnpj in updates:
        bind.execute(
            tenants_table.update()
            .where(tenants_table.c.id == tenant_id)
            .values(cnpj=normalized_cnpj)
        )


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    existing_tables = set(insp.get_table_names())

    if "tenants" in existing_tables:
        _normalize_legacy_tenant_cnpjs(bind)

    user_cols = {c["name"] for c in insp.get_columns("users")}
    if "role" not in user_cols:
        with op.batch_alter_table("users") as batch_op:
            batch_op.add_column(
                sa.Column("role", sa.String(), nullable=False, server_default="MEMBER")
            )

    if "tenant_invitations" not in existing_tables:
        op.create_table(
            "tenant_invitations",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id"), nullable=False),
            sa.Column("email", sa.String(), nullable=False),
            sa.Column("role", sa.String(), nullable=False, server_default="MEMBER"),
            sa.Column("token_hash", sa.String(), nullable=False),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_by_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=True),
        )
        op.create_index("ix_tenant_invitations_id", "tenant_invitations", ["id"], unique=False)
        op.create_index("ix_tenant_invitations_tenant_id", "tenant_invitations", ["tenant_id"], unique=False)
        op.create_index("ix_tenant_invitations_email", "tenant_invitations", ["email"], unique=False)
        op.create_index("ix_tenant_invitations_token_hash", "tenant_invitations", ["token_hash"], unique=True)

    if "refresh_tokens" not in existing_tables:
        op.create_table(
            "refresh_tokens",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
            sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id"), nullable=False),
            sa.Column("jti", sa.String(), nullable=False),
            sa.Column("token_hash", sa.String(), nullable=False),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=True),
        )
        op.create_index("ix_refresh_tokens_id", "refresh_tokens", ["id"], unique=False)
        op.create_index("ix_refresh_tokens_user_id", "refresh_tokens", ["user_id"], unique=False)
        op.create_index("ix_refresh_tokens_tenant_id", "refresh_tokens", ["tenant_id"], unique=False)
        op.create_index("ix_refresh_tokens_jti", "refresh_tokens", ["jti"], unique=True)
        op.create_index("ix_refresh_tokens_token_hash", "refresh_tokens", ["token_hash"], unique=True)

    if "revoked_tokens" not in existing_tables:
        op.create_table(
            "revoked_tokens",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("jti", sa.String(), nullable=False),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("revoked_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=True),
        )
        op.create_index("ix_revoked_tokens_id", "revoked_tokens", ["id"], unique=False)
        op.create_index("ix_revoked_tokens_jti", "revoked_tokens", ["jti"], unique=True)


def downgrade() -> None:
    op.drop_table("revoked_tokens")
    op.drop_table("refresh_tokens")
    op.drop_table("tenant_invitations")
    with op.batch_alter_table("users") as batch_op:
        batch_op.drop_column("role")
