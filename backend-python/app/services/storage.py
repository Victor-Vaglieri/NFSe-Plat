import re
import uuid
from pathlib import Path
from typing import Union

from app.core.config import settings


class PathTraversalError(ValueError):
    """Raised when a storage key attempts to escape the configured storage root."""


class DocumentStorage:
    """Private tenant-scoped document storage outside the public web root."""

    _SAFE_CATEGORY_RE = re.compile(r"^[a-z0-9_]+$")
    _SAFE_EXT_RE = re.compile(r"^\.[a-z0-9]{1,8}$")

    def __init__(self, root_dir: Union[str, Path, None] = None):
        self.root = Path(root_dir if root_dir is not None else settings.UPLOAD_DIR).resolve()

    def ensure_root(self) -> Path:
        self.root.mkdir(parents=True, exist_ok=True)
        return self.root

    def resolve_path(self, storage_key: str) -> Path:
        if not storage_key or not isinstance(storage_key, str):
            raise PathTraversalError("Storage key must be a non-empty string.")
        if "\x00" in storage_key:
            raise PathTraversalError("Null byte not allowed in storage key.")

        normalized = storage_key.replace("\\", "/")
        if normalized.startswith("/") or re.match(r"^[A-Za-z]:", normalized):
            raise PathTraversalError("Absolute paths are not allowed in storage keys.")

        parts = [p for p in normalized.split("/") if p not in ("", ".")]
        if any(p == ".." for p in parts):
            raise PathTraversalError("Parent directory traversal is not allowed.")

        # Strip legacy 'uploads/' prefix if migrating older relative DB keys
        if parts and parts[0] == "uploads":
            parts = parts[1:]
        if not parts:
            raise PathTraversalError("Storage key resolved to empty path.")

        candidate = (self.root / Path(*parts)).resolve()
        if not candidate.is_relative_to(self.root):
            raise PathTraversalError("Resolved path escapes storage root.")
        return candidate

    def save_bytes(self, tenant_id: int, category: str, extension: str, data: bytes) -> str:
        if tenant_id <= 0:
            raise ValueError("Invalid tenant_id.")
        cat = category.strip().lower()
        if not self._SAFE_CATEGORY_RE.match(cat):
            raise ValueError(f"Invalid storage category: {category!r}")
        ext = extension.strip().lower()
        if not ext.startswith("."):
            ext = "." + ext
        if not self._SAFE_EXT_RE.match(ext):
            raise ValueError(f"Invalid file extension: {extension!r}")

        storage_key = f"tenant_{tenant_id}/{cat}/{uuid.uuid4().hex}{ext}"
        dest = self.resolve_path(storage_key)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        return storage_key

    def get_existing_path(self, storage_key: str) -> Path:
        path = self.resolve_path(storage_key)
        if not path.is_file():
            raise FileNotFoundError(f"Stored file not found for key: {storage_key}")
        return path

    def delete(self, storage_key: str) -> None:
        if not storage_key:
            return
        try:
            path = self.resolve_path(storage_key)
            if path.is_file():
                path.unlink()
        except (PathTraversalError, OSError):
            pass


def get_document_storage() -> DocumentStorage:
    return DocumentStorage(settings.UPLOAD_DIR)
