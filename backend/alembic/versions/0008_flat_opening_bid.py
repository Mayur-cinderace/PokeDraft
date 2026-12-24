"""Every lot opens at 10 credits, independent of valuation."""

from alembic import op

revision = "0008_flat_opening_bid"
down_revision = "0007_api_rate_limits"
branch_labels = None
depends_on = None

NAME = "ck_auction_pool_items_opening_bid_source"
TABLE = "auction_pool_items"


def upgrade() -> None:
    op.drop_constraint(NAME, TABLE, type_="check")
    op.create_check_constraint(
        NAME,
        TABLE,
        "(source_status = 'valued' AND source_base_bid IS NOT NULL)"
        " OR (source_status = 'insufficient_data' AND source_base_bid IS NULL"
        " AND opening_bid = 10)",
    )


def downgrade() -> None:
    op.drop_constraint(NAME, TABLE, type_="check")
    op.execute(
        f"ALTER TABLE {TABLE} ADD CONSTRAINT {NAME} CHECK ("
        "(source_status = 'valued' AND source_base_bid = opening_bid)"
        " OR (source_status = 'insufficient_data' AND opening_bid = 10)) NOT VALID"
    )
