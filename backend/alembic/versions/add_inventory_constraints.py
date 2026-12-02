"""Enforce stock and order-line ranges without rewriting existing SQLite tables."""
from alembic import op
import sqlalchemy as sa

revision = 'add_inventory_constraints'
down_revision = 'add_promotion_history'
branch_labels = None
depends_on = None

PRODUCT_CHECKS = {
    'ck_products_price_range': 'price >= 0.01 AND price <= 1000000000',
    'ck_products_stock_range': 'stock_qty IS NULL OR (stock_qty >= 0 AND stock_qty <= 2147483647 AND stock_qty = CAST(stock_qty AS INTEGER))',
    'ck_products_moq_range': 'moq IS NULL OR (moq >= 1 AND moq <= 10000 AND moq = CAST(moq AS INTEGER))',
    'ck_products_weight_range': 'weight_kg IS NULL OR (weight_kg > 0 AND weight_kg <= 1.7976931348623157e308)',
}
ITEM_CHECKS = {
    'ck_order_items_quantity_range': 'quantity >= 1 AND quantity <= 10000 AND quantity = CAST(quantity AS INTEGER)',
    'ck_order_items_price_range': 'unit_price >= 0.01 AND unit_price <= 1000000000',
    'ck_order_items_subtotal_range': 'subtotal >= 0 AND subtotal <= 1000000000000',
    'ck_order_items_weight_range': 'weight_kg IS NULL OR (weight_kg > 0 AND weight_kg <= 1.7976931348623157e308)',
}


def _invalid_sqlite_row(kind: str, prefix: str) -> str:
    p = prefix
    if kind == 'products':
        return (f"typeof({p}price) NOT IN ('integer','real') OR {p}price < 0.01 OR {p}price > 1000000000 "
                f"OR ({p}stock_qty IS NOT NULL AND (typeof({p}stock_qty) != 'integer' OR {p}stock_qty < 0 OR {p}stock_qty > 2147483647)) "
                f"OR ({p}moq IS NOT NULL AND (typeof({p}moq) != 'integer' OR {p}moq < 1 OR {p}moq > 10000)) "
                f"OR ({p}weight_kg IS NOT NULL AND (typeof({p}weight_kg) NOT IN ('integer','real') OR {p}weight_kg <= 0 OR {p}weight_kg > 1.7976931348623157e308))")
    return (f"typeof({p}quantity) != 'integer' OR {p}quantity < 1 OR {p}quantity > 10000 "
            f"OR typeof({p}unit_price) NOT IN ('integer','real') OR {p}unit_price < 0.01 OR {p}unit_price > 1000000000 "
            f"OR typeof({p}subtotal) NOT IN ('integer','real') OR {p}subtotal < 0 OR {p}subtotal > 1000000000000 "
            f"OR ({p}weight_kg IS NOT NULL AND (typeof({p}weight_kg) NOT IN ('integer','real') OR {p}weight_kg <= 0 OR {p}weight_kg > 1.7976931348623157e308))")


def upgrade():
    bind = op.get_bind()
    sqlite = bind.dialect.name == 'sqlite'
    for table, checks in (('products', PRODUCT_CHECKS), ('order_items', ITEM_CHECKS)):
        invalid = _invalid_sqlite_row(table, '') if sqlite else ' OR '.join(f'NOT ({condition})' for condition in checks.values())
        count = bind.execute(sa.text(f'SELECT COUNT(*) FROM {table} WHERE {invalid}')).scalar()
        if count:
            raise RuntimeError(f'Inventory constraints require review of {count} invalid {table} records; this migration did not modify them')
    if sqlite:
        for table in ('products', 'order_items'):
            for event in ('INSERT', 'UPDATE'):
                trigger = f'guard_{table}_{event.lower()}'
                condition = _invalid_sqlite_row(table, 'NEW.')
                op.execute(f"CREATE TRIGGER {trigger} BEFORE {event} ON {table} WHEN {condition} BEGIN SELECT RAISE(ABORT, 'Invalid {table} inventory values'); END")
    else:
        for table, checks in (('products', PRODUCT_CHECKS), ('order_items', ITEM_CHECKS)):
            for name, condition in checks.items():
                op.create_check_constraint(name, table, condition)


def downgrade():
    if op.get_bind().dialect.name == 'sqlite':
        for table in ('products', 'order_items'):
            for event in ('INSERT', 'UPDATE'):
                op.execute(f'DROP TRIGGER guard_{table}_{event.lower()}')
    else:
        for table, checks in (('products', PRODUCT_CHECKS), ('order_items', ITEM_CHECKS)):
            for name in checks:
                op.drop_constraint(name, table, type_='check')
