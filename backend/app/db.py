"""SQLite database connection, schema initialization, and idempotent seeding."""

from __future__ import annotations

import json
import os
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(REPO_ROOT / "backend" / ".env")
load_dotenv(REPO_ROOT / ".env")

DEFAULT_DB_PATH = REPO_ROOT / "backend" / "twiggy_genie.db"
DEFAULT_DATA_DIR = REPO_ROOT / "data"

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    email TEXT UNIQUE NOT NULL,
    name TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    diet TEXT NOT NULL DEFAULT 'veg'
        CHECK (diet IN ('veg', 'jain', 'eggetarian', 'nonveg')),
    allergens_json TEXT NOT NULL DEFAULT '[]',
    city TEXT NOT NULL,
    address TEXT NOT NULL,
    lat REAL NOT NULL,
    lng REAL NOT NULL,
    budget INTEGER,
    is_eval INTEGER NOT NULL DEFAULT 0 CHECK (is_eval IN (0, 1)),
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS auth_tokens (
    token_hash TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    revoked INTEGER NOT NULL DEFAULT 0 CHECK (revoked IN (0, 1))
);
CREATE INDEX IF NOT EXISTS idx_auth_tokens_user_id ON auth_tokens(user_id);

CREATE TABLE IF NOT EXISTS restaurants (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    city TEXT NOT NULL,
    cuisine TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    lat REAL NOT NULL,
    lng REAL NOT NULL,
    rating REAL NOT NULL,
    open_hours TEXT NOT NULL,
    is_open INTEGER NOT NULL CHECK (is_open IN (0, 1)),
    price_band INTEGER NOT NULL CHECK (price_band BETWEEN 1 AND 3)
);
CREATE INDEX IF NOT EXISTS idx_restaurants_city ON restaurants(city);
CREATE INDEX IF NOT EXISTS idx_restaurants_city_open ON restaurants(city, is_open);
CREATE INDEX IF NOT EXISTS idx_restaurants_cuisine ON restaurants(cuisine);

CREATE TABLE IF NOT EXISTS dishes (
    id TEXT PRIMARY KEY,
    restaurant_id TEXT NOT NULL REFERENCES restaurants(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    veg_type TEXT NOT NULL CHECK (veg_type IN ('veg', 'egg', 'nonveg')),
    jain_friendly INTEGER NOT NULL CHECK (jain_friendly IN (0, 1)),
    spice_level INTEGER NOT NULL CHECK (spice_level BETWEEN 0 AND 5),
    allergens_json TEXT NOT NULL DEFAULT '[]',
    price INTEGER NOT NULL CHECK (price > 0),
    prep_minutes INTEGER NOT NULL CHECK (prep_minutes > 0),
    rating REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_dishes_restaurant_id ON dishes(restaurant_id);
CREATE INDEX IF NOT EXISTS idx_dishes_veg_type ON dishes(veg_type);
CREATE INDEX IF NOT EXISTS idx_dishes_jain ON dishes(jain_friendly);
CREATE INDEX IF NOT EXISTS idx_dishes_price ON dishes(price);

CREATE TABLE IF NOT EXISTS cart_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    dish_id TEXT NOT NULL REFERENCES dishes(id) ON DELETE RESTRICT,
    restaurant_id TEXT NOT NULL REFERENCES restaurants(id) ON DELETE RESTRICT,
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    added_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (user_id, dish_id)
);
CREATE INDEX IF NOT EXISTS idx_cart_items_user_id ON cart_items(user_id);

CREATE TABLE IF NOT EXISTS order_confirmations (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    cart_snapshot_json TEXT NOT NULL,
    cart_hash TEXT NOT NULL,
    total_amount INTEGER NOT NULL CHECK (total_amount >= 0),
    requires_reconfirm INTEGER NOT NULL DEFAULT 0 CHECK (requires_reconfirm IN (0, 1)),
    reconfirmed INTEGER NOT NULL DEFAULT 0 CHECK (reconfirmed IN (0, 1)),
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'confirmed', 'consumed', 'expired', 'cancelled')),
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_order_confirmations_user_status
    ON order_confirmations(user_id, status);

