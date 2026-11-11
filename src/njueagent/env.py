"""Loader for local, uncommitted environment settings."""

from __future__ import annotations

import os
from pathlib import Path


def load_local_env(path: Path) -> None:
    """Load simple `KEY=VALUE` entries without overriding process variables."""
    if not path.is_file():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip("'\""))
