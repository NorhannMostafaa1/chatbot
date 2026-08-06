"""
File storage abstraction. Only the 'local' backend (STORAGE_BACKEND=local,
the default) is implemented. S3/MinIO (STORAGE_BACKEND=s3/minio) are
configured for in settings.py and referenced in docker-compose.yml's
optional minio service, but not implemented here — a real S3-compatible
backend would follow the same interface (save_file/read_file/delete_file)
using boto3, swapped in behind get_storage_backend() below with no
changes needed anywhere else in the codebase.
"""
import hashlib
import os
import uuid
from pathlib import Path

from app.core.config import settings
from app.exceptions import AppError


class StorageError(AppError):
    status_code = 500
    error_code = "storage_error"


class LocalStorageBackend:
    def __init__(self, base_path: str | None = None):
        self.base_path = Path(base_path or settings.LOCAL_STORAGE_PATH)
        self.base_path.mkdir(parents=True, exist_ok=True)

    def save_file(self, tenant_id: uuid.UUID, original_name: str, file_bytes: bytes) -> tuple[str, str, str]:
        """Returns (stored_name, storage_path, checksum)."""
        extension = Path(original_name).suffix.lower()
        stored_name = f"{uuid.uuid4().hex}{extension}"
        tenant_dir = self.base_path / str(tenant_id)
        tenant_dir.mkdir(parents=True, exist_ok=True)
        full_path = tenant_dir / stored_name

        try:
            full_path.write_bytes(file_bytes)
        except OSError as exc:
            raise StorageError(f"Could not write file to storage: {exc}") from exc

        checksum = hashlib.sha256(file_bytes).hexdigest()
        return stored_name, str(full_path), checksum

    def read_file(self, storage_path: str) -> bytes:
        try:
            return Path(storage_path).read_bytes()
        except OSError as exc:
            raise StorageError(f"Could not read file from storage: {exc}") from exc

    def delete_file(self, storage_path: str) -> None:
        try:
            Path(storage_path).unlink(missing_ok=True)
        except OSError as exc:
            raise StorageError(f"Could not delete file from storage: {exc}") from exc


def get_storage_backend():
    if settings.STORAGE_BACKEND != "local":
        raise StorageError(
            f"STORAGE_BACKEND='{settings.STORAGE_BACKEND}' is configured but not implemented. "
            f"Only 'local' is currently supported."
        )
    return LocalStorageBackend()
