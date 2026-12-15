"""Private file storage behind a small adapter (CLAUDE.md §16, §18).

Files are stored under server-generated keys; user-supplied names never touch the
filesystem. The local adapter writes outside the web root (enforced by Settings).
"""

from __future__ import annotations

import os
import re
import secrets
from pathlib import Path
from typing import Protocol

_KEY = re.compile(r"^[a-z]{2,16}/[0-9a-f]{2}/[0-9a-f]{32}$")


class Storage(Protocol):
    def put(self, namespace: str, data: bytes) -> str: ...
    def get(self, key: str) -> bytes: ...
    def delete(self, key: str) -> None: ...
    def exists(self, key: str) -> bool: ...


class LocalStorage:
    def __init__(self, root: Path) -> None:
        self.root = root.resolve()

    def _path(self, key: str) -> Path:
        if not _KEY.match(key):
            raise ValueError("invalid storage key")
        path = (self.root / key).resolve()
        if not path.is_relative_to(self.root):  # defence in depth; the regex already forbids it
            raise ValueError("invalid storage key")
        return path

    def put(self, namespace: str, data: bytes) -> str:
        if not re.fullmatch(r"[a-z]{2,16}", namespace):
            raise ValueError("invalid namespace")
        name = secrets.token_hex(16)
        key = f"{namespace}/{name[:2]}/{name}"
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        with open(tmp, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
        return key

    def get(self, key: str) -> bytes:
        return self._path(key).read_bytes()

    def delete(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)

    def exists(self, key: str) -> bool:
        return self._path(key).exists()


def get_storage(root: Path) -> Storage:
    return LocalStorage(root)
