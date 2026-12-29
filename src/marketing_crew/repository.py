"""Phase 7: Workspace-isolated persistence repository (zero external DB dependencies).

Provides the abstract ``WorkspaceRepository`` interface (designed for a future
PostgreSQL/SQLAlchemy implementation) and ``LocalJsonRepository`` using atomic
temp-file writes and strict workspace/record identifier validation.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
import threading
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

from .schemas import utc_now_iso

_ID_PATTERN = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")
ALLOWED_COLLECTIONS = frozenset({"projects", "research", "strategies", "campaigns", "evaluations", "runs", "analytics"})


class RepositoryError(ValueError):
    """Base repository validation/integrity error."""


class RecordNotFoundError(RepositoryError):
    """Raised when a requested record does not exist in the workspace."""


class RecordConflictError(RepositoryError):
    """Raised when attempting to overwrite an existing record without allow_overwrite."""


class CorruptedRecordError(RepositoryError):
    """Raised when stored JSON cannot be parsed safely."""


def validate_identifier(value: str, *, label: str = "identifier") -> str:
    """Validate workspace or record IDs against ``^[a-zA-Z0-9_-]{1,64}$``."""
    raw = str(value or "").strip()
    if not _ID_PATTERN.match(raw):
        raise RepositoryError(f"Invalid {label}: '{raw}'. Expected 1-64 characters matching [a-zA-Z0-9_-].")
    return raw


class WorkspaceRepository(ABC):
    """Abstract workspace-scoped persistence interface (PostgreSQL-ready)."""

    @abstractmethod
    def create(self, workspace_id: str, collection: str, record_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        """Persist a new record; raise RecordConflictError if ID already exists."""

    @abstractmethod
    def upsert(self, workspace_id: str, collection: str, record_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        """Create or atomically replace a record in the given workspace."""

    @abstractmethod
    def get(self, workspace_id: str, collection: str, record_id: str) -> dict[str, Any]:
        """Fetch a record by ID; raise RecordNotFoundError if missing."""

    @abstractmethod
    def list_records(self, workspace_id: str, collection: str) -> list[dict[str, Any]]:
        """List all valid records in a workspace collection."""


class LocalJsonRepository(WorkspaceRepository):
    """Atomic filesystem JSON repository isolated by validated workspace directory."""

    def __init__(self, root_dir: str | Path) -> None:
        self.root_dir = Path(root_dir).resolve()
        self.root_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()

    def _workspace_dir(self, workspace_id: str) -> Path:
        ws = validate_identifier(workspace_id, label="workspace_id")
        target = (self.root_dir / "workspaces" / ws).resolve()
        if self.root_dir not in target.parents:
            raise RepositoryError(f"Workspace path escapes root directory: '{workspace_id}'")
        return target

    def _collection_dir(self, workspace_id: str, collection: str) -> Path:
        if collection not in ALLOWED_COLLECTIONS:
            raise RepositoryError(f"Unsupported collection: '{collection}'")
        col_dir = (self._workspace_dir(workspace_id) / collection).resolve()
        if self.root_dir not in col_dir.parents:
            raise RepositoryError(f"Collection path escapes root directory: '{collection}'")
        return col_dir

    def _record_path(self, workspace_id: str, collection: str, record_id: str) -> Path:
        rid = validate_identifier(record_id, label="record_id")
        col_dir = self._collection_dir(workspace_id, collection)
        col_dir.mkdir(parents=True, exist_ok=True)
        target = (col_dir / f"{rid}.json").resolve()
        if os.path.normcase(str(col_dir)) != os.path.normcase(str(target.parent)):
            raise RepositoryError(f"Record path escapes collection directory: '{record_id}'")
        return target

    def _atomic_write_json(self, path: Path, data: dict[str, Any]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        serialized = json.dumps(data, indent=2, default=str)
        fd, tmp_name = tempfile.mkstemp(prefix=".tmp_", suffix=".json", dir=str(path.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as tmp_file:
                tmp_file.write(serialized)
                tmp_file.flush()
                os.fsync(tmp_file.fileno())
            os.replace(tmp_name, path)
        except Exception:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
            raise

    def create(self, workspace_id: str, collection: str, record_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            path = self._record_path(workspace_id, collection, record_id)
            if path.exists():
                raise RecordConflictError(f"Record '{record_id}' already exists in '{workspace_id}/{collection}'.")
            now = utc_now_iso()
            stored = {
                "id": record_id,
                "workspace_id": workspace_id,
                "collection": collection,
                "created_at": now,
                "updated_at": now,
                "data": payload,
            }
            self._atomic_write_json(path, stored)
            return stored

    def upsert(self, workspace_id: str, collection: str, record_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            path = self._record_path(workspace_id, collection, record_id)
            now = utc_now_iso()
            created_at = now
            if path.exists():
                try:
                    existing = json.loads(path.read_text(encoding="utf-8"))
                    created_at = str(existing.get("created_at") or now)
                except (json.JSONDecodeError, OSError):
                    created_at = now
            stored = {
                "id": record_id,
                "workspace_id": workspace_id,
                "collection": collection,
                "created_at": created_at,
                "updated_at": now,
                "data": payload,
            }
            self._atomic_write_json(path, stored)
            return stored

    def get(self, workspace_id: str, collection: str, record_id: str) -> dict[str, Any]:
        path = self._record_path(workspace_id, collection, record_id)
        if not path.exists():
            raise RecordNotFoundError(f"Record '{record_id}' not found in '{workspace_id}/{collection}'.")
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError) as exc:
            raise CorruptedRecordError(f"Record '{record_id}' is corrupted: {exc}") from exc
        if not isinstance(loaded, dict) or "data" not in loaded:
            raise CorruptedRecordError(f"Record '{record_id}' has invalid envelope format.")
        return loaded

    def list_records(self, workspace_id: str, collection: str) -> list[dict[str, Any]]:
        col_dir = self._collection_dir(workspace_id, collection)
        if not col_dir.exists():
            return []
        results: list[dict[str, Any]] = []
        for path in sorted(col_dir.glob("*.json")):
            if path.name.startswith(".tmp_"):
                continue
            try:
                loaded = json.loads(path.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                continue
            if isinstance(loaded, dict) and "data" in loaded:
                results.append(loaded)
        return results
