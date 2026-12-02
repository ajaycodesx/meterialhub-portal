import sqlite3
import subprocess
import sys
import tempfile
from contextlib import closing
from pathlib import Path
import pytest

backend_root = Path(__file__).resolve().parent.parent


def test_return_migration_preserves_stock_history_and_refuses_receipt_loss():
    with tempfile.TemporaryDirectory() as temp_dir:
        db_path = Path(temp_dir) / 'returns.db'
        args = [sys.executable, '-m', 'alembic', '-x', f'url=sqlite+aiosqlite:///{db_path.as_posix()}']
        result = subprocess.run(args + ['upgrade', 'add_stock_movements'], cwd=str(backend_root), capture_output=True, text=True)
        assert result.returncode == 0, result.stderr
        with closing(sqlite3.connect(db_path)) as db:
            with db:
                db.execute("INSERT INTO stock_movements (id, product_id, kind, unit, before_qty, after_qty, created_at) VALUES ('m', 'p', 'reserved', 'bag', 3, 2, '2026-01-01')")
        result = subprocess.run(args + ['upgrade', 'head'], cwd=str(backend_root), capture_output=True, text=True)
        assert result.returncode == 0, result.stderr
        with closing(sqlite3.connect(db_path)) as db:
            assert db.execute("SELECT before_qty, after_qty FROM stock_movements WHERE id='m'").fetchone() == (3, 2)
            with db:
                db.execute("INSERT INTO return_receipts (id, dispute_id, order_id, order_item_id, product_id, merchant_id, quantity, unit, disposition, note, request_key, actor_id, created_at) VALUES ('r', 'd', 'o', 'i', 'p', 'v', 1, 'bag', 'damaged', 'Received', 'k', 'a', '2026-01-01')")
        result = subprocess.run(args + ['downgrade', 'add_stock_movements'], cwd=str(backend_root), capture_output=True, text=True)
        assert result.returncode != 0 and 'Cannot remove recorded return receipts' in result.stderr
        with closing(sqlite3.connect(db_path)) as db:
            assert db.execute('SELECT COUNT(*) FROM return_receipts').fetchone()[0] == 1


def test_damage_action_migration_refuses_data_loss():
    with tempfile.TemporaryDirectory() as temp_dir:
        db_path = Path(temp_dir) / 'damage.db'
        args = [sys.executable, '-m', 'alembic', '-x', f'url=sqlite+aiosqlite:///{db_path.as_posix()}']
        result = subprocess.run(args + ['upgrade', 'head'], cwd=str(backend_root), capture_output=True, text=True)
        assert result.returncode == 0, result.stderr
        with closing(sqlite3.connect(db_path)) as db:
            with db:
                db.execute("INSERT INTO damaged_stock_actions (id, receipt_id, action, quantity, note, request_key, actor_id, created_at) VALUES ('a', 'r', 'disposed', 1, 'Disposed', 'k', 'admin', '2026-01-01')")
        result = subprocess.run(args + ['downgrade', 'add_return_receipts'], cwd=str(backend_root), capture_output=True, text=True)
        assert result.returncode != 0 and 'Cannot remove recorded damaged-stock actions' in result.stderr
        with closing(sqlite3.connect(db_path)) as db:
            assert db.execute('SELECT COUNT(*) FROM damaged_stock_actions').fetchone()[0] == 1


def test_support_message_migration_refuses_data_loss():
    with tempfile.TemporaryDirectory() as temp_dir:
        db_path = Path(temp_dir) / 'messages.db'
        args = [sys.executable, '-m', 'alembic', '-x', f'url=sqlite+aiosqlite:///{db_path.as_posix()}']
        result = subprocess.run(args + ['upgrade', 'head'], cwd=str(backend_root), capture_output=True, text=True)
        assert result.returncode == 0, result.stderr
        with closing(sqlite3.connect(db_path)) as db:
            with db:
                db.execute("INSERT INTO dispute_messages (id, dispute_id, sender_id, sender_role, body, request_key, created_at) VALUES ('msg', 'case', 'user', 'buyer', 'Hello', 'key', '2026-01-01')")
        result = subprocess.run(args + ['downgrade', '-1'], cwd=str(backend_root), capture_output=True, text=True)
        assert result.returncode != 0 and 'Cannot remove support messages' in result.stderr
        with closing(sqlite3.connect(db_path)) as db:
            assert db.execute('SELECT COUNT(*) FROM dispute_messages').fetchone()[0] == 1


