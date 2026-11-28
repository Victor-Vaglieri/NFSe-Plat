import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

import yaml

from app.core.config import Settings

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_ROOT = Path(__file__).resolve().parents[1]


class TestDocsAndConfigConsistency:
    def test_readme_is_valid_utf8_without_mojibake_and_documents_accurate_status(self):
        readme_path = REPO_ROOT / "README.md"
        raw = readme_path.read_bytes()
        text = raw.decode("utf-8")

        mojibake_markers = ["Ã¡", "Ã£", "Ã§", "Ã©", "Ã³", "Ãº", "â€", "\ufffd"]
        for marker in mojibake_markers:
            assert marker not in text, f"Found mojibake marker {marker!r} in README.md"

        # Accurate documentation of simulation-only billing, Alembic migrations, and split DB env vars
        assert "SIMULATION" in text or "SIMULADA" in text
        assert "alembic" in text.lower()
        assert "AUTH_DATABASE_URL" in text
        assert "APP_DATABASE_URL" in text
        assert "UPLOAD_DIR" in text
        assert "CORS_ALLOWED_ORIGINS" in text
        assert "BILLING_MODE" in text
        assert "pytest" in text
        assert "legados/H2" not in text, "README.md must not claim H2 is excluded from pytest/ruff scope"
        assert "0002_auth_remediation" in text and "TENANT_ADMIN" in text

    def test_coverage_artifact_removed_and_gitignored(self):
        gitignore_text = (REPO_ROOT / ".gitignore").read_text(encoding="utf-8")
        gitignore_lines = {ln.strip() for ln in gitignore_text.splitlines()}
        assert ".coverage" in gitignore_lines, ".gitignore must ignore .coverage"
        assert not (BACKEND_ROOT / ".coverage").exists(), "backend-python/.coverage must not remain in workspace"

    def test_render_yaml_matches_settings_and_defines_persistent_disk(self):
        render_path = REPO_ROOT / "render.yaml"
        data = yaml.safe_load(render_path.read_text(encoding="utf-8"))
        services = data.get("services", [])
        assert services, "render.yaml must define services"
        py_svc = next((s for s in services if s.get("name") == "nfse-backend-python"), None)
        assert py_svc is not None

        env_keys = {item["key"] for item in py_svc.get("envVars", [])}
        assert "DATABASE_URL" not in env_keys, "Legacy single DATABASE_URL must be replaced by AUTH/APP DB URLs"
        required_keys = {
            "ENVIRONMENT",
            "AUTH_DATABASE_URL",
            "APP_DATABASE_URL",
            "UPLOAD_DIR",
            "SECRET_KEY",
            "CORS_ALLOWED_ORIGINS",
            "BILLING_MODE",
        }
        assert required_keys.issubset(env_keys), f"Missing keys in render.yaml: {required_keys - env_keys}"

        settings_fields = set(Settings.model_fields.keys())
        non_settings_render_keys = {"PYTHON_VERSION"}
        unknown_keys = env_keys - settings_fields - non_settings_render_keys
        assert not unknown_keys, f"Env vars in render.yaml not present in Settings: {unknown_keys}"

        # Persistent disk outside public web root (D7)
        disk = py_svc.get("disk")
        assert disk is not None, "render.yaml must configure a Render persistent disk"
        assert disk.get("mountPath"), "render.yaml disk must define mountPath"
        upload_dir_val = next(
            (item.get("value") for item in py_svc["envVars"] if item["key"] == "UPLOAD_DIR"), ""
        )
        assert upload_dir_val.startswith(disk["mountPath"])

        # Alembic migration command present
        pre_deploy = py_svc.get("preDeployCommand", "") or py_svc.get("startCommand", "")
        assert "alembic" in pre_deploy and "target=auth" in pre_deploy and "target=app" in pre_deploy

    def test_python_env_example_matches_settings(self):
        env_example = BACKEND_ROOT / ".env.example"
        lines = env_example.read_text(encoding="utf-8").splitlines()
        keys = set()
        for line in lines:
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            m = re.match(r"^([A-Z0-9_]+)\s*=", stripped)
            if m:
                keys.add(m.group(1))

        assert "DATABASE_URL" not in keys, "Legacy DATABASE_URL must not appear in .env.example"
        required = {
            "ENVIRONMENT",
            "SECRET_KEY",
            "AUTH_DATABASE_URL",
            "APP_DATABASE_URL",
            "UPLOAD_DIR",
            "CORS_ALLOWED_ORIGINS",
            "BILLING_MODE",
        }
        assert required.issubset(keys), f"Missing keys in .env.example: {required - keys}"

        settings_fields = set(Settings.model_fields.keys())
        unknown = keys - settings_fields
        assert not unknown, f"Keys in .env.example not in Settings: {unknown}"

    def test_readme_documented_ruff_command_succeeds_cleanly(self):
        readme_text = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
        ruff_lines = [line.strip() for line in readme_text.splitlines() if line.strip().startswith("ruff check ")]
        assert ruff_lines, "README.md must document a runnable 'ruff check ...' command"

        ruff_exe = Path(sys.executable).parent / ("ruff.exe" if os.name == "nt" else "ruff")
        for cmd_line in ruff_lines:
            args = shlex.split(cmd_line)
            proc = subprocess.run(
                [str(ruff_exe), *args[1:]],
                cwd=str(BACKEND_ROOT),
                capture_output=True,
                text=True,
            )
            assert proc.returncode == 0, (
                f"README lint command '{cmd_line}' failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
            )
