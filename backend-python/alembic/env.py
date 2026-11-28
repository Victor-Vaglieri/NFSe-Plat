import os
from logging.config import fileConfig

from alembic.script import revision as alembic_revision
from sqlalchemy import engine_from_config, pool

# Register all ORM models so metadata is complete
import app.models.api_key  # noqa: F401
import app.models.auth_session  # noqa: F401
import app.models.contract  # noqa: F401
import app.models.invitation  # noqa: F401
import app.models.invoice  # noqa: F401
import app.models.report  # noqa: F401
import app.models.service_order  # noqa: F401
import app.models.tenant  # noqa: F401
import app.models.user  # noqa: F401
from alembic import context
from app.core.db_url import normalize_database_url
from app.database import BaseApp, BaseAuth

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

x_args = context.get_x_argument(as_dictionary=True)
target = x_args.get("target", "app").strip().lower()
if target not in ("auth", "app"):
    raise ValueError(f"Unsupported alembic -x target={target!r}; expected 'auth' or 'app'.")

script_dir = os.path.dirname(os.path.abspath(__file__))
if target == "auth":
    target_metadata = BaseAuth.metadata
    version_table = "alembic_version_auth"
    version_location = os.path.join(script_dir, "versions_auth")
    env_var_name = "AUTH_DATABASE_URL"
    dev_fallback_url = "sqlite:///../auth.db"
else:
    target_metadata = BaseApp.metadata
    version_table = "alembic_version_app"
    version_location = os.path.join(script_dir, "versions_app")
    env_var_name = "APP_DATABASE_URL"
    dev_fallback_url = "sqlite:///../nfse.db"

explicit_url = (x_args.get("url") or os.environ.get(env_var_name) or "").strip()
is_production = os.environ.get("ENVIRONMENT", "").strip().lower() == "production"
if not explicit_url:
    if is_production:
        legacy_hint = (
            " Legacy single DATABASE_URL is not supported for split Auth/App migrations."
            if os.environ.get("DATABASE_URL")
            else ""
        )
        raise ValueError(
            f"Production Alembic migration for target={target!r} requires explicit {env_var_name} "
            f"(or -x url=...).{legacy_hint}"
        )
    explicit_url = dev_fallback_url

db_url = normalize_database_url(explicit_url)
config.set_main_option("sqlalchemy.url", db_url)
config.set_main_option("version_locations", version_location)
context.script.version_locations = [version_location]
context.script.revision_map = alembic_revision.RevisionMap(context.script._load_revisions)


def run_migrations_offline() -> None:
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        version_table=version_table,
        render_as_batch=url.startswith("sqlite"),
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            version_table=version_table,
            render_as_batch=connection.dialect.name == "sqlite",
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
