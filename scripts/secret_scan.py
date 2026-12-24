"""Fail if a tracked file looks like it contains a secret (CLAUDE.md §16 "secret scanning").

    python scripts/secret_scan.py

Scans every file tracked by git (so `.env` and other ignored files are never read). Prints the
file, line number and rule only, never the matched value. A line marked `secret-scan: allow`
is skipped. Placeholders such as `change-me`, empty values and CI-only test values are allowed.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

RULES: list[tuple[str, re.Pattern[str]]] = [
    ("private key block", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA |PGP )?PRIVATE KEY")),
    ("AWS access key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("Groq API key", re.compile(r"\bgsk_[A-Za-z0-9]{20,}")),
    ("OpenAI-style key", re.compile(r"\bsk-[A-Za-z0-9_-]{32,}")),
    ("Google API key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("GitHub token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{36,}\b")),
    ("Slack token", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}")),
    (
        "ULTRON secret assigned",
        re.compile(
            # [ \t]* (not \s*): an empty value must not run on into the next line.
            r"^[ \t]*ULTRON_(?:SECRET_KEY|SECRETS_KEY|BACKUP_KEY|SMTP_PASSWORD|[A-Z]+_API_KEY)"
            r"[ \t]*[=:][ \t]*['\"]?(?!change-me|ci-only|$|\$\{|__[A-Z_]+__)[^\s'\"#]{8,}",
            re.M,
        ),
    ),
    (
        "password in a URL",
        re.compile(r"://[^/\s:@]+:(?!change-me@|ci-only-password@|\$\{\w+\}@)[^@\s/]{6,}@"),
    ),
]
ALLOW = "secret-scan: allow"
SKIP_SUFFIXES = {".png", ".jpg", ".ico", ".woff2", ".pdf", ".docx", ".pptx", ".ubk"}
SKIP_FILES = {"scripts/secret_scan.py"}  # contains the patterns themselves


def tracked() -> list[str]:
    git = shutil.which("git") or "git"
    out = subprocess.run(  # noqa: S603 — fixed argv
        [git, "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True
    )
    return [p for p in out.stdout.decode().split("\0") if p]


def main() -> int:
    findings = []
    for rel in tracked():
        if rel in SKIP_FILES or Path(rel).suffix.lower() in SKIP_SUFFIXES:
            continue
        path = ROOT / rel
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, FileNotFoundError):
            continue
        for name, rule in RULES:
            for m in rule.finditer(text):
                line = text.count("\n", 0, m.start()) + 1
                if ALLOW in text.splitlines()[line - 1]:
                    continue  # deliberate fake value, marked on the same line
                findings.append(f"{rel}:{line}: {name}")
    for f in findings:
        print(f)
    print(f"secret scan: {len(findings)} finding(s)", file=sys.stderr)
    return 1 if findings else 0


if __name__ == "__main__":
    raise SystemExit(main())
