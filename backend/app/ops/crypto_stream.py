"""Chunked authenticated encryption for backup bundles (AES-256-GCM, STREAM construction).

File layout::

    MAGIC (8) | VERSION (1) | KEY_ID (8) | NONCE_PREFIX (7) | chunk*
    chunk = LENGTH (4, big-endian, ciphertext incl. tag) | CIPHERTEXT

Each chunk's nonce is ``prefix(7) | counter(4) | last(1)`` and the header is bound as associated
data, so reordering, truncation, appending or swapping the header fails authentication. The
key id (first 8 bytes of SHA-256 of the key) only tells the operator which key is needed; it
reveals nothing useful about the key.
"""

from __future__ import annotations

import base64
import hashlib
import os
import struct
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

MAGIC = b"ULTRONBK"
VERSION = 1
CHUNK = 4 * 1024 * 1024
HEADER_LEN = len(MAGIC) + 1 + 8 + 7


class BackupCryptoError(Exception):
    """The bundle is damaged, truncated, or the key is wrong."""


def new_key() -> str:
    return base64.urlsafe_b64encode(os.urandom(32)).decode()


def parse_key(value: str) -> bytes:
    try:
        key = base64.urlsafe_b64decode(value.strip().encode())
    except (ValueError, TypeError):
        raise BackupCryptoError("ULTRON_BACKUP_KEY is not valid base64") from None
    if len(key) != 32:
        raise BackupCryptoError("ULTRON_BACKUP_KEY must decode to 32 bytes")
    return key


def key_id(key: bytes) -> bytes:
    return hashlib.sha256(key).digest()[:8]


def _nonce(prefix: bytes, counter: int, last: bool) -> bytes:
    return prefix + struct.pack(">I", counter) + (b"\x01" if last else b"\x00")


def encrypt_file(src: Path, dst: Path, key: bytes) -> None:
    aead = AESGCM(key)
    prefix = os.urandom(7)
    header = MAGIC + bytes([VERSION]) + key_id(key) + prefix
    size = src.stat().st_size
    with open(src, "rb") as fin, open(dst, "wb") as fout:
        fout.write(header)
        counter, done = 0, 0
        while True:
            block = fin.read(CHUNK)
            done += len(block)
            last = done >= size
            ct = aead.encrypt(_nonce(prefix, counter, last), block, header)
            fout.write(struct.pack(">I", len(ct)) + ct)
            counter += 1
            if last:
                break
        fout.flush()
        os.fsync(fout.fileno())


def read_key_id(src: Path) -> bytes:
    with open(src, "rb") as fin:
        header = fin.read(HEADER_LEN)
    if len(header) != HEADER_LEN or not header.startswith(MAGIC):
        raise BackupCryptoError("not an ULTRON backup bundle")
    return header[len(MAGIC) + 1 : len(MAGIC) + 9]


def _open_chunk(
    aead: AESGCM, prefix: bytes, counter: int, ct: bytes, header: bytes
) -> tuple[bytes, bool]:
    for last in (False, True):
        try:
            return aead.decrypt(_nonce(prefix, counter, last), ct, header), last
        except InvalidTag:
            continue
    raise BackupCryptoError("bundle is damaged or the key is wrong")


def decrypt_file(src: Path, dst: Path, key: bytes) -> None:
    aead = AESGCM(key)
    with open(src, "rb") as fin, open(dst, "wb") as fout:
        header = fin.read(HEADER_LEN)
        if len(header) != HEADER_LEN or not header.startswith(MAGIC):
            raise BackupCryptoError("not an ULTRON backup bundle")
        if header[len(MAGIC)] != VERSION:
            raise BackupCryptoError("unsupported bundle version")
        if header[len(MAGIC) + 1 : len(MAGIC) + 9] != key_id(key):
            raise BackupCryptoError("this bundle was encrypted with a different key")
        prefix = header[-7:]
        counter = 0
        while True:
            raw_len = fin.read(4)
            if len(raw_len) != 4:
                raise BackupCryptoError("bundle is truncated")
            (n,) = struct.unpack(">I", raw_len)
            if n > CHUNK + 16:
                raise BackupCryptoError("bundle is damaged")
            ct = fin.read(n)
            if len(ct) != n:
                raise BackupCryptoError("bundle is truncated")
            # Try as a middle chunk first, then as the final chunk.
            plain, last = _open_chunk(aead, prefix, counter, ct, header)
            fout.write(plain)
            if last:
                if fin.read(1):
                    raise BackupCryptoError("unexpected data after the final chunk")
                break
            counter += 1
        fout.flush()
