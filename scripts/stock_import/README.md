# Stock import (Vyapar "Stock Summary Report" PDF → Little Loot)

Adds new products (hidden, no photos) and updates stock for products already on
the site. Safe to re-run: products are matched by id, SKU and their Vyapar name
(`products.pos_name`), so nothing is duplicated.

Data files live in `data/stock_import/` and are **git-ignored** (prices and stock;
this repo is public). Never commit them.

## Setup (once)

Python with the backend requirements plus `pdfplumber`:

    python -m venv .venv-import
    .venv-import\Scripts\pip install -r Backend/Silvee-Backend/requirements.txt pdfplumber

(On Windows, if `psycopg2==2.9.6` won't build, install `psycopg2-binary` instead.)

Database:
- `STOCK_DB_URL=postgresql://user@localhost:5432/littleloot` → a local copy (recommended first).
- Not set → **production**, read from AWS Secrets Manager (`littleloot` AWS profile).
  Writing to production asks you to type `YES`.

## Each new stock report

1. **Build the staging CSV** (read-only):

       python scripts/stock_import/build_csv.py path/to/stock-report.pdf

   Writes `data/stock_import/products.csv`. Each row has a `status`:
   - `existing`: same name as a site product → stock update only
   - `new`: will be created (category suggested from the name; price = PDF price + site markup)
   - `needs_review`: see `review_note`; ignored by the import until you set it to `new` or `existing`
   - `skip`: ignored

   It checks the row count page by page and that the stock adds up to the PDF total.
   ⚠️ Re-running `build_csv.py` overwrites `products.csv`, including your edits. Keep a copy first.

2. **Apply standard decisions** (optional): `python scripts/stock_import/apply_decisions.py`
   skips packing/tax rows and merges safe "close" name matches.

3. **Review/edit `products.csv`** in Excel: names, categories (`category_slug` must be an
   existing slug), prices, statuses. Keep the header row unchanged.

4. **Descriptions** for `new` rows (only fills empty ones; `--overwrite` to redo all):

       python scripts/stock_import/write_descriptions.py

   Uses only facts in the name/category. No materials, ages or safety claims.

5. **Dry run** (default, nothing saved):

       python scripts/stock_import/import_products.py [--limit N] [--only-sku LL-STA-0042]

   Check `data/stock_import/import_report_dryrun.csv`.

6. **Back up production** (see below), then import:

       python scripts/stock_import/import_products.py --commit --limit 20   # pilot
       python scripts/stock_import/import_products.py --commit              # the rest

   Each real run writes its own `import_report_<date-time>.csv` and `images_todo_<date-time>.csv`.

   Outputs `import_report.csv` and `images_todo.csv` (new products to photograph, with
   their codes: Admin → Products → search the code).

7. In the admin panel: add photos to each new product, check it, then switch on
   **Visible on site**.

## Private settings: `data/stock_import/config.json` (git-ignored)

Supplier tags to strip from Vyapar names, and the price markup for new products
(PDF price × factor by price band, rounded up to a price ending in 9):

    {"supplier_tags": ["..."], "price_bands": [[100, 1.5], [500, 1.2], [null, 1.0]]}

(The numbers above are an example format; keep the real ones only in that file.)
Existing products keep their site price unless you change the `price` column yourself.

## Backup before writing to production

    pg_dump -h <RDS host> -U <user> -d <db> -Fc --no-owner -f littleloot-before-import-YYYYMMDD.dump

(Use the values in Secrets Manager `littleloot/production`; set `PGPASSWORD` and
`PGSSLMODE=require` in the environment rather than typing them on the command line.)
Restore if needed: `pg_restore --clean --no-owner -d <db> littleloot-before-import-YYYYMMDD.dump`.

## Files

| File | What it does |
|---|---|
| `common.py` | PDF reader, DB connection, name matching |
| `build_csv.py` | Step 1: PDF → `products.csv` (name clean-up, matching, categories, prices) |
| `apply_decisions.py` | skip non-products, merge safe close matches (in place) |
| `write_descriptions.py` | Step 2: descriptions + detail points for new rows (in place) |
| `import_products.py` | Step 3: dry run / import, reports, images to-do |

Requires the `products.pos_name` column (Alembic `step30_product_pos_name`), which is
created automatically when the backend deploys.
