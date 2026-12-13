"""Step 1: stock PDF -> data/stock_import/products.csv (staging, for review).

    python scripts/stock_import/build_csv.py [path/to/stock-report.pdf]

Read-only against the database. Nothing is created or changed on the site.

Per row:
  existing      exact (cleaned) name match to a product on the site -> stock update only
  new           not on the site; category suggested from the name; price = PDF + site markup
  needs_review  anything uncertain (see review_note) — never guessed silently
"""
import csv
import json
import math
import re
import sys
from collections import Counter, defaultdict

from common import DATA, DEFAULT_PDF, connect, norm, read_pdf

# ── Name clean-up ────────────────────────────────────────────────────────────
# Supplier / internal tags seen in the Vyapar item names (removed from the shop name).
# Supplier/internal tags and the price markup are business data: they live in the
# git-ignored data/stock_import/config.json (this repo is public).
CONFIG = json.loads((DATA / "config.json").read_text(encoding="utf-8")) if (DATA / "config.json").exists() else {}
SUPPLIER_TAGS = set(CONFIG.get("supplier_tags", []))
TRAILING_CODES = re.compile(r"(\s+(r|v2|aa|d|\d{3,4}[a-z]?))+$", re.I)
TYPOS = {
    "stationary": "Stationery", "bottl": "Bottle", "totte": "Tote", "crochia": "Crochet",
    "floroscent": "Fluorescent", "extrenal": "External", "kawai": "Kawaii", "sharpene": "Sharpener",
    "patche": "Patch", "dairy": "Diary", "cuter": "Cutter", "magent": "Magnet", "hairr": "Hair",
    "doremon": "Doraemon", "boxx": "Box", "mike": "Mic", "kromi": "Kuromi", "cutuu": "Cutie",
    "hamperbags": "Hamper Bags", "1pen": "1 Pen", "12color": "12 Colour", "6pencil": "6 Pencil",
    "colors": "Colours", "color": "Colour", "coloring": "Colouring", "uni": "Unicorn",
    "transy": "Transparent", "lv": "LV", "uno": "UNO", "lcd": "LCD", "diy": "DIY", "3d": "3D",
    "7d": "7D", "xo": "XO", "k-pop": "K-Pop", "ml": "ml", "a5": "A5", "a7": "A7", "a4": "A4",
    "eva": "EVA", "ufo": "UFO", "iphone": "iPhone", "n": "and", "&": "&", "tt": "TT",
}
SMALL = {"and", "with", "of", "for", "in", "on", "or", "the", "a", "plus", "to"}


def clean_name(raw: str):
    """-> (clean title-case name, list of notes about what was changed)."""
    notes = []
    s = raw.replace("’", "'").strip()
    s2 = TRAILING_CODES.sub("", s)
    if s2 != s:
        notes.append(f"removed code '{s[len(s2):].strip()}'")
        s = s2
    words = []
    for w in s.split():
        lw = w.lower()
        if lw in SUPPLIER_TAGS:
            notes.append(f"removed supplier tag '{w}'"); continue
        if lw in TYPOS:
            fixed = TYPOS[lw]
            if fixed.lower() != lw:
                notes.append(f"'{w}'→'{fixed}'")
            words.append(fixed); continue
        if re.fullmatch(r"\d+(ml|l|pcs|cm)?", lw):
            words.append(lw); continue
        words.append(w if (w.isupper() and len(w) > 1) else w.capitalize())
    out = []
    for i, w in enumerate(words):
        out.append(w.lower() if (i and w.lower() in SMALL) else w)
    return " ".join(out).strip(), notes


# ── Rows that aren't products, or are too vague to list ──────────────────────
NOT_PRODUCT = re.compile(r"^(tax|exc|packing|packing n bilt|covers and packing|covers|add ons stanley|"
                         r"character add ons|name customisation|paper bags|transparent cover)$", re.I)
TOO_VAGUE = {"book", "box", "set", "game", "charm", "pouch", "purse", "accessories", "cars", "watch",
             "cap", "diary", "bracelet", "soap", "stamp", "stamps", "erasers", "pencils", "toothbrush",
             "slime", "hair band", "head bands", "jackets", "straws", "rakhi", "compact", "kajal",
             "lipsticks", "nariyal", "ubatan", "chashmaa", "rg wood", "especially 4 u", "gobble",
             "pencil set", "lunch boxes", "piggy banks", "erasers", "highlighter", "covers"}