CREATE TABLE IF NOT EXISTS orders (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    restaurant_id TEXT NOT NULL REFERENCES restaurants(id) ON DELETE RESTRICT,
    confirmation_id TEXT UNIQUE REFERENCES order_confirmations(id),
    status TEXT NOT NULL DEFAULT 'PLACED'
        CHECK (status IN ('PLACED', 'ACCEPTED', 'PREPARING', 'OUT_FOR_DELIVERY', 'DELIVERED', 'CANCELLED')),
    subtotal INTEGER NOT NULL CHECK (subtotal >= 0),
    delivery_fee INTEGER NOT NULL DEFAULT 0 CHECK (delivery_fee >= 0),
    total_amount INTEGER NOT NULL CHECK (total_amount >= 0),
    delivery_address TEXT NOT NULL,
    delivery_lat REAL NOT NULL,
    delivery_lng REAL NOT NULL,
    estimated_minutes INTEGER NOT NULL CHECK (estimated_minutes > 0),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_orders_user_created ON orders(user_id, created_at DESC);

CREATE TABLE IF NOT EXISTS order_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id TEXT NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    dish_id TEXT NOT NULL REFERENCES dishes(id) ON DELETE RESTRICT,
    dish_name TEXT NOT NULL,
    veg_type TEXT NOT NULL CHECK (veg_type IN ('veg', 'egg', 'nonveg')),
    unit_price INTEGER NOT NULL CHECK (unit_price > 0),
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    line_total INTEGER NOT NULL CHECK (line_total > 0)
);
CREATE INDEX IF NOT EXISTS idx_order_items_order_id ON order_items(order_id);

CREATE TABLE IF NOT EXISTS chat_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    session_id TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('user', 'assistant', 'tool')),
    content TEXT NOT NULL DEFAULT '',
    tool_calls_json TEXT,
    tool_call_id TEXT,
    tool_name TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_chat_messages_user_session
    ON chat_messages(user_id, session_id, id);
