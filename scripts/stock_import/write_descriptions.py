"""Step 2: write description + detail_points for rows with status `new` (in place).

    python scripts/stock_import/write_descriptions.py [--overwrite]

Rules (kids' products, these go live):
  * Only facts from the PDF row: the product name (incl. size/capacity/count/theme
    words in it) and its category. No materials, ages, sizes, certifications or
    safety claims; nothing like "non-toxic", "BPA-free", "best", "100%".
  * 2–3 sentences, 40–70 words, no emojis, no ALL CAPS, varied openings.
  * Bullets: 3–5 short facts (category, what the name states, true store policies).
Existing products are never touched. Rows that already have a description are
kept unless --overwrite is given.
"""
import csv
import hashlib
import re
import sys
from collections import Counter

from common import DATA

PATH = DATA / "products.csv"

# What the product is for, per sub-category (use, not claims). {n} = product name.
USES = {
    "water-bottles":  ["It is a handy pick for school, tuition and weekend outings.",
                       "Pack it for school, the park or a family day out.",
                       "A cheerful way to keep a drink close at school, play or on the go."],
    "tumblers":       ["Use it at home, in the car or on the go.",
                       "It suits milk, juice or water at home and while travelling.",
                       "A nice everyday sipper for home, play dates and outings."],
    "lunch-boxes":    ["It makes packing school lunches and snacks a little more fun.",
                       "Use it for school lunch, tuition snacks or picnics.",
                       "Great for tiffin time at school and snacks on the go."],
    "tiffin":         ["Use it to carry lunch to school, tuition or work.",
                       "It is handy for packed meals at school and on outings."],
    "lunch-bags":     ["Use it to carry a lunch box and bottle to school or on outings.",
                       "It keeps tiffin, bottle and napkin together for school days."],
    "school-bags":    ["It is made for everyday school and tuition runs.",
                       "Use it for school, tuition classes or short trips."],
    "sling-bags":     ["It is easy to carry on outings, parties and short trips.",
                       "A fun pick for outings, shopping trips and family functions."],
    "pencil-pouches": ["It keeps pens, pencils and erasers together in the school bag.",
                       "Use it to organise stationery for school, tuition or art class."],
    "coin-pouches":   ["It is handy for coins, hair clips, earphones and other little things.",
                       "Use it to keep small things together in a bag or school bag."],
    "duffle-travel":  ["Use it for sleepovers, trips and weekend visits.",
                       "It is a handy carry-all for trips, classes and sleepovers."],
    "jute-bags":      ["Use it for books, shopping or as a gift bag.",
                       "It works well for books, outings and gift packing."],
    "frosted-jelly":  ["It is a fun pick for outings, parties and everyday carry.",
                       "Use it for outings, swimming class or as a party favour."],
    "caps":           ["It is a fun pick for outings, picnics and sunny days.",
                       "Wear it on outings, school trips and holidays."],
    "bags":           ["Use it for outings, classes or to keep things together.",
                       "It is handy for carrying small things on outings and trips."],
    "phoneslings":    ["It keeps a phone easy to reach on outings and errands.",
                       "Use it to carry a phone and small things hands-free."],
    "keychains-all":  ["Clip it on a school bag, pouch or keys.",
                       "It adds a bit of fun to a school bag, pencil pouch or key ring."],
    "phone-charms":   ["Add it to a phone or bag for a little personal touch.",
                       "It is a cute way to personalise a phone or bag."],
    "puzzles":        ["It makes a good quiet-time activity at home or on holidays.",
                       "Work on it alone or together with family on a quiet afternoon, a holiday or a long journey."],
    "board-games":    ["It is a fun pick for family game nights, play dates and holidays.",
                       "Play it with friends and family at home or on trips."],
    "watches-gadgets":["It is a fun little gadget for home, school or outings.",
                       "A fun gift that kids can use every day."],
    "diy-creative":   ["It is a creative activity for holidays, weekends and rainy days.",
                       "Kids can make, paint or build something of their own with it."],
    "activity":       ["It is a fun pick for play time at home, in the car or on holidays.",
                       "A playful little toy for breaks, trips and play dates."],
    "piggy-banks":    ["It is a fun way to start saving coins.",
                       "Use it to save up coins for something special."],
    "gift-sets":      ["It is ready to give for birthdays, festivals and return gifts.",
                       "A ready-made gift for birthdays and special days."],
    "accessories":    ["It is a sweet gift for birthdays, dress-up days and everyday styling.",
                       "It is a nice set for school days, parties and everyday styling."],
    "makeup":         ["It is a fun pick for dress-up days, parties and pretend play at home.",
                       "Add it to a vanity or a dress-up kit for parties and play dates."],
    "nails-jewellery":["It is a sweet pick for dress-up days and birthdays.",
                       "Add it to a jewellery box or dress-up kit."],
    "skincare":       ["Add it to an everyday care routine at home, or pack it in a travel pouch for trips.",
                       "It is a simple addition to a daily routine, and easy to pack for holidays and trips."],
    "hair":           ["It is a sweet pick for school days, parties and everyday styling.",
                       "Use it for school, parties or everyday hairstyles."],
    "bath-body":      ["Add it to bath time and everyday routines at home, or pack it for trips.",
                       "It is a nice addition to bath time at home and to a travel pouch for holidays."],
    "hygiene":        ["Keep it in a school bag or at home for everyday use.",
                       "It is handy for school, travel and everyday use."],
    "stickers":       ["Use it to decorate notebooks, diaries, gifts and craft projects.",
                       "It is fun for journals, school projects and craft time."],
    "stationery-sets":["It has the basics for school, tuition or art class.",
                       "A ready set for school and tuition days."],
    "erasers":        ["It is a fun addition to any pencil pouch, ready for school work, homework and drawing time.",
                       "Keep it in the pencil pouch to make homework and drawing time a bit more fun."],
    "sharpeners":     ["It is a fun addition to any pencil pouch, ready for school work, homework and drawing time.",
                       "Keep it in the pencil pouch so pencils are ready for homework, drawing and exams."],
    "scales":         ["Keep it in the pencil pouch for school work, homework and geometry practice.",
                       "Use it for school work, drawing, charts and project work at home or in class."],
    "notebooks":      ["Use it for notes, drawings, lists or a daily journal.",
                       "It is handy for school notes, journaling and doodles."],
    "art-craft":      ["Use it for drawing, colouring and craft projects.",
                       "It is a good pick for art class, projects and holiday crafts."],
    "pens-pencils":   ["Use it for school work, homework, drawing and journaling at home or in class.",
                       "It is a fun addition to any pencil pouch for school, tuition and homework."],
    "stationery":     ["It is handy for school, tuition and home study.",
                       "Use it at school, at home or at the office desk."],
}
OPENINGS = [
    "Meet the {n}, a new arrival in our {c} range at Little Loot.",
    "Say hello to the {n}, one of the newest picks in our {c} range.",
    "New in our {c} range at Little Loot: the {n}, now ready to order.",
    "Add the {n} from our {c} range to your next Little Loot order.",
    "Fresh in our {c} range: the {n}, now available at Little Loot.",
    "Just in at Little Loot: the {n}, a new pick from our {c} range.",
    "From our {c} collection at Little Loot comes the {n}.",
    "Spotted in our {c} range at Little Loot: the {n}, a new arrival.",
]
GIFTING = [
    "It also makes a thoughtful birthday or return gift, and we take bulk orders of 25 or more for parties.",
    "Pick one up as a small gift, or order 25 or more as return gifts for a party.",
    "It is easy to gift on birthdays and festivals, and works well as a return gift too.",
    "Give it as a little surprise, or add it to a birthday hamper.",
    "A sweet choice for birthday return gifts, with bulk orders of 25 or more welcome.",
]
THEMES = ["avenger", "spider-man", "spiderman", "kuromi", "hello kitty", "barbie", "harry potter", "minecraft",
          "doraemon", "zootopia", "powerpuff", "mario", "unicorn", "dino", "panda", "bunny", "bear", "cat",
          "mermaid", "astronaut", "space", "car", "lego", "minion", "k-pop", "pokemon", "sanrio", "teddy",
          "elephant", "rabbit", "flower", "rainbow", "football", "robo", "monster"]


