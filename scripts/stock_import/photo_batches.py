"""Split the products that still need photos into daily WhatsApp batches for the shop owner.

    python scripts/stock_import/photo_batches.py [--per-day 25]

Reads data/stock_import/images_todo.csv (+ import reports for the Vyapar names) and writes
data/stock_import/photo_batches/:
  whatsapp_messages.txt   one ready-to-paste message per day (+ a "when restocked" list)
  photo_tracker.csv       day, item no., code, names, stock; columns to tick off as you go
In-stock items first, grouped by shop area so each day is one or two shelves.
"""
import argparse
import csv
from collections import OrderedDict

from common import DATA

AREA_ORDER = ["Bottles & Boxes", "Bags & Pouches", "Toys & Games", "Stationery", "Beauty",
              "Keychains", "Gift Sets", "Phone"]

TIPS = """How to take the photos (phone camera is fine):
- Plain light background: a white sheet, chart paper or a clean table
- Daylight near a window, no flash, no shadows on the product
- 3 to 4 photos per item: front, back or side, and inside/open if it opens
- If an item comes in different colours, one photo of each colour
- Only that item in the photo, filling most of the frame
- Before each item's photos, send its number (for example "7") so I know which one it is"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--per-day", type=int, default=25)
    a = ap.parse_args()

    todo = list(csv.DictReader(open(DATA / "images_todo.csv", encoding="utf-8-sig")))
    pdf_name = {}
    for f in ("import_report_pilot.csv", "import_report.csv"):
        p = DATA / f
        if p.exists():
            for r in csv.DictReader(open(p, encoding="utf-8-sig")):
                if r.get("sku"):
                    pdf_name[r["sku"]] = r["pdf_name"]

    def area(t):
        top = t["category"].split(" > ")[0]
        return AREA_ORDER.index(top) if top in AREA_ORDER else len(AREA_ORDER)

    in_stock = sorted((t for t in todo if int(t["stock"] or 0) > 0),
                      key=lambda t: (area(t), t["category"], -int(t["stock"]), t["name"]))
    later = sorted((t for t in todo if int(t["stock"] or 0) <= 0), key=lambda t: (area(t), t["category"], t["name"]))

    days = [in_stock[i:i + a.per_day] for i in range(0, len(in_stock), a.per_day)]
    out = DATA / "photo_batches"
    out.mkdir(parents=True, exist_ok=True)

    msgs, tracker = [], []
    for d, items in enumerate(days, 1):
        areas = list(OrderedDict.fromkeys(t["category"].split(" > ")[0] for t in items))
        lines = [f"*Little Loot product photos: Day {d} of {len(days)}*",
                 f"({' + '.join(areas)})", "",
                 f"Please send photos of these {len(items)} items:", ""]
        for n, t in enumerate(items, 1):
            lines.append(f"{n}. {pdf_name.get(t['sku'], t['name'])}")
            tracker.append({"day": d, "item_no": n, "code": t["sku"], "vyapar_name": pdf_name.get(t["sku"], ""),
                            "site_name": t["name"], "category": t["category"], "stock": t["stock"],
                            "photos_received": "", "edited": "", "uploaded_and_visible": ""})
        lines += ["", TIPS if d == 1 else
                  "Same as before: plain light background, daylight, 3-4 photos per item, one per colour, "
                  "and send the item number before its photos.", "", "Thank you!"]
        msgs.append("\n".join(lines))

    if later:
        lines = ["*Little Loot: items to photograph when they are back in stock*", "",
                 "These show 0 stock in Vyapar right now. When any of them comes back in, please send "
                 "photos the same way (send the item code before the photos):", ""]
        for t in later:
            lines.append(f"- {pdf_name.get(t['sku'], t['name'])} ({t['sku']})")
            tracker.append({"day": "restock", "item_no": "", "code": t["sku"], "vyapar_name": pdf_name.get(t["sku"], ""),
                            "site_name": t["name"], "category": t["category"], "stock": t["stock"],
                            "photos_received": "", "edited": "", "uploaded_and_visible": ""})
        msgs.append("\n".join(lines))

    sep = "\n\n" + "=" * 60 + "\n\n"
    (out / "whatsapp_messages.txt").write_text(sep.join(msgs) + "\n", encoding="utf-8")
    with open(out / "photo_tracker.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(tracker[0].keys()))
        w.writeheader(); w.writerows(tracker)
    print(f"{len(in_stock)} in stock -> {len(days)} days of up to {a.per_day}; {len(later)} for when restocked")
    for d, items in enumerate(days, 1):
        areas = " + ".join(OrderedDict.fromkeys(t["category"].split(" > ")[0] for t in items))
        print(f"  Day {d:2d}: {len(items):2d} items  ({areas})")
    print("written:", out / "whatsapp_messages.txt", "and photo_tracker.csv")


if __name__ == "__main__":
    main()