# ── Category suggestions: first matching rule wins (sub-category slug) ──────
RULES = [
    (r"phone (sling|bag)|mobile sling|sling.*phone", "phoneslings"),
    (r"phone charm|charms mobile|mobile keychain", "phone-charms"),
    (r"keychain|key chain|bag charm|croc charm|crochet charm|crochia|keychain charms|charms", "keychains-all"),
    (r"piggy bank", "piggy-banks"),
    (r"puzzle|tangram|infinity cube|maze", "puzzles"),
    (r"\buno\b|tic tac|\bxo\b|x o |dobble|ludo|connect game|tambola|magnetism game|rope game|"
     r"double spin game|hang tt|rainbow ball game|mikodo|electric xo|stick game|card game", "board-games"),
    (r"sharpener(?!.*pouch)", "sharpeners"),
    (r"paint book|colou?ring book|colou?ring set|sketch", "art-craft"),
    (r"watch|projector|laser|karaoke|lamp|fan\b|fans\b|calculator|tape recorder|camera|mic\b", "watches-gadgets"),
    (r"\bdiy\b|clay|slime|kit\b|science|magnet set|shrink art|canvas|mold and paint|face painting|"
     r"foil art|lcd|slate|beads|wood diy|lego build|sketches", "diy-creative"),
    (r"squishy|spinner|spin ball|spin game|bey ?blade|pull car|hot wheel|jumping car|flip car|block car|"
     r"single car|watch car|dino gun|moon ball|spring toy|mouth organ|bubble|pop it|car toy|toy\b|"
     r"slap band|keypad clicki|metal spinner|unicorn fluffy", "activity"),
    (r"measuring tape", "scales"),
    (r"correction tape", "stationery"),
    (r"straw cap|straws?\b", "water-bottles"),
    (r"school bag|backpack|tuition", "school-bags"),
    (r"lunch bag|bento|snack bag", "lunch-bags"),
    (r"pencil pouch|pencil case|pencil box|sharpener eraser pouch|zip pouch|stationery pouch|"
     r"password pencil", "pencil-pouches"),
    (r"coin pouch|coin bag|purse|wallet|clutch|card holder", "coin-pouches"),
    (r"duffle|travel bag|suitcase|trolley|hard case bag", "duffle-travel"),
    (r"jute|tote", "jute-bags"),
    (r"jelly|frosted|holographic", "frosted-jelly"),
    (r"sling|cross bag|side bag|waist bag|bling", "sling-bags"),
    (r"\bcaps?\b|swim cap|ear muff", "caps"),
    (r"tumbler|mug|cup\b|coffee cup|sipper|sippy|stanley", "tumblers"),
    (r"water ?colou?r", "art-craft"),
    (r"magic water book|water book", "diy-creative"),
    (r"bottle|water", "water-bottles"),
    (r"tiffin|soup|food jar|insulated", "tiffin"),
    (r"lunch box|lunch set|snack box|cutlery|bowl|lunch boxes", "lunch-boxes"),
    (r"gift set|hamper", "gift-sets"),
    (r"accessor(y|ies) set|hair set|box accessories", "accessories"),
    (r"lipstick|kajal|lip balm|makeup|compact|face palette|nail|mini mist|vanity", "makeup"),
    (r"bracelet|ring set|jewel|necklace|goggles case", "nails-jewellery"),
    (r"serum|cleanser|sunscreen|moisturi|face|skin", "skincare"),
    (r"hair|scrunchie|claw|clip|head ?band|ribbon|pins?\b|comb", "hair"),
    (r"soap|bath salt|loofah|shampoo|towel|ubatan", "bath-body"),
    (r"toothbrush|tooth brush|tissue|wet wipes|wipes|brush", "hygiene"),
    (r"sticker|stick ons|washi|tape\b|sticky", "stickers"),
    (r"stationery set|stationary set|pen set|pencil set|stationery|stationary", "stationery-sets"),
    (r"eraser", "erasers"),
    (r"sharpener", "sharpeners"),
    (r"scale|ruler|measuring tape", "scales"),
    (r"diary|notebook|note book|\bpad\b|exam pad|book\b|books\b", "notebooks"),
    (r"marker|crayon|colour|color|paint|palette|brushes", "art-craft"),
    (r"pen\b|pens\b|pencil|highlighter|gel pen|fountain", "pens-pencils"),
    (r"folder|file|bookmark|book cover|correction|glue|stamp|pen stand|book holder", "stationery"),
    (r"pouch|bag\b|bags\b", "bags"),
]
RULES = [(re.compile(p, re.I), slug) for p, slug in RULES]