def pick(options, key, salt):
    h = int(hashlib.md5(f"{salt}:{key}".encode()).hexdigest(), 16)
    return options[h % len(options)]


PLURAL_SWAPS = [("It is ", "They are "), ("it is ", "they are "), ("It also makes", "They also make"),
                ("It makes", "They make"), ("It adds", "They add"), ("It keeps", "They keep"),
                ("It has", "They have"), ("It suits", "They suit"), ("It works", "They work"),
                ("Use it", "Use them"), ("Keep it", "Keep them"), ("Clip it", "Clip them"),
                ("Add it", "Add them"), ("Pack it", "Pack them"), ("Wear it", "Wear them"),
                ("Work on it", "Work on them"), ("Give it", "Give them"), ("with it", "with them"),
                ("Play it", "Play them"), ("Pick one up", "Pick some up"),
                ("add it to", "add them to"), ("pack it", "pack them"), ("and works well", "and work well")]


def is_plural(name):
    last = name.split()[-1].lower() if name.split() else ""
    return last.endswith("s") and not last.endswith(("ss", "us", "is"))


def pluralise(text):
    for a, b in PLURAL_SWAPS:
        text = text.replace(a, b)
    return text


def facts(name):
    n = name.lower()
    out = []
    m = re.search(r"(\d+)\s*ml\b", n)
    if m:
        out.append(f"Capacity: {m[1]} ml")
    m = re.search(r"(\d+)\s*(pcs|pieces|pc)\b", n)
    if m:
        out.append(f"{m[1]} pieces")
    m = re.search(r"(\d+)\s*in\s*1", n)
    if m:
        out.append(f"{m[1]}-in-1 design")
    m = re.search(r"(\d+)\s*colou?rs?\b|colou?rs?\s*(\d+)", n)
    if m:
        out.append(f"{m[1] or m[2]} colours")
    m = re.search(r"set of (\d+)|(\d+)\s*(pen|pencil)", n)
    if m:
        out.append(f"Set of {m[1] or m[2]}")
    theme = next((t for t in THEMES if re.search(rf"\b{re.escape(t)}s?\b", n)), None)
    if theme:
        out.append(f"Theme: {theme.title().replace('K-Pop', 'K-pop')}")
    return out