"""


def _resolve_path(env_var: str, default: Path) -> Path:
    raw = os.getenv(env_var)
    if not raw:
        return default
    p = Path(raw)
    return p if p.is_absolute() else (REPO_ROOT / p)


def get_db_path() -> Path:
    return _resolve_path("DB_PATH", DEFAULT_DB_PATH)


def get_data_dir() -> Path:
    return _resolve_path("DATA_DIR", DEFAULT_DATA_DIR)


def connect(db_path: Path | str | None = None) -> sqlite3.Connection:
    """Open a SQLite connection configured with foreign keys and WAL mode."""
    target = Path(db_path) if db_path is not None else get_db_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(target), timeout=15.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA busy_timeout = 5000;")
    return conn


@contextmanager
def get_db(db_path: Path | str | None = None) -> Iterator[sqlite3.Connection]:
    """Context manager yielding a transactional SQLite connection."""
    conn = connect(db_path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _migrate_orders_status_if_needed(conn: sqlite3.Connection) -> None:
    """Upgrade Phase 1 lowercase orders.status CHECK constraint to lifecycle states."""
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='orders'"
    ).fetchone()
    if row is None or not row["sql"]:
        return
    if "'PLACED'" in row["sql"]:
        return
    # Recreate orders table with updated CHECK constraint (preserve any existing rows).
    conn.execute("PRAGMA foreign_keys = OFF;")
    try:
        conn.executescript(
            """
            CREATE TABLE orders_new (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                restaurant_id TEXT NOT NULL REFERENCES restaurants(id) ON DELETE RESTRICT,
                confirmation_id TEXT UNIQUE REFERENCES order_confirmations(id),
                status TEXT NOT NULL DEFAULT 'PLACED'
                    CHECK (status IN ('PLACED', 'ACCEPTED', 'PREPARING', 'OUT_FOR_DELIVERY', 'DELIVERED', 'CANCELLED')),
                subtotal INTEGER NOT NULL CHECK (subtotal >= 0),
                delivery_fee INTEGER NOT NULL DEFAULT 0 CHECK (delivery_fee >= 0),
                total_amount INTEGER NOT NULL CHECK (total_amount >= 0),
                delivery_address TEXT NOT NULL,
                delivery_lat REAL NOT NULL,
                delivery_lng REAL NOT NULL,
                estimated_minutes INTEGER NOT NULL CHECK (estimated_minutes > 0),
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            INSERT INTO orders_new (
                id, user_id, restaurant_id, confirmation_id, status,
                subtotal, delivery_fee, total_amount,
                delivery_address, delivery_lat, delivery_lng,
                estimated_minutes, created_at, updated_at
            )
            SELECT
                id, user_id, restaurant_id, confirmation_id,
                CASE LOWER(status)
                    WHEN 'confirmed' THEN 'PLACED'
                    WHEN 'preparing' THEN 'PREPARING'
                    WHEN 'out_for_delivery' THEN 'OUT_FOR_DELIVERY'
                    WHEN 'delivered' THEN 'DELIVERED'
                    WHEN 'cancelled' THEN 'CANCELLED'
                    ELSE 'PLACED'
                END,
                subtotal, delivery_fee, total_amount,
                delivery_address, delivery_lat, delivery_lng,
                estimated_minutes, created_at, updated_at
            FROM orders;
            DROP TABLE orders;
            ALTER TABLE orders_new RENAME TO orders;
            CREATE INDEX IF NOT EXISTS idx_orders_user_created
                ON orders(user_id, created_at DESC);
            """
        )
    finally:
        conn.execute("PRAGMA foreign_keys = ON;")


def init_db(db_path: Path | str | None = None) -> None:
    """Create all database tables and indexes if they do not already exist."""
    with get_db(db_path) as conn:
        conn.executescript(SCHEMA_SQL)
        _migrate_orders_status_if_needed(conn)


def seed_db(
    db_path: Path | str | None = None,
    data_dir: Path | str | None = None,
) -> dict[str, int]:
    """Idempotently load restaurants.json and dishes.json preserving exact IDs.

    Uses UPSERT keyed on the dataset's exact primary key (``R001``–``R120`` for
    restaurants and ``D0001``–``D3000`` for dishes) so re-running never creates
    duplicates or breaks foreign-key references from cart/order rows.
    """
    init_db(db_path)
    src_dir = Path(data_dir) if data_dir is not None else get_data_dir()
    restaurants_file = src_dir / "restaurants.json"
    dishes_file = src_dir / "dishes.json"

    with restaurants_file.open("r", encoding="utf-8") as fh:
        restaurants = json.load(fh)
    with dishes_file.open("r", encoding="utf-8") as fh:
        dishes = json.load(fh)

    restaurant_rows = [
        (
            r["id"],
            r["name"],
            r["city"],
            r["cuisine"],
            r.get("description", ""),
            float(r["lat"]),
            float(r["lng"]),
            float(r["rating"]),
            r["open_hours"],
            1 if r["is_open"] else 0,
            int(r["price_band"]),
        )
        for r in restaurants
    ]

    dish_rows = [
        (
            d["id"],
            d["restaurant_id"],
            d["name"],
            d["veg_type"],
            1 if d["jain_friendly"] else 0,
            int(d["spice_level"]),
            json.dumps(
                sorted({a.strip().lower() for a in d.get("allergens", []) if a.strip()}),
                separators=(",", ":"),
            ),
            int(d["price"]),
            int(d["prep_minutes"]),
            float(d["rating"]),
        )
        for d in dishes
    ]

    with get_db(db_path) as conn:
        conn.executemany(
            """
            INSERT INTO restaurants (
                id, name, city, cuisine, description,
                lat, lng, rating, open_hours, is_open, price_band
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                name = excluded.name,
                city = excluded.city,
                cuisine = excluded.cuisine,
                description = excluded.description,
                lat = excluded.lat,
                lng = excluded.lng,
                rating = excluded.rating,
                open_hours = excluded.open_hours,
                is_open = excluded.is_open,
                price_band = excluded.price_band
            """,
            restaurant_rows,
        )

        conn.executemany(
            """
            INSERT INTO dishes (
                id, restaurant_id, name, veg_type, jain_friendly,
                spice_level, allergens_json, price, prep_minutes, rating
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                restaurant_id = excluded.restaurant_id,
                name = excluded.name,
                veg_type = excluded.veg_type,
                jain_friendly = excluded.jain_friendly,
                spice_level = excluded.spice_level,
                allergens_json = excluded.allergens_json,
                price = excluded.price,
                prep_minutes = excluded.prep_minutes,
                rating = excluded.rating
            """,
            dish_rows,
        )

        r_count = conn.execute("SELECT COUNT(*) FROM restaurants").fetchone()[0]
        d_count = conn.execute("SELECT COUNT(*) FROM dishes").fetchone()[0]

    return {"restaurants": r_count, "dishes": d_count}


if __name__ == "__main__":
    counts = seed_db()
    print(f"Database seeded at: {get_db_path()}")
    print(f"restaurants: {counts['restaurants']}")
    print(f"dishes:      {counts['dishes']}")