def test_alembic_upgrade_and_downgrade_disposable():
    """Verify that Alembic migrations run cleanly against a disposable database."""
    with tempfile.TemporaryDirectory() as temp_dir:
        test_db_path = Path(temp_dir) / "test_migration.db"
        test_db_url = f"sqlite+aiosqlite:///{test_db_path.as_posix()}"

        res = subprocess.run(
            [sys.executable, "-m", "alembic", "-x", f"url={test_db_url}", "upgrade", "head"],
            cwd=str(backend_root),
            capture_output=True,
            text=True,
        )
        assert res.returncode == 0, f"Alembic upgrade failed: {res.stderr}\nOutput: {res.stdout}"

        conn = sqlite3.connect(test_db_path)
        tables = [
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%';"
            ).fetchall()
        ]
        conn.close()

        expected_tables = {
            "alembic_version",
            "users",
            "merchants",
            "categories",
            "commodity_rates",
            "deals",
            "products",
            "orders",
            "order_items",
            "delivery_trips",
            "boq_quotes",
        }
        for expected in expected_tables:
            assert expected in tables, f"Expected table '{expected}' missing from migrated database: {tables}"

        res_down = subprocess.run(
            [sys.executable, "-m", "alembic", "-x", f"url={test_db_url}", "downgrade", "base"],
            cwd=str(backend_root),
            capture_output=True,
            text=True,
        )
        assert res_down.returncode == 0, f"Alembic downgrade failed: {res_down.stderr}\nOutput: {res_down.stdout}"

        conn = sqlite3.connect(test_db_path)
        tables_after_downgrade = [
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' AND name != 'alembic_version';"
            ).fetchall()
        ]
        conn.close()
        assert len(tables_after_downgrade) == 0, f"Tables still present after downgrade: {tables_after_downgrade}"


def test_billing_migration_refuses_downgrade_when_profiles_exist():
    with tempfile.TemporaryDirectory() as temp_dir:
        test_db_path = Path(temp_dir) / 'billing.db'
        test_db_url = f'sqlite+aiosqlite:///{test_db_path.as_posix()}'
        args = [sys.executable, '-m', 'alembic', '-x', f'url={test_db_url}']
        upgraded = subprocess.run(args + ['upgrade', 'add_buyer_billing_profile'], cwd=str(backend_root), capture_output=True, text=True)
        assert upgraded.returncode == 0, upgraded.stderr
        with closing(sqlite3.connect(test_db_path)) as db:
            with db:
                db.execute("INSERT INTO users (id, email, phone, name, hashed_password, role) VALUES ('buyer-test', 'b@example.test', '7000000000', 'Buyer', 'hash', 'BUYER')")
                db.execute("INSERT INTO buyer_billing_profiles (user_id, legal_name, address, state_name, state_code, pincode, updated_at) VALUES ('buyer-test', 'Buyer', 'Address', 'Kerala', '32', '682030', '2026-01-01')")
        downgraded = subprocess.run(args + ['downgrade', '-1'], cwd=str(backend_root), capture_output=True, text=True)
        assert downgraded.returncode != 0
        assert 'Cannot remove buyer billing profiles while records exist' in downgraded.stderr
        with closing(sqlite3.connect(test_db_path)) as db:
            assert db.execute('SELECT COUNT(*) FROM buyer_billing_profiles').fetchone()[0] == 1


