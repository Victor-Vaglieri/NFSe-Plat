import os
import sqlite3
import subprocess
import sys
from pathlib import Path

from sqlalchemy import create_engine, inspect

from tests.conftest import BACKEND_ROOT, TEST_SECRET_KEY, run_alembic


class TestNoRuntimeAutoDDL:
    def test_importing_app_main_executes_zero_ddl(self, tmp_path: Path):
        auth_db = tmp_path / "empty_auth.db"
        app_db = tmp_path / "empty_app.db"
        upload_dir = tmp_path / "uploads"
        upload_dir.mkdir()

        env = os.environ.copy()
        env["ENVIRONMENT"] = "test"
        env["SECRET_KEY"] = TEST_SECRET_KEY
        env["AUTH_DATABASE_URL"] = f"sqlite:///{auth_db.as_posix()}"
        env["APP_DATABASE_URL"] = f"sqlite:///{app_db.as_posix()}"
        env["UPLOAD_DIR"] = str(upload_dir)

        proc = subprocess.run(
            [sys.executable, "-c", "import app.main; print('IMPORTED_OK')"],
            cwd=str(BACKEND_ROOT),
            env=env,
            capture_output=True,
            text=True,
        )
        assert proc.returncode == 0, f"Importing app.main failed: {proc.stderr}"
        assert "IMPORTED_OK" in proc.stdout

        # Neither DB should have tables auto-created by importing app.main
        for db_file in (auth_db, app_db):
            if db_file.exists():
                conn = sqlite3.connect(str(db_file))
                tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
                conn.close()
                assert tables == [], f"Unexpected auto-created tables in {db_file.name}: {tables}"