def describe(row):
    n, slug = row["name"], row["category_slug"]
    cat = row["category"] or row["parent_category"] or "kids' gifts"
    key = row["pdf_name"]
    opening = pick(OPENINGS, key, "o").format(n=n, c=cat)
    use = pick(USES.get(slug, USES["stationery"] if "station" in slug else ["A fun pick for kids and gift boxes."]), key, "u")
    gift = pick(GIFTING, key, "g")
    text = f"{opening} {use} {gift}"
    # keep 3 sentences: if short, swap in a longer gifting line; then join two
    # use lines into one sentence if still short
    for g in sorted(GIFTING, key=len, reverse=True):
        if len(text.split()) >= 40:
            break
        text = f"{opening} {use} {g}"
    if is_plural(n):
        text = pluralise(text)
    pts = [f"{row['category']} from our {row['parent_category']} range" if row["parent_category"] != row["category"]
           else f"Part of our {row['category']} range"]
    pts += facts(n)
    pts += ["Free delivery on orders above ₹499", "Bulk orders of 25+ welcome for return gifts"]
    return text, " | ".join(pts[:5])


BANNED = re.compile(r"non-toxic|bpa|safe|certif|best|100%|guarantee|durable|premium quality|leak|age \d|years?\b|"
                    r"waterproof|unbreakable|organic|natural", re.I)


def main():
    global PATH
    overwrite = "--overwrite" in sys.argv
    if "--csv" in sys.argv:
        PATH = __import__("pathlib").Path(sys.argv[sys.argv.index("--csv") + 1])
    with open(PATH, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        cols, rows = reader.fieldnames, list(reader)
    stats = Counter()
    for r in rows:
        if r["status"] != "new":
            continue
        if r["description"] and not overwrite:
            stats["kept"] += 1; continue
        d, p = describe(r)
        r["description"], r["detail_points"] = d, p
        stats["written"] += 1
        wc = len(d.split())
        if not 40 <= wc <= 70:
            stats[f"word count {wc}"] += 1
        if BANNED.search(d) or BANNED.search(p):
            stats["BANNED WORD"] += 1
            print("banned word in:", r["name"], "|", d)
        if re.search(r"[\U0001F300-\U0001FAFF]", d) or re.search(r"\b[A-Z]{4,}\b", d.replace(r["name"], "")):
            stats["emoji/caps"] += 1
    with open(PATH, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader(); w.writerows(rows)
    print(dict(stats))
    openings = Counter(" ".join(r["description"].split()[:3]) for r in rows if r["status"] == "new")
    print("most common openings:", openings.most_common(5))


if __name__ == "__main__":
    main()
