from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

from app.core.db_url import normalize_database_url

# Declarative bases are defined without importing Settings so Alembic migrations
# can inspect ORM metadata without requiring application runtime secrets (e.g. SECRET_KEY).
BaseAuth = declarative_base()
BaseApp = declarative_base()


def create_db_engine(database_url: str):
    normalized = normalize_database_url(database_url)
    connect_args = {"check_same_thread": False} if normalized.startswith("sqlite") else {}
    return create_engine(normalized, connect_args=connect_args)


def _init_runtime_engines() -> None:
    if "engine_auth" in globals() and "engine_app" in globals():
        return
    from app.core.config import settings

    if "engine_auth" not in globals():
        eng_auth = create_db_engine(settings.AUTH_DATABASE_URL)
        globals()["engine_auth"] = eng_auth
        globals()["SessionLocalAuth"] = sessionmaker(autocommit=False, autoflush=False, bind=eng_auth)

    if "engine_app" not in globals():
        eng_app = create_db_engine(settings.APP_DATABASE_URL)
        globals()["engine_app"] = eng_app
        globals()["SessionLocalApp"] = sessionmaker(autocommit=False, autoflush=False, bind=eng_app)


def __getattr__(name: str):
    if name in ("engine_auth", "SessionLocalAuth", "engine_app", "SessionLocalApp"):
        _init_runtime_engines()
        return globals()[name]
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def get_db_auth():
    session_factory = globals().get("SessionLocalAuth")
    if session_factory is None:
        _init_runtime_engines()
        session_factory = globals()["SessionLocalAuth"]
    db = session_factory()
    try:
        yield db
    finally:
        db.close()


def get_db_app():
    session_factory = globals().get("SessionLocalApp")
    if session_factory is None:
        _init_runtime_engines()
        session_factory = globals()["SessionLocalApp"]
    db = session_factory()
    try:
        yield db
    finally:
        db.close()