# ── Price: PDF (shop) price + the site's own markup, by price band ──────────
# [[upper limit, factor], ...] from config.json; last limit null = no limit.
BANDS = [(math.inf if lim is None else lim, f) for lim, f in CONFIG.get("price_bands", [[None, 1.0]])]
if "price_bands" not in CONFIG:
    print("WARNING: data/stock_import/config.json missing: new products get the PDF price unchanged")


def site_price(pdf_price: float) -> int:
    factor = next(f for limit, f in BANDS if pdf_price < limit)
    if factor == 1.0:
        return int(round(pdf_price))
    p = math.ceil(pdf_price * factor)
    return p + (9 - p % 10) % 10        # round UP to the next price ending in 9


def main():
    pdf = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_PDF
    raw_rows, per_page, problems = read_pdf(pdf)
    totals = [r["total"] for r in raw_rows if "total" in r]
    rows = [r for r in raw_rows if "total" not in r]

    conn = connect(readonly=True)
    cur = conn.cursor()
    cur.execute("""SELECT c.slug, c.name, p.slug, p.name FROM categories c
                   LEFT JOIN categories p ON p.id = c.parent_id WHERE c.is_active""")
    cats = {slug: {"name": name, "parent_slug": ps, "parent_name": pn} for slug, name, ps, pn in cur.fetchall()}
    cur.execute("""SELECT id::text, name, sku, original_price, amount_discount, percentage_discount, count,
                          category, sub_category_slug, is_active FROM products""")
    site = {}
    for pid, name, sku, op, ad, pd, cnt, cat, sub, act in cur.fetchall():
        site.setdefault(norm(name), []).append(dict(id=pid, name=name, sku=sku, op=float(op), ad=ad, pd=pd,
                                                    count=cnt, category=cat, sub=sub, active=act))
    conn.close()

    import difflib
    site_keys = list(site)
    out = []
    clean_keys = Counter()
    for r in rows:
        name, notes = clean_name(r["name"])
        r["clean"], r["notes"] = name, notes
        clean_keys[norm(re.sub(r"s\b", "", name.lower()))] += 1

    for r in rows:
        pdf_name, name, notes = r["name"], r["clean"], list(r["notes"])
        review = []
        stock = r["stock"]
        rec = {k: "" for k in COLUMNS}
        rec.update(pdf_serial=r["serial"], pdf_page=r["page"], pdf_name=pdf_name, pdf_price=f"{r['price']:.2f}",
                   pdf_stock=f"{stock:g}", featured="false", visible="false", personalisation="false",
                   discount_percent=0, discount_amount=0, colors="")

        # stock
        if stock != int(stock):
            review.append(f"stock {stock:g} is not a whole number")
            stock_count = ""
        elif stock < 0:
            notes.append(f"PDF stock {stock:g} (oversold) → 0")
            stock_count = 0
        else:
            stock_count = int(stock)
        rec["stock_count"] = stock_count

        key = norm(pdf_name)
        match = site.get(key) or site.get(norm(name))
        if match:
            if len(match) > 1:
                review.append(f"{len(match)} site products share this name: " + ", ".join(m["sku"] or m["id"] for m in match))
            m = match[0]
            sell = m["op"] - m["ad"] if m["ad"] else (round(m["op"] - m["op"] * m["pd"] / 100) if m["pd"] else m["op"])
            c = cats.get(m["sub"] or "", {})
            rec.update(status="existing", sku=m["sku"] or "", name=m["name"], existing_product_id=m["id"],
                       category=c.get("name") or m["category"] or "", category_slug=m["sub"] or "",
                       price=int(m["op"]), discount_amount=m["ad"] or 0, discount_percent=m["pd"] or 0,
                       site_selling_price=int(sell), existing_stock=m["count"],
                       new_arrival="unchanged", visible="unchanged", featured="unchanged",
                       personalisation="unchanged", match="exact name")
            if review:
                rec["status"] = "needs_review"
        else:
            # new product
            rec.update(name=name, new_arrival="true", price=site_price(r["price"]), match="none")
            close = difflib.get_close_matches(key, site_keys, n=1, cutoff=0.82)
            if close:
                m = site[close[0]][0]
                review.append(f"maybe the same as site product '{m['name']}' ({m['sku']}) — confirm or treat as new")
                rec["match"] = f"close: {m['name']}"
                rec["existing_product_id"] = m["id"]
            if not pdf_name.strip() or re.fullmatch(r"[\d\s]+", pdf_name):
                review.append("name is only a number/code — what is this product?")
            if NOT_PRODUCT.match(pdf_name.strip()):
                review.append("looks like packing/tax/service, not a product — suggest skip")
            elif norm(pdf_name) in TOO_VAGUE or norm(name) in TOO_VAGUE:
                review.append("name too vague to list on the site — needs a proper name")
            if clean_keys[norm(re.sub(r"s\b", "", name.lower()))] > 1:
                review.append("near-duplicate of another PDF row (e.g. plural/typo) — merge?")
            if "customis" in pdf_name.lower() or "personalis" in pdf_name.lower():
                review.append("personalisation mentioned — set it up in admin")
            slug = next((s for rx, s in RULES if rx.search(name) or rx.search(pdf_name)), None)
            if slug and slug in cats:
                rec["category_slug"] = slug
                rec["category"] = cats[slug]["name"]
                rec["parent_category"] = cats[slug]["parent_name"] or cats[slug]["name"]
            else:
                review.append("no category could be matched from the name")
            if r["price"] <= 0:
                review.append("price missing")
            rec["status"] = "needs_review" if review else "new"
        rec["parent_category"] = rec.get("parent_category") or (
            (cats.get(rec["category_slug"], {}).get("parent_name") or rec["category"]) if rec["category_slug"] else "")
        rec["review_note"] = "; ".join(review)
        rec["clean_up_note"] = "; ".join(notes)
        out.append(rec)

    # row #563 etc.: numbered lines we could not read at all
    for p in problems:
        rec = {k: "" for k in COLUMNS}
        parts = p["line"].split("₹")
        rec.update(pdf_serial=parts[0].strip(), pdf_page=p["page"], status="needs_review",
                   review_note=f"row has no item name: '{p['line']}'",
                   pdf_price=parts[1].split()[0] if len(parts) > 1 else "",
                   pdf_stock=parts[1].split()[-1] if len(parts) > 1 else "")
        out.append(rec)
    # one site product must get stock from exactly one PDF row
    owners = defaultdict(list)
    for rec in out:
        if rec["match"] == "exact name":
            owners[rec["existing_product_id"]].append(rec)
    for pid, recs in owners.items():
        for rec in recs:
            extra = []
            if len(recs) > 1:
                extra.append("several PDF rows match this one site product (" +
                             ", ".join(x["pdf_name"] for x in recs) + ") — which stock is right, or are they different products?")
            if norm(rec["pdf_name"]) != norm(rec["name"]):
                extra.append("matched only after removing a code/supplier tag — confirm it is the same product")
            if extra:
                rec["status"] = "needs_review"
                rec["review_note"] = "; ".join(filter(None, [rec["review_note"], *extra]))
    out.sort(key=lambda x: int(x["pdf_serial"] or 0))

    DATA.mkdir(parents=True, exist_ok=True)
    with open(DATA / "products.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        w.writeheader(); w.writerows(out)

    # ── summary ──
    st = Counter(r["status"] for r in out)
    print(f"PDF: {pdf}")
    print("rows per page:", ", ".join(f"p{x['page']}={x['parsed']}/{x['numbered_lines']}" for x in per_page))
    print(f"total rows: {len(out)} (PDF serials 1..{max(int(r['pdf_serial']) for r in out)})")
    s_sum = sum(float(r['pdf_stock']) for r in out if r['pdf_stock'])
    print(f"stock total read: {s_sum:g}  | PDF says: {totals[0] if totals else '?'}")
    print("status:", dict(st))
    why = Counter()
    for r in out:
        for n in filter(None, r["review_note"].split("; ")):
            why[re.sub(r"'.*?'|\(.*?\)|\d+", "…", n)[:70]] += 1
    print("needs_review reasons:"); [print(f"  {v:4d}  {k}") for k, v in why.most_common()]
    by_cat = Counter((r["parent_category"], r["category"]) for r in out if r["status"] == "new")
    print("new products by suggested category:"); [print(f"  {v:4d}  {p} > {c}") for (p, c), v in sorted(by_cat.items())]
    site_ids = {r["existing_product_id"] for r in out if r["status"] == "existing"}
    missing = [m["name"] for ms in site.values() for m in ms if m["id"] not in site_ids]
    print(f"site products not in the PDF (left untouched): {len(missing)}")
    print(f"written: {DATA / 'products.csv'}")


COLUMNS = ["status", "review_note", "sku", "name", "parent_category", "category", "category_slug",
           "price", "stock_count", "discount_percent", "discount_amount", "description", "detail_points",
           "colors", "featured", "new_arrival", "visible", "personalisation",
           "pdf_serial", "pdf_page", "pdf_name", "pdf_price", "pdf_stock", "clean_up_note",
           "match", "existing_product_id", "existing_stock", "site_selling_price"]

if __name__ == "__main__":
    main()
