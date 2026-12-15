# 0001 — Python 3.12 runtime

- **Date:** 2026-12-15
- **Status:** Accepted

## Question
CLAUDE.md §2 locks Python 3.12. The developer machine had 3.11 and 3.13 only.

## Evidence (checked 2026-12-15)
- https://www.python.org/ftp/python/ lists 3.12.10 through 3.12.16.
- Only `3.12.10/` contains `python-3.12.10-amd64.exe`. 3.12.11+ are security-only, **source-only**
  releases with no Windows installer.
- The downloaded installer's Authenticode signature was **Valid**, signed by the
  Python Software Foundation. SHA-256 `67B5635E80EA51072B87941312D00EC8927C4DB9BA18938F7AD2D27B328B95FB`.

## Decision
- Local Windows development: Python **3.12.10**, installed per-user at
  `%LOCALAPPDATA%\Programs\Python\Python312`. It is not on PATH and the launcher was untouched,
  so Python 3.13 stays the default.
- Project venv: `.venv` created from that interpreter.
- Containers (deployment, later phases): `python:3.12-slim`, pinned by digest at build time, which
  carries the newest 3.12 security patch.
- `pyproject.toml` sets `requires-python = ">=3.12,<3.13"`.

## Known limitations
3.12.10 on Windows misses later 3.12 security fixes. That is acceptable for local development
because the app is bound to loopback. Production uses the patched container image.

## Revisit
3.12 reaches end of life in October 2028. Revisit before the Phase 6 release, or if a dependency
drops 3.12.
