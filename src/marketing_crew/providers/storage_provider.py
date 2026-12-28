"""Local filesystem implementation of StorageProvider."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .base import StorageProvider


class LocalFilesystemStorageProvider(StorageProvider):
    """Stores text and JSON artifacts safely under a root directory."""

    def __init__(self, root_dir: str | Path) -> None:
        self.root_dir = Path(root_dir).resolve()
        self.root_dir.mkdir(parents=True, exist_ok=True)

    def _safe_path(self, key: str) -> Path:
        target = (self.root_dir / key).resolve()
        if self.root_dir not in target.parents and target != self.root_dir:
            raise ValueError(f"Invalid storage key escapes root directory: '{key}'")
        target.parent.mkdir(parents=True, exist_ok=True)
        return target

    def save_text(self, key: str, content: str) -> str:
        path = self._safe_path(key)
        path.write_text(content, encoding="utf-8")
        return str(path)

    def save_json(self, key: str, payload: dict[str, Any]) -> str:
        path = self._safe_path(key)
        path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        return str(path)

    def load_text(self, key: str) -> str:
        return self._safe_path(key).read_text(encoding="utf-8")
