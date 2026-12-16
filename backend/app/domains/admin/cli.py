"""Local admin tool. There is no web sign-up for administrators (CLAUDE.md §5, §17).

    python -m app.domains.admin.cli grant  --email you@example.com --perm all
    python -m app.domains.admin.cli grant  --email you@example.com \
        --perm users.read --perm system.read
    python -m app.domains.admin.cli revoke --email you@example.com [--perm users.restrict]
    python -m app.domains.admin.cli list
    python -m app.domains.admin.cli verify-audit
    python -m app.domains.admin.cli revoke-sessions --email someone@example.com --reason "..."
    python -m app.domains.admin.cli revoke-sessions --all-users --reason "incident 2026-12-…"
    python -m app.domains.admin.cli resolve-notices   # end every open service notice/maintenance

Run from the backend folder with the project virtualenv. The account must already exist and
have a verified email. Every change is written to the audit log with actor "cli".
"""

from __future__ import annotations

import argparse
import json
import sys

from sqlalchemy import select

from app.db.session import new_session
from app.domains.admin import service
from app.domains.admin.models import AdminGrant, Permission
from app.domains.auth.models import User
from app.domains.auth.service import find_user_by_email


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="admin")
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("grant", "revoke"):
        sp = sub.add_parser(name)
        sp.add_argument("--email", required=True)
        sp.add_argument("--perm", action="append", default=[], help="permission, or 'all'")
    sub.add_parser("list")
    sub.add_parser("verify-audit")
    rs = sub.add_parser("revoke-sessions", help="incident response: sign accounts out")
    who = rs.add_mutually_exclusive_group(required=True)
    who.add_argument("--email")
    who.add_argument("--all-users", action="store_true")
    rs.add_argument("--reason", required=True)
    sub.add_parser("resolve-notices", help="resolve all open service notices (ends maintenance)")
    args = p.parse_args(argv)

    with new_session() as db:
        if args.cmd == "list":
            rows = db.execute(
                select(User.email, AdminGrant.permission)
                .join(AdminGrant, AdminGrant.user_id == User.id)
                .order_by(User.email)
            ).all()
            for email, perm in rows:
                print(f"{email}\t{perm}")
            return 0
        if args.cmd == "revoke-sessions":
            target = None
            if args.email:
                target = find_user_by_email(db, args.email)
                if target is None:
                    print("No account with that email.", file=sys.stderr)
                    return 2
            n = service.revoke_sessions(db, target, by="cli", reason=args.reason)
            print(json.dumps({"sessions_revoked": n}))
            return 0
        if args.cmd == "resolve-notices":
            from app.domains.ops import service as ops

            done = [
                ops.update_incident(db, "cli", i.id, status_=None, message=None, resolve=True)
                for i in ops.active_incidents(db)
            ]
            print(json.dumps({"resolved": len(done)}))
            return 0
        if args.cmd == "verify-audit":
            r = service.verify_chain(db)
            print(json.dumps(r))
            return 0 if r["ok"] else 1
        user = find_user_by_email(db, args.email)
        if user is None or user.email_verified_at is None:
            print("No verified account with that email.", file=sys.stderr)
            return 2
        perms = [x.value for x in Permission] if "all" in args.perm else args.perm
        try:
            if args.cmd == "grant":
                if not perms:
                    print("Give at least one --perm.", file=sys.stderr)
                    return 2
                added = service.grant(db, user, perms, by="cli")
                print(f"Granted: {', '.join(added) or 'nothing new'}")
            else:
                service.revoke(db, user, perms or None, by="cli")
                print("Revoked.")
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 2
        db.commit()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