def test_price_history_migration_refuses_data_loss():
    with tempfile.TemporaryDirectory() as temp_dir:
        test_db_path = Path(temp_dir) / 'price-history.db'
        test_db_url = f'sqlite+aiosqlite:///{test_db_path.as_posix()}'
        args = [sys.executable, '-m', 'alembic', '-x', f'url={test_db_url}']
        upgraded = subprocess.run(args + ['upgrade', 'add_product_price_history'], cwd=str(backend_root), capture_output=True, text=True)
        assert upgraded.returncode == 0, upgraded.stderr
        with closing(sqlite3.connect(test_db_path)) as db:
            with db:
                db.execute("INSERT INTO categories (id, title, subtitle, icon_name, image) VALUES ('c', 'C', 'Category', 'icon', '/test')")
                db.execute("INSERT INTO products (id, title, category, brand, price, unit, image, status) VALUES ('p', 'P', 'c', 'Test', 100, 'bag', '/test', 'approved')")
                db.execute("INSERT INTO product_price_history (id, product_id, price, observation, actor_id, observed_at) VALUES ('h', 'p', '100', 'initial', 'admin', '2026-01-01')")
        downgraded = subprocess.run(args + ['downgrade', '-1'], cwd=str(backend_root), capture_output=True, text=True)
        assert downgraded.returncode != 0
        assert 'Cannot remove recorded product price history' in downgraded.stderr
        with closing(sqlite3.connect(test_db_path)) as db:
            assert db.execute('SELECT COUNT(*) FROM product_price_history').fetchone()[0] == 1


def test_order_snapshot_migration_refuses_data_loss():
    with tempfile.TemporaryDirectory() as temp_dir:
        test_db_path = Path(temp_dir) / 'snapshot.db'
        test_db_url = f'sqlite+aiosqlite:///{test_db_path.as_posix()}'
        args = [sys.executable, '-m', 'alembic', '-x', f'url={test_db_url}']
        upgraded = subprocess.run(args + ['upgrade', 'add_order_tax_snapshot'], cwd=str(backend_root), capture_output=True, text=True)
        assert upgraded.returncode == 0, upgraded.stderr
        with closing(sqlite3.connect(test_db_path)) as db:
            with db:
                db.execute("INSERT INTO users (id, email, phone, name, hashed_password, role) VALUES ('b', 'b@example.test', '7000000000', 'Buyer', 'hash', 'BUYER')")
                db.execute("INSERT INTO merchants (id, name, owner_name, phone, address, pincode) VALUES ('m', 'Store', 'Owner', '7000000001', 'Address', '682030')")
                db.execute("INSERT INTO orders (id, user_id, merchant_id, items_total, grand_total, delivery_address, pincode) VALUES ('o', 'b', 'm', 100, 118, 'Site', '682030')")
                db.execute("INSERT INTO order_tax_snapshots (order_id, payload, created_at) VALUES ('o', '{}', '2026-01-01')")
        downgraded = subprocess.run(args + ['downgrade', '-1'], cwd=str(backend_root), capture_output=True, text=True)
        assert downgraded.returncode != 0
        assert 'Cannot remove saved order tax snapshots' in downgraded.stderr
        with closing(sqlite3.connect(test_db_path)) as db:
            assert db.execute('SELECT COUNT(*) FROM order_tax_snapshots').fetchone()[0] == 1


