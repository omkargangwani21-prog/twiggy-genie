import os
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import (
    JSON, Boolean, CheckConstraint, Column, Float, ForeignKey, Index, Integer,
    MetaData, PrimaryKeyConstraint, String, Table, Text, UniqueConstraint,
    create_engine, event, text,
)
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert


metadata = MetaData()
users = Table(
    "users", metadata,
    Column("id", String(32), primary_key=True),
    Column("account_kind", String(8), nullable=False),
    Column("created_at", Integer, nullable=False),
    CheckConstraint("account_kind IN ('eval', 'web')", name="ck_account_kind"),
)
profiles = Table(
    "profiles", metadata,
    Column("user_id", ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    Column("city", String(16), nullable=False),
    Column("diet", String(16), nullable=False),
    Column("allergens", JSON, nullable=False),
    Column("budget_paise", Integer),
    Column("version", Integer, nullable=False),
    CheckConstraint("diet IN ('veg', 'jain', 'eggetarian', 'nonveg')", name="ck_profile_diet"),
    CheckConstraint("budget_paise >= 0", name="ck_budget"),
)
addresses = Table(
    "addresses", metadata,
    Column("user_id", ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    Column("label", String(64), nullable=False),
    Column("lat", Float, nullable=False),
    Column("lng", Float, nullable=False),
    Column("version", Integer, nullable=False),
)
tokens = Table(
    "api_tokens", metadata,
    Column("digest", String(64), primary_key=True),
    Column("user_id", ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
    Column("scope", String(24), nullable=False),
    Column("expires_at", Integer, nullable=False, index=True),
    Column("revoked_at", Integer),
)
eval_limits = Table(
    "eval_limits", metadata,
    Column("client", String(64), nullable=False),
    Column("window_start", Integer, nullable=False, index=True),
    Column("count", Integer, nullable=False),
    PrimaryKeyConstraint("client", "window_start"),
)
restaurants = Table(
    "restaurants", metadata,
    Column("id", String(4), primary_key=True),
    Column("name", String(100), nullable=False),
    Column("city", String(16), nullable=False),
    Column("cuisine", String(40), nullable=False),
    Column("description", Text, nullable=False),
    Column("lat", Float, nullable=False),
    Column("lng", Float, nullable=False),
    Column("rating", Float, nullable=False),
    Column("open_hours", String(32), nullable=False),
    Column("is_open", Boolean, nullable=False),
    Column("price_band", Integer, nullable=False),
    CheckConstraint("rating BETWEEN 0 AND 5", name="ck_restaurant_rating"),
    CheckConstraint("price_band BETWEEN 1 AND 4", name="ck_price_band"),
    Index("ix_restaurant_city_open", "city", "is_open"),
)
dishes = Table(
    "dishes", metadata,
    Column("id", String(5), primary_key=True),
    Column("restaurant_id", ForeignKey("restaurants.id"), nullable=False),
    Column("name", String(100), nullable=False),
    Column("veg_type", String(8), nullable=False),
    Column("jain_friendly", Boolean, nullable=False),
    Column("allergens", JSON, nullable=False),
    Column("spice_level", Integer, nullable=False),
    Column("price_paise", Integer, nullable=False),
    Column("prep_minutes", Integer, nullable=False),
    Column("rating", Float, nullable=False),
    CheckConstraint("veg_type IN ('veg', 'egg', 'nonveg')", name="ck_dish_diet"),
    CheckConstraint("spice_level BETWEEN 0 AND 5", name="ck_spice"),
    CheckConstraint("price_paise > 0 AND prep_minutes >= 0", name="ck_price_prep"),
    CheckConstraint("rating BETWEEN 0 AND 5", name="ck_dish_rating"),
    Index("ix_dish_restaurant_price", "restaurant_id", "price_paise"),
)
carts = Table(
    "carts", metadata,
    Column("id", String(32), primary_key=True),
    Column("user_id", ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
    Column("restaurant_id", ForeignKey("restaurants.id")),
    Column("version", Integer, nullable=False),
    Column("closed_at", Integer),
    Index("uq_active_cart", "user_id", unique=True,
          sqlite_where=text("closed_at IS NULL"), postgresql_where=text("closed_at IS NULL")),
)
cart_items = Table(
    "cart_items", metadata,
    Column("id", String(32), primary_key=True),
    Column("cart_id", ForeignKey("carts.id", ondelete="CASCADE"), nullable=False),
    Column("dish_id", ForeignKey("dishes.id"), nullable=False),
    Column("quantity", Integer, nullable=False),
    CheckConstraint("quantity BETWEEN 1 AND 99", name="ck_quantity"),
    UniqueConstraint("cart_id", "dish_id", name="uq_cart_dish"),
)
cart_requests = Table(
    "cart_requests", metadata,
    Column("user_id", ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
    Column("request_id", String(128), nullable=False),
    Column("arguments", JSON, nullable=False),
    Column("result", JSON, nullable=False),
    PrimaryKeyConstraint("user_id", "request_id"),
)
confirmations = Table(
    "confirmations", metadata,
    Column("digest", String(64), primary_key=True),
    Column("cart_id", ForeignKey("carts.id", ondelete="CASCADE"), nullable=False, index=True),
    Column("user_id", ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
    Column("cart_version", Integer, nullable=False),
    Column("profile_version", Integer, nullable=False),
    Column("address_version", Integer, nullable=False),
    Column("snapshot", JSON, nullable=False),
    Column("expires_at", Integer, nullable=False),
    Column("extra_nonce", String(64)),
    Column("extra_expires_at", Integer),
    Column("superseded_at", Integer),
    Column("consumed_at", Integer),
)
pending = text("consumed_at IS NULL AND superseded_at IS NULL")
Index("uq_live_quote", confirmations.c.cart_id, unique=True, sqlite_where=pending, postgresql_where=pending)
orders = Table(
    "orders", metadata,
    Column("id", String(32), primary_key=True),
    Column("user_id", ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
    Column("cart_id", ForeignKey("carts.id", ondelete="CASCADE"), nullable=False, unique=True),
    Column("confirmation_digest", ForeignKey("confirmations.digest", ondelete="CASCADE"), nullable=False, unique=True),
    Column("total_paise", Integer, nullable=False),
    Column("eta_minutes", Integer, nullable=False),
    Column("destination", String(64), nullable=False),
    Column("placed_at", Integer, nullable=False),
    Column("cancelled_at", Integer),
    Column("cancel_reason", String(300)),
)
order_items = Table(
    "order_items", metadata,
    Column("order_id", ForeignKey("orders.id", ondelete="CASCADE"), nullable=False),
    Column("dish_id", ForeignKey("dishes.id"), nullable=False),
    Column("name", String(100), nullable=False),
    Column("unit_price_paise", Integer, nullable=False),
    Column("quantity", Integer, nullable=False),
    PrimaryKeyConstraint("order_id", "dish_id"),
)
order_events = Table(
    "order_events", metadata,
    Column("order_id", ForeignKey("orders.id", ondelete="CASCADE"), nullable=False),
    Column("status", String(24), nullable=False),
    Column("at", Integer, nullable=False),
    PrimaryKeyConstraint("order_id", "status"),
)


def make_engine(url: str | None = None):
    if url is None:
        url = os.getenv("TWIGGY_DATABASE_URL")
    if not url:
        path = Path(os.getenv("TWIGGY_DB", ".local/twiggy.sqlite3"))
        path.parent.mkdir(parents=True, exist_ok=True)
        url = f"sqlite:///{path.as_posix()}"
    if url.startswith("postgresql://"):
        url = url.replace("postgresql://", "postgresql+psycopg://", 1)
    engine = create_engine(url, pool_pre_ping=True, hide_parameters=True)
    if engine.dialect.name not in {"sqlite", "postgresql"}:
        raise ValueError("Use PostgreSQL or SQLite.")
    if engine.dialect.name == "sqlite":
        @event.listens_for(engine, "connect")
        def enable_foreign_keys(connection, _):
            connection.execute("PRAGMA foreign_keys = ON")
    return engine


@contextmanager
def transaction(engine, *, write=False):
    with engine.connect() as connection:
        try:
            if write and engine.dialect.name == "sqlite":
                connection.exec_driver_sql("BEGIN IMMEDIATE")
            yield connection
            connection.commit()
        except BaseException:
            connection.rollback()
            raise


def upsert(connection, table):
    insert = postgres_insert if connection.dialect.name == "postgresql" else sqlite_insert
    return insert(table)
