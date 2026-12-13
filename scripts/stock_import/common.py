"""Shared helpers for the stock import scripts.

Database: set STOCK_DB_URL (e.g. postgresql://user:pass@localhost:5432/littleloot)
to use a local database. Without it the scripts read the production connection
details from AWS Secrets Manager (profile `littleloot`). Secrets are never printed.
"""
import json
import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]            # littleloot-production/
DATA = ROOT / "data" / "stock_import"
BACKEND = ROOT / "Backend" / "Silvee-Backend"
DEFAULT_PDF = ROOT / "docs" / "redesign" / "handoff" / "assets" / "data" / "stock_import" / "stock-report.pdf"

ROW_RE = re.compile(r"^(\d+)\s+(.+?)\s+₹\s*([\d,]+\.\d+)\s+(-?[\d.]+)$")
NUMBERED_RE = re.compile(r"^\d+\s")


def norm(s: str) -> str:
    """Matching key: lower-case letters/digits only."""
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


def db_url() -> str:
    url = os.environ.get("STOCK_DB_URL")
    if url:
        return url
    import boto3
    sm = boto3.Session(profile_name="littleloot", region_name="ap-south-1").client("secretsmanager")
    s = json.loads(sm.get_secret_value(SecretId="littleloot/production")["SecretString"])
    from urllib.parse import quote
    return (f"postgresql://{quote(s['POSTGRES_USER'])}:{quote(s['POSTGRES_PASSWORD'], safe='')}"
            f"@{s['POSTGRES_SERVER']}:{s.get('POSTGRES_PORT') or 5432}/{s['POSTGRES_DB']}?sslmode=require")


def connect(readonly: bool = True):
    import psycopg2
    conn = psycopg2.connect(db_url(), connect_timeout=20)
    if readonly:
        conn.set_session(readonly=True)
    return conn


def read_pdf(path):
    """-> (rows, per_page, problems). rows: dicts with serial, page, name, price, stock."""
    import pdfplumber
    rows, per_page, problems = [], [], []
    with pdfplumber.open(str(path)) as pdf:
        for pno, page in enumerate(pdf.pages, 1):
            parsed = numbered = 0
            for line in (page.extract_text() or "").splitlines():
                line = line.strip()
                m = ROW_RE.match(line)
                if m:
                    parsed += 1; numbered += 1
                    rows.append({"serial": int(m[1]), "page": pno, "name": m[2].strip(),
                                 "price": float(m[3].replace(",", "")), "stock": float(m[4])})
                elif NUMBERED_RE.match(line) and "₹" in line:
                    numbered += 1
                    problems.append({"page": pno, "line": line})
                elif line.lower().startswith("total"):
                    try:
                        rows.append({"total": float(line.split()[-1])})
                    except ValueError:
                        pass
            per_page.append({"page": pno, "numbered_lines": numbered, "parsed": parsed})
    return rows, per_page, problems