def test_credit_allocation_migration_refuses_data_loss():
    with tempfile.TemporaryDirectory() as temp_dir:
        test_db_path = Path(temp_dir) / 'test-credit.db'
        test_db_url = f'sqlite+aiosqlite:///{test_db_path.as_posix()}'
        args = [sys.executable, '-m', 'alembic', '-x', f'url={test_db_url}']
        upgraded = subprocess.run(args + ['upgrade', 'add_test_credit_allocations'], cwd=str(backend_root), capture_output=True, text=True)
        assert upgraded.returncode == 0, upgraded.stderr
        with closing(sqlite3.connect(test_db_path)) as db:
            with db:
                db.execute("INSERT INTO users (id, email, phone, name, hashed_password, role) VALUES ('b', 'b@example.test', '7000000000', 'Buyer', 'hash', 'BUYER')")
                db.execute("INSERT INTO merchants (id, name, owner_name, phone, address, pincode) VALUES ('m', 'Store', 'Owner', '7000000001', 'Address', '682030')")
                db.execute("INSERT INTO orders (id, user_id, merchant_id, items_total, grand_total, delivery_address, pincode) VALUES ('o', 'b', 'm', 100, 118, 'Site', '682030')")
                db.execute("INSERT INTO payment_refunds (id, order_id, request_key, payment_id, amount, status) VALUES ('r', 'o', 'key', 'pay', 11800, 'processed')")
                db.execute("INSERT INTO test_credit_allocations (refund_id, order_id, payload, actor_id, created_at) VALUES ('r', 'o', '{}', 'admin', '2026-01-01')")
        downgraded = subprocess.run(args + ['downgrade', '-1'], cwd=str(backend_root), capture_output=True, text=True)
        assert downgraded.returncode != 0
        assert 'Cannot remove recorded test credit allocations' in downgraded.stderr
        with closing(sqlite3.connect(test_db_path)) as db:
            assert db.execute('SELECT COUNT(*) FROM test_credit_allocations').fetchone()[0] == 1


def test_promotion_history_migration_refuses_data_loss():
    with tempfile.TemporaryDirectory() as temp_dir:
        test_db_path = Path(temp_dir) / 'promotion-history.db'
        test_db_url = f'sqlite+aiosqlite:///{test_db_path.as_posix()}'
        args = [sys.executable, '-m', 'alembic', '-x', f'url={test_db_url}']
        upgraded = subprocess.run(args + ['upgrade', 'add_promotion_history'], cwd=str(backend_root), capture_output=True, text=True)
        assert upgraded.returncode == 0, upgraded.stderr
        with closing(sqlite3.connect(test_db_path)) as db:
            with db:
                db.execute("INSERT INTO categories (id, title, subtitle, icon_name, image) VALUES ('c', 'C', 'Category', 'icon', '/test')")
                db.execute("INSERT INTO products (id, title, category, brand, price, unit, image, status) VALUES ('p', 'P', 'c', 'Test', 100, 'bag', '/test', 'approved')")
                db.execute("INSERT INTO promotion_history (id, deal_id, product_id, deal_rate, min_quantity, status, observation, actor_id, observed_at) VALUES ('h', 'd', 'p', '90', 1, 'approved', 'created', 'admin', '2026-01-01')")
        downgraded = subprocess.run(args + ['downgrade', '-1'], cwd=str(backend_root), capture_output=True, text=True)
        assert downgraded.returncode != 0
        assert 'Cannot remove recorded promotion history' in downgraded.stderr
        with closing(sqlite3.connect(test_db_path)) as db:
            assert db.execute('SELECT COUNT(*) FROM promotion_history').fetchone()[0] == 1


def test_inventory_constraints_reject_bad_rows_and_keep_existing_data():
    with tempfile.TemporaryDirectory() as temp_dir:
        path = Path(temp_dir) / 'inventory-constraints.db'
        url = f'sqlite+aiosqlite:///{path.as_posix()}'
        args = [sys.executable, '-m', 'alembic', '-x', f'url={url}']
        upgraded = subprocess.run(args + ['upgrade', 'add_inventory_constraints'], cwd=str(backend_root), capture_output=True, text=True)
        assert upgraded.returncode == 0, upgraded.stderr
        with closing(sqlite3.connect(path)) as db:
            with db:
                db.execute("INSERT INTO categories (id, title, subtitle, icon_name, image) VALUES ('c', 'C', 'Category', 'icon', '/test')")
                db.execute("INSERT INTO products (id, title, category, brand, price, unit, image, status, stock_qty) VALUES ('p', 'P', 'c', 'Test', 100, 'bag', '/test', 'approved', 5)")
            for column, value in (('stock_qty', -1), ('stock_qty', 1.5), ('moq', 10001), ('price', -1), ('weight_kg', 0)):
                with pytest.raises(sqlite3.IntegrityError):
                    db.execute(f'UPDATE products SET {column} = ? WHERE id = ?', (value, 'p'))
            with pytest.raises(sqlite3.IntegrityError):
                db.execute("INSERT INTO order_items (id, order_id, product_id, product_title, unit_price, quantity, unit, subtotal) VALUES ('i', 'o', 'p', 'P', 10, 0, 'bag', 0)")
            assert db.execute("SELECT stock_qty, price FROM products WHERE id='p'").fetchone() == (5, 100)
        downgraded = subprocess.run(args + ['downgrade', '-1'], cwd=str(backend_root), capture_output=True, text=True)
        assert downgraded.returncode == 0, downgraded.stderr
        with closing(sqlite3.connect(path)) as db:
            assert db.execute("SELECT stock_qty, price FROM products WHERE id='p'").fetchone() == (5, 100)


