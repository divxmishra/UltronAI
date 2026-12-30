"""Private file storage behind a small adapter (CLAUDE.md §16, §18).

Files are stored under server-generated keys; user-supplied names never touch the
filesystem. Two backends:

* ``local`` (default): files on disk outside the web root (enforced by Settings).
* ``database``: files in the ``stored_files`` table, for hosts whose disk is wiped on every
  restart (Render free web services, decision 0020). A total-size cap protects a small free
  database from filling up.
"""

from __future__ import annotations

import os
import re
import secrets
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Protocol, cast

from sqlalchemy import (
    DateTime,
    Engine,
    Integer,
    LargeBinary,
    String,
    Table,
    delete,
    func,
    select,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.errors import AppError
from app.db.base import Base

if TYPE_CHECKING:
    from app.core.config import Settings

_KEY = re.compile(r"^[a-z]{2,16}/[0-9a-f]{2}/[0-9a-f]{32}$")
_NAMESPACE = re.compile(r"[a-z]{2,16}")


class StorageFullError(AppError):
    def __init__(self) -> None:
        super().__init__(
            507,
            "storage_full",
            "File storage is full right now. Delete files you no longer need, or try again later.",
        )


class Storage(Protocol):
    def put(self, namespace: str, data: bytes) -> str: ...
    def get(self, key: str) -> bytes: ...
    def delete(self, key: str) -> None: ...
    def exists(self, key: str) -> bool: ...
    def iter_keys(self, namespace: str) -> Iterator[tuple[str, datetime]]: ...
    def total_bytes(self) -> int: ...


def _new_key(namespace: str) -> str:
    if not _NAMESPACE.fullmatch(namespace):
        raise ValueError("invalid namespace")
    name = secrets.token_hex(16)
    return f"{namespace}/{name[:2]}/{name}"


def _check_key(key: str) -> None:
    if not _KEY.match(key):
        raise ValueError("invalid storage key")


class LocalStorage:
    def __init__(self, root: Path) -> None:
        self.root = root.resolve()

    def _path(self, key: str) -> Path:
        _check_key(key)
        path = (self.root / key).resolve()
        if not path.is_relative_to(self.root):  # defence in depth; the regex already forbids it
            raise ValueError("invalid storage key")
        return path

    def put(self, namespace: str, data: bytes) -> str:
        key = _new_key(namespace)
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

    def iter_keys(self, namespace: str) -> Iterator[tuple[str, datetime]]:
        base = self.root / namespace
        if not base.is_dir():
            return
        for path in sorted(base.glob("*/*")):
            if path.is_file() and not path.suffix:
                key = f"{namespace}/{path.parent.name}/{path.name}"
                yield key, datetime.fromtimestamp(path.stat().st_mtime, UTC)

    def total_bytes(self) -> int:
        if not self.root.exists():
            return 0
        return sum(p.stat().st_size for p in self.root.rglob("*") if p.is_file())


class StoredFile(Base):
    """File bytes for the ``database`` backend. Holds no names or metadata about the user."""

    __tablename__ = "stored_files"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    namespace: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    data: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


_FILES = cast(Table, StoredFile.__table__)


class DatabaseStorage:
    """Each call uses its own short transaction, like a file write: the caller's session is
    never touched, so the existing commit/cleanup order stays the same as with files."""

    def __init__(self, max_total_bytes: int) -> None:
        self.max_total_bytes = max_total_bytes

    @staticmethod
    def _engine() -> Engine:
        from app.db.session import get_engine

        return get_engine()

    def put(self, namespace: str, data: bytes) -> str:
        key = _new_key(namespace)
        table = _FILES
        with self._engine().begin() as conn:
            # Serialise writers so two uploads cannot both pass the size check.
            conn.execute(text("SELECT pg_advisory_xact_lock(726017)"))
            used = conn.execute(select(func.coalesce(func.sum(table.c.size_bytes), 0))).scalar()
            if int(used or 0) + len(data) > self.max_total_bytes:
                raise StorageFullError()
            conn.execute(
                table.insert().values(key=key, namespace=namespace, size_bytes=len(data), data=data)
            )
        return key

    def get(self, key: str) -> bytes:
        _check_key(key)
        table = _FILES
        with self._engine().connect() as conn:
            data = conn.execute(select(table.c.data).where(table.c.key == key)).scalar()
        if data is None:
            raise FileNotFoundError(key)
        return bytes(data)

    def delete(self, key: str) -> None:
        _check_key(key)
        table = _FILES
        with self._engine().begin() as conn:
            conn.execute(delete(table).where(table.c.key == key))

    def exists(self, key: str) -> bool:
        _check_key(key)
        table = _FILES
        with self._engine().connect() as conn:
            return conn.execute(select(table.c.key).where(table.c.key == key)).first() is not None

    def iter_keys(self, namespace: str) -> Iterator[tuple[str, datetime]]:
        table = _FILES
        with self._engine().connect() as conn:
            rows = conn.execute(
                select(table.c.key, table.c.created_at)
                .where(table.c.namespace == namespace)
                .order_by(table.c.key)
            ).all()
        yield from ((key, created) for key, created in rows)

    def total_bytes(self) -> int:
        table = _FILES
        with self._engine().connect() as conn:
            used = conn.execute(select(func.coalesce(func.sum(table.c.size_bytes), 0))).scalar()
        return int(used or 0)


def get_storage(root: Path, settings: Settings | None = None) -> Storage:
    from app.core.config import get_settings

    settings = settings or get_settings()
    if settings.storage_backend == "database":
        return DatabaseStorage(settings.storage_db_max_bytes)
    return LocalStorage(root)
