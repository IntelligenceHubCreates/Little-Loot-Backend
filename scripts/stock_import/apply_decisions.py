"""Apply review decisions to data/stock_import/products.csv IN PLACE (keeps your manual edits).

    python scripts/stock_import/apply_decisions.py

Decisions (2026-12-13):
  * rows flagged "looks like packing/tax/service" -> status skip
  * "close" name matches -> same product as the site one (stock update only),
    UNLESS that site product already gets stock from another PDF row (then it is
    almost certainly a different product: left needs_review with a suggestion)
Re-running is safe: rows already decided are left alone.
"""
import csv
from collections import Counter

from common import DATA, connect

PATH = DATA / "products.csv"


def main():
    with open(PATH, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        cols, rows = reader.fieldnames, list(reader)

    owners = Counter(r["existing_product_id"] for r in rows
                     if r["match"] == "exact name" and r["existing_product_id"])
    close = [r for r in rows if r["match"].startswith("close:") and r["status"] == "needs_review"]
    close_targets = Counter(r["existing_product_id"] for r in close)

    conn = connect(readonly=True)
    cur = conn.cursor()
    done = Counter()
    for r in rows:
        if r["status"] == "needs_review" and "looks like packing/tax/service" in r["review_note"]:
            r["status"] = "skip"
            r["review_note"] = "skipped: not a product (decision 2026-12-13)"
            done["skipped (not a product)"] += 1
    for r in close:
        pid = r["existing_product_id"]
        other_reasons = [n for n in r["review_note"].split("; ") if n and not n.startswith("maybe the same")]
        if owners[pid] or close_targets[pid] > 1 or other_reasons:
            why = ("the site product already gets stock from its own PDF row" if owners[pid]
                   else "several PDF rows point at the same site product" if close_targets[pid] > 1
                   else "; ".join(other_reasons))
            r["review_note"] = (f"NOT merged with '{r['match'][7:]}': {why} — probably a different product; "
                                f"suggest status new (or tell me which row is right)")
            done["close match kept for review"] += 1
            continue
        cur.execute("""SELECT name, sku, original_price, amount_discount, percentage_discount, count,
                              category, sub_category_slug, sub_category_name FROM products WHERE id = %s""", (pid,))
        name, sku, op, ad, pd, cnt, cat, sub, subname = cur.fetchone()
        sell = op - ad if ad else (round(op - op * pd / 100) if pd else op)
        r.update(status="existing", name=name, sku=sku or "", category=subname or cat or "", category_slug=sub or "",
                 price=int(op), discount_amount=ad or 0, discount_percent=pd or 0, site_selling_price=int(sell),
                 existing_stock=cnt, new_arrival="unchanged", visible="unchanged", featured="unchanged",
                 personalisation="unchanged", match=f"confirmed same as '{name}' (decision 2026-12-13)",
                 description="", detail_points="", review_note="")
        done["close match merged (stock update)"] += 1
    conn.close()

    with open(PATH, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader(); w.writerows(rows)
    print(dict(done))
    print("status now:", dict(Counter(r["status"] for r in rows)))


if __name__ == "__main__":
    main()