def test_inventory_constraints_report_existing_invalid_data_without_rewriting_it():
    with tempfile.TemporaryDirectory() as temp_dir:
        path = Path(temp_dir) / 'legacy-invalid.db'
        url = f'sqlite+aiosqlite:///{path.as_posix()}'
        args = [sys.executable, '-m', 'alembic', '-x', f'url={url}']
        upgraded = subprocess.run(args + ['upgrade', 'add_promotion_history'], cwd=str(backend_root), capture_output=True, text=True)
        assert upgraded.returncode == 0, upgraded.stderr
        with closing(sqlite3.connect(path)) as db:
            with db:
                db.execute("INSERT INTO categories (id, title, subtitle, icon_name, image) VALUES ('c', 'C', 'Category', 'icon', '/test')")
                db.execute("INSERT INTO products (id, title, category, brand, price, unit, image, status) VALUES ('p', 'P', 'c', 'Test', -5, 'bag', '/test', 'approved')")
        rejected = subprocess.run(args + ['upgrade', 'head'], cwd=str(backend_root), capture_output=True, text=True)
        assert rejected.returncode != 0 and '1 invalid products records' in rejected.stderr
        with closing(sqlite3.connect(path)) as db:
            assert db.execute("SELECT price FROM products WHERE id='p'").fetchone()[0] == -5
            assert db.execute('SELECT version_num FROM alembic_version').fetchone()[0] == 'add_promotion_history'
            with db:
                db.execute("UPDATE products SET price=100 WHERE id='p'")
                db.execute("INSERT INTO users (id, email, phone, name, hashed_password, role) VALUES ('b', 'b@example.test', '7000000000', 'Buyer', 'hash', 'BUYER')")
                db.execute("INSERT INTO merchants (id, name, owner_name, phone, address, pincode) VALUES ('m', 'Store', 'Owner', '7000000001', 'Address', '682030')")
                db.execute("INSERT INTO orders (id, user_id, merchant_id, items_total, grand_total, delivery_address, pincode) VALUES ('o', 'b', 'm', 100, 118, 'Site', '682030')")
                db.execute("INSERT INTO order_items (id, order_id, product_id, product_title, unit_price, quantity, unit, subtotal) VALUES ('i', 'o', 'p', 'P', 10, 0, 'bag', 0)")
        rejected_item = subprocess.run(args + ['upgrade', 'head'], cwd=str(backend_root), capture_output=True, text=True)
        assert rejected_item.returncode != 0 and '1 invalid order_items records' in rejected_item.stderr
        with closing(sqlite3.connect(path)) as db:
            assert db.execute("SELECT quantity FROM order_items WHERE id='i'").fetchone()[0] == 0
            assert db.execute('SELECT version_num FROM alembic_version').fetchone()[0] == 'add_promotion_history'


