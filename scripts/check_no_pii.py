#!/usr/bin/env python3
"""Block personal data and secrets from being committed.

This repository previously shipped the clinic's real customer list (dentist
names and mobile numbers) as seed data, which is personal data under KVKK.
This guard exists so that cannot happen silently again.

It runs as a pre-commit hook over the staged files and fails when it finds:

* a Turkish mobile number outside the reserved ``+90 555`` fictional range
* a bcrypt password hash (a real credential)
* a SQLite database file

``555`` is the internationally recognised fictional number range, so every
phone number used in tests or seed data must live there. Add fictional data;
never real customer data.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

_SEP = r"[\s.()\-]*"
# Accepts 5XXXXXXXXX, 05XXXXXXXXX, 905XXXXXXXXX and +90 5XX XXX XX XX.
PHONE_RE = re.compile(rf"(?<!\d)(?:\+?90|0)?{_SEP}(5\d{{2}}){_SEP}(\d{{3}}){_SEP}(\d{{2}}){_SEP}(\d{{2}})(?!\d)")

BCRYPT_RE = re.compile(r"\$2[aby]\$\d\d\$[./A-Za-z0-9]{53}")
SQLITE_MAGIC = b"SQLite format 3\x00"

# Fictional national prefixes. Anything else is treated as a real number.
ALLOWED_NATIONAL_PREFIXES = ("555",)

# Vendored third-party bundles and binary assets are not authored by us and
# contain arbitrary digit sequences.
SKIP_SUFFIXES = {
    ".pyc",
    ".ttf",
    ".woff",
    ".woff2",
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".ico",
    ".pdf",
    ".map",
    ".min.js",
}
SKIP_PATH_PARTS = ("/static/vendor/", "/node_modules/", "/.venv/")


def _national_form(groups: tuple[str, ...]) -> str:
    """Return the 10-digit national form (5XXXXXXXXX) for a matched number."""
    return "".join(groups)


def check(path: Path) -> list[str]:
    problems: list[str] = []

    posix = path.as_posix()
    if any(part in f"/{posix}" for part in SKIP_PATH_PARTS):
        return problems
    if path.suffix.lower() in SKIP_SUFFIXES or path.name.endswith(".min.js"):
        return problems

    raw = path.read_bytes()

    if raw[:16] == SQLITE_MAGIC:
        return [f"{path}: SQLite veritabanı dosyası commit edilemez"]

    text = raw.decode("utf-8", errors="ignore")

    seen: set[str] = set()
    for match in PHONE_RE.finditer(text):
        national = _national_form(match.groups())
        if national in seen:
            continue
        seen.add(national)
        if not national.startswith(ALLOWED_NATIONAL_PREFIXES):
            problems.append(
                f"{path}: gerçek olabilecek telefon numarası '{match.group(0).strip()}' "
                f"(yalnızca +90 555 sentetik aralığına izin verilir)"
            )

    if BCRYPT_RE.search(text):
        problems.append(f"{path}: bcrypt parola hash'i commit edilemez")

    return problems


def main(argv: list[str]) -> int:
    problems: list[str] = []
    for name in argv:
        path = Path(name)
        if path.is_file():
            problems.extend(check(path))

    if problems:
        print("PII/secret koruması commit'i engelledi:\n", file=sys.stderr)
        for problem in problems:
            print(f"  - {problem}", file=sys.stderr)
        print(
            "\nGerçek müşteri verisi KVKK kapsamındadır ve bu depoda tutulamaz.\n"
            "Sentetik veri kullanın (telefonlar +90 555 aralığında).",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
