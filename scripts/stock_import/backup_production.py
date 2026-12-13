"""Back up the PRODUCTION database before an import (read-only; the password is never shown).

    python scripts/stock_import/backup_production.py

Writes data/stock_import/backups/littleloot-<timestamp>.dump (pg_dump custom format,
git-ignored) and checks it can be read back. Needs PostgreSQL client tools
(pg_dump / pg_restore) and the `littleloot` AWS profile.

Restore (only if something went wrong, after talking it through):
    pg_restore --clean --if-exists --no-owner -d <db> <file>.dump
"""
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime

import boto3

from common import DATA

PG_BIN = r"C:\Program Files\PostgreSQL\18\bin"


def tool(name):
    found = shutil.which(name) or shutil.which(os.path.join(PG_BIN, name))
    if not found:
        sys.exit(f"{name} not found: install the PostgreSQL client tools")
    return found


def main():
    s = json.loads(boto3.Session(profile_name="littleloot", region_name="ap-south-1")
                   .client("secretsmanager").get_secret_value(SecretId="littleloot/production")["SecretString"])
    out_dir = DATA / "backups"
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"littleloot-{datetime.now():%Y%m%d-%H%M%S}.dump"
    env = dict(os.environ, PGPASSWORD=s["POSTGRES_PASSWORD"], PGSSLMODE="require")
    r = subprocess.run([tool("pg_dump"), "-h", s["POSTGRES_SERVER"], "-p", str(s.get("POSTGRES_PORT") or 5432),
                        "-U", s["POSTGRES_USER"], "-d", s["POSTGRES_DB"], "-Fc", "--no-owner", "--no-privileges",
                        "-f", str(out)], env=env, capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit("pg_dump failed: " + (r.stderr or "")[-500:].replace(s["POSTGRES_PASSWORD"], "***"))
    listing = subprocess.run([tool("pg_restore"), "--list", str(out)], capture_output=True, text=True)
    tables = sum(1 for line in listing.stdout.splitlines() if " TABLE DATA " in line)
    if listing.returncode != 0 or tables == 0:
        sys.exit("backup file could not be read back — do NOT import")
    print(f"backup OK: {out}  ({out.stat().st_size / 1e6:.1f} MB, {tables} tables)")


if __name__ == "__main__":
    main()