def test_buyer_notification_migration_downgrade_preserves_recorded_updates():
    with tempfile.TemporaryDirectory() as temp_dir:
        path = Path(temp_dir) / 'buyer-notifications.db'
        url = f'sqlite+aiosqlite:///{path.as_posix()}'
        args = [sys.executable, '-m', 'alembic', '-x', f'url={url}']
        upgraded = subprocess.run(args + ['upgrade', 'add_buyer_notifications'], cwd=str(backend_root), capture_output=True, text=True)
        assert upgraded.returncode == 0, upgraded.stderr
        with closing(sqlite3.connect(path)) as db:
            with db:
                db.execute("INSERT INTO users (id, email, phone, name, hashed_password, role) VALUES ('b', 'b@example.test', '7000000000', 'Buyer', 'hash', 'BUYER')")
                db.execute("INSERT INTO merchants (id, name, owner_name, phone, address, pincode) VALUES ('m', 'Store', 'Owner', '7000000001', 'Address', '682030')")
                db.execute("INSERT INTO orders (id, user_id, merchant_id, items_total, grand_total, delivery_address, pincode) VALUES ('o', 'b', 'm', 100, 118, 'Site', '682030')")
                db.execute("INSERT INTO buyer_notifications (id, user_id, order_id, event_type, created_at) VALUES ('n', 'b', 'o', 'confirmed', '2026-01-01')")
        downgraded = subprocess.run(args + ['downgrade', '-1'], cwd=str(backend_root), capture_output=True, text=True)
        assert downgraded.returncode != 0 and 'Cannot remove recorded buyer notifications' in downgraded.stderr
        with closing(sqlite3.connect(path)) as db:
            assert db.execute('SELECT id FROM buyer_notifications').fetchone()[0] == 'n'
            assert db.execute('SELECT version_num FROM alembic_version').fetchone()[0] == 'add_buyer_notifications'


def test_quote_validity_migration_preserves_legacy_and_blocks_data_loss():
    with tempfile.TemporaryDirectory() as temp_dir:
        path = Path(temp_dir) / 'quote-validity.db'
        url = f'sqlite+aiosqlite:///{path.as_posix()}'
        args = [sys.executable, '-m', 'alembic', '-x', f'url={url}']
        upgraded = subprocess.run(args + ['upgrade', 'add_buyer_notifications'], cwd=str(backend_root), capture_output=True, text=True)
        assert upgraded.returncode == 0, upgraded.stderr
        with closing(sqlite3.connect(path)) as db:
            with db:
                db.execute("INSERT INTO users (id, email, phone, name, hashed_password, role) VALUES ('b', 'b@example.test', '7000000000', 'Buyer', 'hash', 'BUYER')")
                db.execute("INSERT INTO merchants (id, name, owner_name, phone, address, pincode) VALUES ('m', 'Store', 'Owner', '7000000001', 'Address', '682030')")
                db.execute("INSERT INTO boq_quotes (id, user_id, project_name, delivery_pincode, site_address) VALUES ('q', 'b', 'Project', '682030', 'Site')")
                db.execute("INSERT INTO boq_bids (id, quote_id, merchant_id, amount_paise, created_at) VALUES ('bid', 'q', 'm', 100, '2026-01-01')")
        upgraded = subprocess.run(args + ['upgrade', 'add_boq_bid_validity'], cwd=str(backend_root), capture_output=True, text=True)
        assert upgraded.returncode == 0, upgraded.stderr
        with closing(sqlite3.connect(path)) as db:
            assert db.execute("SELECT valid_until FROM boq_bids WHERE id='bid'").fetchone()[0] is None
            with db:
                db.execute("UPDATE boq_bids SET valid_until='2026-12-01' WHERE id='bid'")
        downgraded = subprocess.run(args + ['downgrade', '-1'], cwd=str(backend_root), capture_output=True, text=True)
        assert downgraded.returncode != 0 and 'Cannot remove recorded bid validity dates' in downgraded.stderr
        with closing(sqlite3.connect(path)) as db:
            assert db.execute("SELECT valid_until FROM boq_bids WHERE id='bid'").fetchone()[0] == '2026-12-01'


