"""Private, rotating JSONL diagnostics for model requests."""

from __future__ import annotations

import json
import os
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Mapping


class ModelDebugLog:
    """Append request metadata to a bounded JSONL log file."""

    def __init__(self, path: str, max_bytes: int, backup_count: int) -> None:
        self.path = Path(path).expanduser()
        self.max_bytes = max_bytes
        self.backup_count = backup_count
        self._lock = threading.Lock()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        descriptor = os.open(
            self.path,
            os.O_APPEND | os.O_CREAT | os.O_WRONLY,
            0o600,
        )
        os.fchmod(descriptor, 0o600)
        os.close(descriptor)

    def write(self, event: Mapping[str, object]) -> None:
        record = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            **event,
        }
        line = (json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n").encode(
            "utf-8"
        )
        if len(line) > self.max_bytes:
            raise OSError(
                "Debug log entry exceeds the configured maximum file size."
            )
        with self._lock:
            if (
                self.path.exists()
                and self.path.stat().st_size + len(line) > self.max_bytes
            ):
                self._rotate()
            descriptor = os.open(
                self.path,
                os.O_APPEND | os.O_CREAT | os.O_WRONLY,
                0o600,
            )
            os.fchmod(descriptor, 0o600)
            with os.fdopen(descriptor, "ab") as log_file:
                log_file.write(line)
                log_file.flush()

    def _rotate(self) -> None:
        for index in range(self.backup_count, 0, -1):
            source = self.path if index == 1 else Path(f"{self.path}.{index - 1}")
            destination = Path(f"{self.path}.{index}")
            if source.exists():
                os.replace(source, destination)