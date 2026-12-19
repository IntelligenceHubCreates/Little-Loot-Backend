"""Site-wide sale (End of Year Sale 2026).

While the sale runs, every product's selling price is reduced by a percentage:
15% for water bottles, lunch boxes and tiffins, 10% for everything else. It
starts and stops by itself (dates below, India time) — no database changes.

Where it applies:
  * unit_price(): the price charged at checkout (payments.price_cart, legacy
    orders, reel cards). Coupons still apply on top, to the sale subtotal.
  * apply_to_payload(): product data sent to the shop, so every page shows the
    sale price with the normal price crossed out (amount_discount is rewritten).
  * Admin screens ask with ?raw_prices=1 and get the real stored prices, so an
    edit during the sale never saves the sale price permanently.
Keep SALE_* in final-project/src/lib/sale.ts in step (banner + announcement bar).
"""
import math
from contextvars import ContextVar
from datetime import datetime, timedelta, timezone
from typing import Optional

IST = timezone(timedelta(hours=5, minutes=30))
SALE_NAME = "End of Year Sale"
SALE_STARTS = datetime(2026, 12, 19, 0, 0, 0, tzinfo=IST)
SALE_ENDS = datetime(2026, 12, 31, 23, 59, 59, tzinfo=IST)
CATEGORY_PERCENT = {"water-bottles": 15, "lunch-boxes": 15, "tiffin": 15}
DEFAULT_PERCENT = 10

# Set per request by the middleware in app.main when ?raw_prices=1 (admin screens).
RAW_PRICES: ContextVar[bool] = ContextVar("raw_prices", default=False)


def is_active(now: Optional[datetime] = None) -> bool:
    now = now or datetime.now(IST)
    return SALE_STARTS <= now <= SALE_ENDS


def percent_for(sub_category_slug: Optional[str], now: Optional[datetime] = None) -> int:
    if not is_active(now):
        return 0
    return CATEGORY_PERCENT.get((sub_category_slug or "").strip().lower(), DEFAULT_PERCENT)


def base_unit(original_price, amount_discount, percentage_discount) -> float:
    """The normal selling price (same rule everywhere: amount wins, else percentage)."""
    orig = float(original_price or 0)
    amt = float(amount_discount or 0)
    pct = float(percentage_discount or 0)
    if amt > 0:
        unit = orig - amt
    elif pct > 0:
        unit = float(math.floor(orig - orig * pct / 100 + 0.5))
    else:
        unit = orig
    return max(0.0, unit)


def sale_unit(base: float, percent: int) -> float:
    if percent <= 0:
        return base
    return max(0.0, float(math.floor(base * (100 - percent) / 100 + 0.5)))


def unit_price(product, now: Optional[datetime] = None) -> float:
    """What a customer pays for one item right now (before personalisation and coupons)."""
    base = base_unit(product.original_price, getattr(product, "amount_discount", 0),
                     getattr(product, "percentage_discount", 0))
    return sale_unit(base, percent_for(getattr(product, "sub_category_slug", None), now))


def apply_to_payload(obj) -> None:
    """Rewrite a serialized product's discount fields to the sale price (in place).
    Works on pydantic models and dicts. No-op outside the sale or for admin requests."""
    if RAW_PRICES.get():
        return
    get = obj.get if isinstance(obj, dict) else (lambda k, d=None: getattr(obj, k, d))
    if get("sale_percent"):          # already applied (payload re-validated): never discount twice
        return
    pct = percent_for(get("sub_category_slug"))
    if not pct or not get("original_price"):
        return
    orig = int(get("original_price") or 0)
    final = int(sale_unit(base_unit(orig, get("amount_discount", 0), get("percentage_discount", 0)), pct))
    values = {"amount_discount": orig - final, "percentage_discount": 0,
              "sale_percent": pct, "sale_name": SALE_NAME}
    for k, v in values.items():
        if isinstance(obj, dict):
            obj[k] = v
        else:
            try:
                setattr(obj, k, v)
            except (AttributeError, ValueError):  # field not declared on this model
                pass