class TestAlembicMigrations:
    def test_upgrade_head_on_empty_databases_creates_full_schema_and_indexes(self, tmp_path: Path):
        auth_url = f"sqlite:///{(tmp_path / 'auth.db').as_posix()}"
        app_url = f"sqlite:///{(tmp_path / 'app.db').as_posix()}"

        res_auth = run_alembic("auth", ["upgrade", "head"], auth_url)
        assert res_auth.returncode == 0, f"{res_auth.stderr}\n{res_auth.stdout}"
        res_app = run_alembic("app", ["upgrade", "head"], app_url)
        assert res_app.returncode == 0, f"{res_app.stderr}\n{res_app.stdout}"

        eng_auth = create_engine(auth_url)
        insp_auth = inspect(eng_auth)
        auth_tables = set(insp_auth.get_table_names())
        assert {"tenants", "users", "api_keys", "tenant_invitations", "refresh_tokens", "revoked_tokens"}.issubset(
            auth_tables
        )
        user_cols = {c["name"] for c in insp_auth.get_columns("users")}
        assert "role" in user_cols
        tenant_cols = {c["name"] for c in insp_auth.get_columns("tenants")}
        assert {
            "uf",
            "cod_mun",
            "tax_regime",
            "ind_ativ",
            "cprb_enabled",
            "accountant_name",
            "accountant_cpf",
            "accountant_crc",
            "pis_darf_cod_rec",
            "cofins_darf_cod_rec",
        }.issubset(tenant_cols)
        eng_auth.dispose()

        eng_app = create_engine(app_url)
        insp_app = inspect(eng_app)
        app_tables = set(insp_app.get_table_names())
        assert {"contracts", "service_orders", "invoices", "reports"}.issubset(app_tables)
        inv_cols = {c["name"] for c in insp_app.get_columns("invoices")}
        assert {
            "is_simulated",
            "environment",
            "xml_file_path",
            "recipient_name",
            "recipient_cod_pais",
            "recipient_cod_mun",
            "recipient_address",
            "cst_pis",
            "cst_cofins",
            "aliq_pis",
            "aliq_cofins",
            "nat_rec",
        }.issubset(inv_cols)
        inv_indexes = {idx["name"] for idx in insp_app.get_indexes("invoices")}
        assert {
            "ix_invoices_tenant_issue_date",
            "ix_invoices_tenant_created_at",
            "ix_invoices_tenant_status",
        }.issubset(inv_indexes)
        eng_app.dispose()

    def test_upgrade_from_pre_remediation_baseline_preserves_existing_data(self, tmp_path: Path):
        auth_db = tmp_path / "legacy_auth.db"
        app_db = tmp_path / "legacy_app.db"
        auth_url = f"sqlite:///{auth_db.as_posix()}"
        app_url = f"sqlite:///{app_db.as_posix()}"

        # Seed legacy pre-remediation tables without alembic_version
        conn_auth = sqlite3.connect(str(auth_db))
        conn_auth.executescript(
            """
            CREATE TABLE tenants (
                id INTEGER PRIMARY KEY,
                name VARCHAR,
                cnpj VARCHAR UNIQUE,
                is_active BOOLEAN DEFAULT 1,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE users (
                id INTEGER PRIMARY KEY,
                tenant_id INTEGER REFERENCES tenants(id),
                email VARCHAR NOT NULL UNIQUE,
                hashed_password VARCHAR NOT NULL,
                full_name VARCHAR,
                is_active BOOLEAN DEFAULT 1,
                is_superuser BOOLEAN DEFAULT 0,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE api_keys (
                id INTEGER PRIMARY KEY,
                tenant_id INTEGER,
                key_hash VARCHAR UNIQUE,
                name VARCHAR,
                is_active BOOLEAN DEFAULT 1,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            );
            INSERT INTO tenants (id, name, cnpj) VALUES (1, 'Legacy Co', '11222333000181');
            INSERT INTO users (id, tenant_id, email, hashed_password, full_name)
                VALUES (1, 1, 'legacy@co.com', '$2b$12$dummyhash', 'Legacy Owner');
            """
        )
        conn_auth.commit()
        conn_auth.close()

        conn_app = sqlite3.connect(str(app_db))
        conn_app.executescript(
            """
            CREATE TABLE contracts (
                id INTEGER PRIMARY KEY,
                tenant_id INTEGER,
                client_name VARCHAR,
                client_cnpj VARCHAR,
                start_date DATETIME,
                end_date DATETIME,
                total_value FLOAT,
                status VARCHAR DEFAULT 'ACTIVE',
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE service_orders (
                id INTEGER PRIMARY KEY,
                tenant_id INTEGER,
                contract_id INTEGER REFERENCES contracts(id),
                description TEXT,
                execution_date DATETIME,
                value FLOAT,
                status VARCHAR DEFAULT 'PENDING',
                file_path VARCHAR,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE invoices (
                id INTEGER PRIMARY KEY,
                tenant_id INTEGER,
                document_type VARCHAR DEFAULT 'NFS-e',
                invoice_number VARCHAR,
                issuer_cnpj VARCHAR,
                issuer_name VARCHAR,
                recipient_cnpj VARCHAR,
                description VARCHAR,
                total_value FLOAT,
                issue_date DATETIME,
                status VARCHAR DEFAULT 'PENDING',
                file_path VARCHAR,
                raw_extracted_text TEXT,
                service_order_id INTEGER REFERENCES service_orders(id),
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE reports (
                id INTEGER PRIMARY KEY,
                tenant_id INTEGER,
                reference_month VARCHAR,
                status VARCHAR DEFAULT 'PENDING',
                file_path VARCHAR,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            );
            INSERT INTO invoices (id, tenant_id, invoice_number, total_value, status)
                VALUES (10, 1, 'NF-001', 1500.0, 'PROCESSADO');
            """
        )
        conn_app.commit()
        conn_app.close()

        # Run Alembic upgrade head directly on pre-existing DBs
        res_auth = run_alembic("auth", ["upgrade", "head"], auth_url)
        assert res_auth.returncode == 0, f"{res_auth.stderr}\n{res_auth.stdout}"
        res_app = run_alembic("app", ["upgrade", "head"], app_url)
        assert res_app.returncode == 0, f"{res_app.stderr}\n{res_app.stdout}"

        # Verify legacy rows survived intact with safe defaults
        conn_auth = sqlite3.connect(str(auth_db))
        row_user = conn_auth.execute("SELECT email, role FROM users WHERE id = 1").fetchone()
        conn_auth.close()
        assert row_user == ("legacy@co.com", "MEMBER")

        conn_app = sqlite3.connect(str(app_db))
        row_inv = conn_app.execute(
            "SELECT invoice_number, total_value, is_simulated FROM invoices WHERE id = 10"
        ).fetchone()
        conn_app.close()
        assert row_inv == ("NF-001", 1500.0, 0)

    def test_downgrade_and_reupgrade_roundtrip(self, tmp_path: Path):
        auth_url = f"sqlite:///{(tmp_path / 'rt_auth.db').as_posix()}"
        app_url = f"sqlite:///{(tmp_path / 'rt_app.db').as_posix()}"

        for target, url in (("auth", auth_url), ("app", app_url)):
            assert run_alembic(target, ["upgrade", "head"], url).returncode == 0
            down = run_alembic(target, ["downgrade", "-1"], url)
            assert down.returncode == 0, f"{target} downgrade -1 failed: {down.stderr}"
            up = run_alembic(target, ["upgrade", "head"], url)
            assert up.returncode == 0, f"{target} re-upgrade failed: {up.stderr}"

    def test_alembic_cli_runs_without_secret_key_env_var(self, tmp_path: Path):
        auth_url = f"sqlite:///{(tmp_path / 'nosecret_auth.db').as_posix()}"
        app_url = f"sqlite:///{(tmp_path / 'nosecret_app.db').as_posix()}"
        alembic_exe = Path(sys.executable).parent / ("alembic.exe" if os.name == "nt" else "alembic")

        for target, env_var, db_url in (
            ("auth", "AUTH_DATABASE_URL", auth_url),
            ("app", "APP_DATABASE_URL", app_url),
        ):
            clean_env = {k: v for k, v in os.environ.items() if k not in ("SECRET_KEY", "AUTH_DATABASE_URL", "APP_DATABASE_URL", "UPLOAD_DIR")}
            clean_env["ENVIRONMENT"] = "production"
            clean_env[env_var] = db_url

            proc = subprocess.run(
                [str(alembic_exe), "-c", str(BACKEND_ROOT / "alembic.ini"), "-x", f"target={target}", "upgrade", "head"],
                cwd=str(BACKEND_ROOT),
                env=clean_env,
                capture_output=True,
                text=True,
            )
            assert proc.returncode == 0, (
                f"Alembic {target} upgrade failed without SECRET_KEY:\nSTDOUT: {proc.stdout}\nSTDERR: {proc.stderr}"
            )

        eng_auth = create_engine(auth_url)
        assert {"tenants", "users", "tenant_invitations", "refresh_tokens", "revoked_tokens"}.issubset(
            set(inspect(eng_auth).get_table_names())
        )
        eng_auth.dispose()

        eng_app = create_engine(app_url)
        assert {"contracts", "service_orders", "invoices", "reports"}.issubset(
            set(inspect(eng_app).get_table_names())
        )
        eng_app.dispose()

    def test_baseline_formatted_cnpj_normalized_and_collisions_fail_safe(self, tmp_path: Path):
        # 1. Baseline DB with legacy formatted CNPJ normalizes to 14 digits on upgrade
        auth_db = tmp_path / "formatted_auth.db"
        auth_url = f"sqlite:///{auth_db.as_posix()}"
        conn = sqlite3.connect(str(auth_db))
        conn.executescript(
            """
            CREATE TABLE tenants (
                id INTEGER PRIMARY KEY,
                name VARCHAR,
                cnpj VARCHAR UNIQUE,
                is_active BOOLEAN DEFAULT 1,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE users (
                id INTEGER PRIMARY KEY,
                tenant_id INTEGER REFERENCES tenants(id),
                email VARCHAR NOT NULL UNIQUE,
                hashed_password VARCHAR NOT NULL,
                full_name VARCHAR,
                is_active BOOLEAN DEFAULT 1,
                is_superuser BOOLEAN DEFAULT 0,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE api_keys (
                id INTEGER PRIMARY KEY,
                tenant_id INTEGER,
                key_hash VARCHAR UNIQUE,
                name VARCHAR,
                is_active BOOLEAN DEFAULT 1,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            );
            INSERT INTO tenants (id, name, cnpj) VALUES (1, 'Legacy Punctuated LTDA', '11.222.333/0001-81');
            """
        )
        conn.commit()
        conn.close()

        res = run_alembic("auth", ["upgrade", "head"], auth_url)
        assert res.returncode == 0, f"{res.stderr}\n{res.stdout}"
        conn = sqlite3.connect(str(auth_db))
        stored_cnpj = conn.execute("SELECT cnpj FROM tenants WHERE id = 1").fetchone()[0]
        conn.close()
        assert stored_cnpj == "11222333000181"

        # 2. Collision between formatted and digits-only legacy rows fails safely without corrupting data
        colliding_db = tmp_path / "colliding_auth.db"
        colliding_url = f"sqlite:///{colliding_db.as_posix()}"
        conn2 = sqlite3.connect(str(colliding_db))
        conn2.executescript(
            """
            CREATE TABLE tenants (
                id INTEGER PRIMARY KEY,
                name VARCHAR,
                cnpj VARCHAR UNIQUE,
                is_active BOOLEAN DEFAULT 1,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE users (
                id INTEGER PRIMARY KEY,
                tenant_id INTEGER REFERENCES tenants(id),
                email VARCHAR NOT NULL UNIQUE,
                hashed_password VARCHAR NOT NULL,
                full_name VARCHAR,
                is_active BOOLEAN DEFAULT 1,
                is_superuser BOOLEAN DEFAULT 0,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE api_keys (
                id INTEGER PRIMARY KEY,
                tenant_id INTEGER,
                key_hash VARCHAR UNIQUE,
                name VARCHAR,
                is_active BOOLEAN DEFAULT 1,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            );
            INSERT INTO tenants (id, name, cnpj) VALUES (1, 'Tenant A', '11.222.333/0001-81');
            INSERT INTO tenants (id, name, cnpj) VALUES (2, 'Tenant B', '11222333000181');
            """
        )
        conn2.commit()
        conn2.close()

        res_col = run_alembic("auth", ["upgrade", "head"], colliding_url)
        assert res_col.returncode != 0
        assert "11222333000181" in (res_col.stderr + res_col.stdout)

    def test_alembic_production_without_explicit_url_fails_fast_no_sqlite_fallback(self, tmp_path: Path):
        alembic_exe = Path(sys.executable).parent / ("alembic.exe" if os.name == "nt" else "alembic")

        for target, required_var in (("auth", "AUTH_DATABASE_URL"), ("app", "APP_DATABASE_URL")):
            clean_env = {
                k: v
                for k, v in os.environ.items()
                if k not in ("SECRET_KEY", "AUTH_DATABASE_URL", "APP_DATABASE_URL", "UPLOAD_DIR")
            }
            clean_env["ENVIRONMENT"] = "production"
            clean_env["DATABASE_URL"] = "postgresql://legacy:pass@db.example.com:5432/single"

            proc = subprocess.run(
                [str(alembic_exe), "-c", str(BACKEND_ROOT / "alembic.ini"), "-x", f"target={target}", "upgrade", "head"],
                cwd=str(BACKEND_ROOT),
                env=clean_env,
                capture_output=True,
                text=True,
            )
            assert proc.returncode != 0, f"Expected production Alembic {target} to fail without {required_var}"
            assert required_var in (proc.stderr + proc.stdout)
