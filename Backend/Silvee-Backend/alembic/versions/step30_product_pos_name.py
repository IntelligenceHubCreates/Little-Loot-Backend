"""Step 30: products.pos_name — the item's name in the shop's Vyapar stock report

Revision ID: step30_product_pos_name
Revises: step29_coupon_first_order
Create Date: 2026-12-13

Lets scripts/stock_import match future stock reports to products reliably,
even after a product is renamed on the site. Nullable and unique (several
NULLs allowed). Idempotent; downgrade drops the column.
"""
from typing import Union
from alembic import op
import sqlalchemy as sa


revision: str = 'step30_product_pos_name'
down_revision: Union[str, None] = 'step29_coupon_first_order'
branch_labels = None
depends_on = None


def upgrade() -> None:
    cols = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("products")}
    if "pos_name" not in cols:
        op.add_column("products", sa.Column("pos_name", sa.String(255), nullable=True))
        op.create_unique_constraint("uq_products_pos_name", "products", ["pos_name"])


def downgrade() -> None:
    cols = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("products")}
    if "pos_name" in cols:
        op.drop_constraint("uq_products_pos_name", "products", type_="unique")
        op.drop_column("products", "pos_name")
