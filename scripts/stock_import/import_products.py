"""Step 3: import data/stock_import/products.csv into the shop database.

    python scripts/stock_import/import_products.py                 # dry run (default): nothing is saved
    python scripts/stock_import/import_products.py --limit 20      # dry run, first 20 rows
    python scripts/stock_import/import_products.py --only-sku LL-STA-0042 --only-sku "Box pens"
    python scripts/stock_import/import_products.py --commit --limit 20   # really save (pilot)

Database: STOCK_DB_URL=postgresql://... for a local copy; without it, PRODUCTION
(from AWS Secrets Manager). --commit against production asks you to type YES.

Rows used: status `existing` and `new` only (needs_review / skip are ignored).
  existing -> update ONLY stock (and price/discount if the CSV differs from the site);
              also records the Vyapar name (pos_name). Description, photos,
              flags and category are never touched.
  new      -> create the product exactly like the admin "Add Product" form does:
              category from category_slug, SKU from the same generator, no photos,
              HIDDEN (is_active = false), marked new arrival.
Re-running is safe: products are matched by id, SKU, then Vyapar name (pos_name),
so a second run updates instead of creating duplicates.

Outputs: data/stock_import/import_report.csv and images_todo.csv
"""
import argparse
import csv
import os
import sys
import traceback
from collections import Counter
from datetime import datetime

from common import BACKEND, DATA, db_url

# The backend's settings need these to import; this script uses its own engine.
for k, v in {"POSTGRES_SERVER": "x", "POSTGRES_PORT": "5432", "POSTGRES_USER": "x", "POSTGRES_PASSWORD": "x",
             "POSTGRES_DB": "x", "SECRET_KEY": "stock-import-placeholder-secret-0123456789",
             "RAZORPAY_KEY_ID": "x", "RAZORPAY_KEY_SECRET": "x", "RAZORPAY_WEBHOOK_SECRET": "x",
             "RESEND_API_KEY": "x"}.items():
    os.environ.setdefault(k, v)
sys.path.insert(0, str(BACKEND))

from sqlalchemy import create_engine, func  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

import app.orders.models  # noqa: E402,F401  (relationships)
import app.cart.models  # noqa: E402,F401
import app.favorite.models  # noqa: E402,F401
import app.rating.models  # noqa: E402,F401
from app.products.models import Category, Product  # noqa: E402
from app.products.sku import next_sku  # noqa: E402

BATCH = 50
ADMIN_URL = "https://www.littlelootgifts.com/admin"
# Main category slug -> the name the SKU generator knows (keeps the existing LL-BTL/LL-BTY series)
SKU_CATEGORY = {"bags": "Bags & Pouches", "beauty": "Beauty & Hair", "bottles": "Bottles & Lunch",
                "gifts": "Gift Sets", "keychains": "Keychains", "stationery": "Stationery",
                "toys": "Toys & Games", "phoneslings": "Phone"}


def as_int(v, field, minimum=0):
    try:
        f = float(str(v).strip())
    except ValueError:
        raise ValueError(f"{field} '{v}' is not a number")
    if f != int(f):
        raise ValueError(f"{field} {v} is not a whole number")
    if f < minimum:
        raise ValueError(f"{field} {v} is below {minimum}")
    return int(f)


def find_existing(s, row):
    if row.get("existing_product_id") and row["status"] == "existing":
        p = s.get(Product, row["existing_product_id"])
        if p:
            return p
    if row.get("sku"):
        p = s.query(Product).filter(Product.sku == row["sku"]).first()
        if p:
            return p
    if row.get("pdf_name"):
        return s.query(Product).filter(func.lower(Product.pos_name) == row["pdf_name"].strip().lower()).first()
    return None


def category_for(s, slug):
    cat = s.query(Category).filter(Category.slug == slug, Category.is_active.is_(True)).first()
    if not cat:
        raise ValueError(f"category_slug '{slug}' does not exist (or is switched off)")
    parent = s.get(Category, cat.parent_id) if cat.parent_id else cat
    return cat, parent


def update_existing(s, p, row):
    changes = {}
    stock = as_int(row["stock_count"], "stock_count")
    if p.count != stock:
        changes["stock"] = (p.count, stock)
        p.count = stock
    for field, attr in (("price", "original_price"), ("discount_amount", "amount_discount"),
                        ("discount_percent", "percentage_discount")):
        if str(row.get(field, "")).strip() == "":
            continue
        val = as_int(row[field], field, minimum=1 if field == "price" else 0)
        if int(getattr(p, attr) or 0) != val:
            changes[field] = (int(getattr(p, attr) or 0), val)
            setattr(p, attr, val)
    pos = row["pdf_name"].strip()
    if pos and p.pos_name != pos:
        clash = s.query(Product).filter(Product.pos_name == pos, Product.id != p.id).first()
        if clash:
            raise ValueError(f"Vyapar name '{pos}' is already used by {clash.sku}")
        changes["vyapar name"] = (p.pos_name, pos)
        p.pos_name = pos
    return changes