def test_quote_details_migration_preserves_existing_records():
    with tempfile.TemporaryDirectory() as temp_dir:
        path = Path(temp_dir) / 'quote-details.db'
        url = f'sqlite+aiosqlite:///{path.as_posix()}'
        args = [sys.executable, '-m', 'alembic', '-x', f'url={url}']
        upgraded = subprocess.run(args + ['upgrade', 'add_boq_bid_validity'], cwd=str(backend_root), capture_output=True, text=True)
        assert upgraded.returncode == 0, upgraded.stderr
        with closing(sqlite3.connect(path)) as db:
            with db:
                db.execute("INSERT INTO users (id, email, phone, name, hashed_password, role) VALUES ('b', 'b@example.test', '7000000000', 'Buyer', 'hash', 'BUYER')")
                db.execute("INSERT INTO merchants (id, name, owner_name, phone, address, pincode) VALUES ('m', 'Store', 'Owner', '7000000001', 'Address', '682030')")
                db.execute("INSERT INTO boq_quotes (id, user_id, project_name, delivery_pincode, site_address) VALUES ('q', 'b', 'Project', '682030', 'Site')")
                db.execute("INSERT INTO boq_bids (id, quote_id, merchant_id, amount_paise, created_at) VALUES ('bid', 'q', 'm', 100, '2026-01-01')")
        upgraded = subprocess.run(args + ['upgrade', 'add_boq_bid_details'], cwd=str(backend_root), capture_output=True, text=True)
        assert upgraded.returncode == 0, upgraded.stderr
        with closing(sqlite3.connect(path)) as db:
            assert db.execute("SELECT detailed_terms FROM boq_bids WHERE id='bid'").fetchone()[0] is None
            with db:
                db.execute("UPDATE boq_bids SET detailed_terms=? WHERE id='bid'", ('{"items":[]}',))
        downgraded = subprocess.run(args + ['downgrade', '-1'], cwd=str(backend_root), capture_output=True, text=True)
        assert downgraded.returncode != 0 and 'Cannot remove recorded quote details' in downgraded.stderr
        with closing(sqlite3.connect(path)) as db:
            assert db.execute("SELECT detailed_terms FROM boq_bids WHERE id='bid'").fetchone()[0] == '{"items":[]}'


def test_stock_movement_migration_does_not_fabricate_history_or_drop_records():
    with tempfile.TemporaryDirectory() as temp_dir:
        path = Path(temp_dir) / 'stock-history.db'
        url = f'sqlite+aiosqlite:///{path.as_posix()}'
        args = [sys.executable, '-m', 'alembic', '-x', f'url={url}']
        upgraded = subprocess.run(args + ['upgrade', 'add_boq_bid_details'], cwd=str(backend_root), capture_output=True, text=True)
        assert upgraded.returncode == 0, upgraded.stderr
        with closing(sqlite3.connect(path)) as db:
            with db:
                db.execute("INSERT INTO categories (id, title, subtitle, icon_name, image) VALUES ('c', 'C', 'Category', 'icon', '/test')")
                db.execute("INSERT INTO products (id, title, category, brand, price, unit, image, status, stock_qty) VALUES ('p', 'P', 'c', 'Test', 100, 'bag', '/test', 'approved', 5)")
        upgraded = subprocess.run(args + ['upgrade', 'add_stock_movements'], cwd=str(backend_root), capture_output=True, text=True)
        assert upgraded.returncode == 0, upgraded.stderr
        with closing(sqlite3.connect(path)) as db:
            assert db.execute('SELECT count(*) FROM stock_movements').fetchone()[0] == 0
            assert db.execute("SELECT stock_qty FROM products WHERE id='p'").fetchone()[0] == 5
            with db:
                db.execute("INSERT INTO stock_movements (id, product_id, kind, unit, before_qty, after_qty, delta_qty, created_at) VALUES ('s', 'p', 'stock_count', 'bag', 5, 6, 1, '2026-01-01')")
        downgraded = subprocess.run(args + ['downgrade', '-1'], cwd=str(backend_root), capture_output=True, text=True)
        assert downgraded.returncode != 0 and 'Cannot remove recorded stock movements' in downgraded.stderr
        with closing(sqlite3.connect(path)) as db:
            assert db.execute("SELECT after_qty FROM stock_movements WHERE id='s'").fetchone()[0] == 6
