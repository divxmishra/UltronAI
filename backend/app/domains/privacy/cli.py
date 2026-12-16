"""Operator commands (run from ./backend):

    python -m app.domains.privacy.cli maintenance          # retention + housekeeping, now
    python -m app.domains.privacy.cli apply-ledger [FILE…]  # after a restore: re-apply deletions
    python -m app.domains.privacy.cli ledger-status         # counts only, no personal data

``apply-ledger`` always reads ``ULTRON_LEDGER_PATH`` and, in addition, any ledger files given
(for example the copy saved with the newest backup). See docs/BACKUP_RESTORE.md.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from sqlalchemy import func, select

from app.core.config import get_settings
from app.db import models as _models  # noqa: F401 — register every table
from app.db.session import new_session
from app.domains.privacy import ledger, service
from app.domains.privacy.models import DeletionLedger


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="app.domains.privacy.cli")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("maintenance")
    a = sub.add_parser("apply-ledger")
    a.add_argument("files", nargs="*", type=Path)
    sub.add_parser("ledger-status")
    args = p.parse_args(argv)
    settings = get_settings()
    with new_session() as db:
        if args.cmd == "maintenance":
            out = service.run_maintenance(db, settings)
        elif args.cmd == "apply-ledger":
            missing = [str(f) for f in args.files if not f.exists()]
            if missing:
                print(f"ledger file not found: {', '.join(missing)}", file=sys.stderr)
                return 2
            out = ledger.apply(db, settings, list(args.files))
        else:
            by_kind = dict(
                db.execute(
                    select(DeletionLedger.kind, func.count()).group_by(DeletionLedger.kind)
                ).all()
            )
            out = {
                "entries_by_kind": by_kind,
                "file": str(settings.ledger_path),
                "file_entries": len(ledger.read_file(settings.ledger_path)),
                "unfiled": db.scalar(
                    select(func.count())
                    .select_from(DeletionLedger)
                    .where(DeletionLedger.filed_at.is_(None))
                ),
            }
    print(json.dumps(out, indent=2, default=str))
    return 1 if isinstance(out, dict) and out.get("failed") else 0


if __name__ == "__main__":
    raise SystemExit(main())