def create_new(s, row):
    name = row["name"].strip()
    if not name:
        raise ValueError("name is empty")
    if not row.get("description", "").strip():
        raise ValueError("description is empty (run write_descriptions.py)")
    price = as_int(row["price"], "price", minimum=1)
    stock = as_int(row["stock_count"], "stock_count")
    pct = as_int(row.get("discount_percent") or 0, "discount_percent")
    amt = as_int(row.get("discount_amount") or 0, "discount_amount")
    if amt > price:
        raise ValueError("discount_amount is more than the price")
    cat, parent = category_for(s, row["category_slug"].strip())
    colours = [c.strip() for c in (row.get("colors") or "").split(",") if c.strip()]
    p = Product(
        name=name,
        category=cat.name,                       # same field the admin form fills
        category_id=cat.id,
        sub_category_slug=cat.slug,              # what the form's sub-category sync sets
        sub_category_name=cat.name,
        description=row["description"].strip(),
        details=[d.strip() for d in (row.get("detail_points") or "").split("|") if d.strip()],
        original_price=price,
        percentage_discount=pct,
        amount_discount=amt,
        count=stock,
        product_image=[],                        # photos are added in admin
        color_variants=[{"name": c, "hex": "", "images": []} for c in colours],
        is_featured=row.get("featured", "false").strip().lower() == "true",
        is_new=row.get("new_arrival", "true").strip().lower() != "false",
        is_active=row.get("visible", "false").strip().lower() == "true",   # hidden until photos are in
        is_customizable=False,
        customization=None,
        recipients=[], occasions=[], pairs_with=[],
        pos_name=row["pdf_name"].strip() or None,
    )
    p.sku = next_sku(s, SKU_CATEGORY.get(parent.slug, parent.name))
    s.add(p)
    s.flush()
    return p


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--commit", action="store_true", help="really save (default is a dry run)")
    ap.add_argument("--dry-run", action="store_true", help="explicit dry run (the default)")
    ap.add_argument("--limit", type=int, help="only the first N usable rows")
    ap.add_argument("--only-sku", action="append", default=[], help="only this SKU or Vyapar name (repeatable)")
    ap.add_argument("--csv", default=str(DATA / "products.csv"))
    a = ap.parse_args()
    commit = a.commit and not a.dry_run

    with open(a.csv, encoding="utf-8-sig", newline="") as f:
        rows = [r for r in csv.DictReader(f) if r["status"] in ("existing", "new")]
    if a.only_sku:
        want = {x.strip().lower() for x in a.only_sku}
        rows = [r for r in rows if r.get("sku", "").lower() in want or r["pdf_name"].strip().lower() in want]
    if a.limit:
        rows = rows[: a.limit]

    local = bool(os.environ.get("STOCK_DB_URL"))
    target = "LOCAL database" if local else "PRODUCTION database"
    print(f"{'COMMIT' if commit else 'DRY RUN'} against the {target}: {len(rows)} rows")
    if commit and not local:
        if input('Type YES to write to PRODUCTION: ').strip() != "YES":
            print("cancelled"); return

    engine = create_engine(db_url(), pool_pre_ping=True)
    Session = sessionmaker(bind=engine, autoflush=False)
    s = Session()
    report, todo, counts = [], [], Counter()
    try:
        for start in range(0, len(rows), BATCH):
            batch = rows[start:start + BATCH]
            for row in batch:
                rec = {"pdf_serial": row["pdf_serial"], "pdf_name": row["pdf_name"], "csv_status": row["status"],
                       "action": "", "sku": row.get("sku", ""), "product_id": "", "name": row["name"], "message": ""}
                sp = s.begin_nested()           # one bad row only undoes itself
                try:
                    p = find_existing(s, row)
                    if p:
                        changes = update_existing(s, p, row)
                        rec.update(sku=p.sku or "", product_id=str(p.id), name=p.name,
                                   action="updated" if changes else "unchanged",
                                   message="; ".join(f"{k}: {a_} → {b_}" for k, (a_, b_) in changes.items()))
                        if row["status"] == "new":
                            rec["message"] = ("already created in an earlier run; " + rec["message"]).rstrip("; ")
                    elif row["status"] == "existing":
                        raise ValueError("site product not found (deleted?)")
                    else:
                        p = create_new(s, row)
                        rec.update(action="created", sku=p.sku, product_id=str(p.id),
                                   message=f"{row['category']}, ₹{p.original_price}, stock {p.count}, hidden")
                        todo.append({"sku": p.sku, "name": p.name, "category": f"{row['parent_category']} > {row['category']}",
                                     "colours": row.get("colors", ""), "stock": p.count, "price": p.original_price,
                                     "admin": f"{ADMIN_URL} → Products → search {p.sku}"})
                    sp.commit()
                except Exception as e:  # noqa: BLE001
                    sp.rollback()
                    rec.update(action="error", message=str(e).splitlines()[0][:300])
                counts[rec["action"]] += 1
                report.append(rec)
            if commit:
                s.commit()
                print(f"  saved rows {start + 1}–{start + len(batch)}")
            else:
                s.flush()
        if not commit:
            s.rollback()
    except Exception:
        s.rollback()
        traceback.print_exc()
        print("STOPPED — the current batch was rolled back; earlier batches stay saved" if commit else "STOPPED")
    finally:
        s.close()

    DATA.mkdir(parents=True, exist_ok=True)
    stamp = f"_{datetime.now():%Y%m%d-%H%M%S}" if commit else "_dryrun"   # each real run keeps its own files
    with open(DATA / f"import_report{stamp}.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(report[0].keys()) if report else ["action"])
        w.writeheader(); w.writerows(report)
    if todo:
        with open(DATA / f"images_todo{stamp}.csv", "w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=list(todo[0].keys()))
            w.writeheader(); w.writerows(sorted(todo, key=lambda t: (t["category"], t["name"])))
    print("result:", dict(counts), "(nothing saved — dry run)" if not commit else "(saved)")
    for r in [r for r in report if r["action"] == "error"][:15]:
        print(f"  error  #{r['pdf_serial']} {r['pdf_name']}: {r['message']}")
    print(f"report: {DATA / f'import_report{stamp}.csv'}" + (f"\nimages to-do for this run: {DATA / f'images_todo{stamp}.csv'}" if todo else ""))


if __name__ == "__main__":
    main()
