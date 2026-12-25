from sqlalchemy import (
    JSON, BigInteger, Boolean, CheckConstraint, Column, ForeignKey, Index, Integer, PrimaryKeyConstraint,
    String, Table, Text, UniqueConstraint, text,
)

from backend.app.db import metadata


web_credentials = Table(
    "web_credentials", metadata,
    Column("user_id", ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    Column("login", String(254), unique=True, nullable=False),
    Column("password_hash", Text, nullable=False),
)
web_sessions = Table(
    "web_sessions", metadata,
    Column("digest", String(64), primary_key=True),
    Column("user_id", ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
    Column("csrf_digest", String(64), nullable=False),
    Column("expires_at", BigInteger, nullable=False, index=True),
    Column("revoked_at", BigInteger),
)
agent_grants = Table(
    "agent_grants", metadata,
    Column("digest", String(64), primary_key=True),
    Column("session_digest", ForeignKey("web_sessions.digest", ondelete="CASCADE"), nullable=False, index=True),
    Column("expires_at", BigInteger, nullable=False, index=True),
)
order_constraints = Table(
    "order_constraints", metadata,
    Column("user_id", ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    Column("rules", JSON, nullable=False),
)
conversations = Table(
    "conversations", metadata,
    Column("id", String(32), primary_key=True),
    Column("user_id", ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True),
    Column("pending", JSON(none_as_null=True)),
    Column("shown", JSON, nullable=False),
)
turns = Table(
    "turns", metadata,
    Column("id", String(32), primary_key=True),
    Column("conversation_id", ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False),
    Column("client_id", String(128), nullable=False),
    Column("request_digest", String(64), nullable=False),
    Column("session_digest", ForeignKey("web_sessions.digest", ondelete="CASCADE"), nullable=False, index=True),
    Column("state", String(12), nullable=False),
    Column("lease_until", BigInteger, nullable=False),
    Column("event_seq", Integer, nullable=False),
    UniqueConstraint("conversation_id", "client_id", name="uq_turn_client_id"),
    CheckConstraint("state IN ('running', 'done', 'failed')", name="ck_turn_state"),
)
running = text("state = 'running'")
Index("uq_running_turn", turns.c.conversation_id, unique=True, sqlite_where=running, postgresql_where=running)
turn_events = Table(
    "turn_events", metadata,
    Column("turn_id", ForeignKey("turns.id", ondelete="CASCADE"), nullable=False),
    Column("sequence", Integer, nullable=False),
    Column("kind", String(24), nullable=False),
    Column("payload", JSON, nullable=False),
    PrimaryKeyConstraint("turn_id", "sequence"),
)
inference_accounts = Table(
    "inference_accounts", metadata,
    Column("id", String(40), primary_key=True),
    Column("mode", String(12), nullable=False),
    Column("model", String(100), nullable=False),
    Column("rate_version", String(80), nullable=False),
    Column("input_micro_per_million", BigInteger, nullable=False),
    Column("output_micro_per_million", BigInteger, nullable=False),
    Column("extra_micro", BigInteger, nullable=False),
    Column("lifetime_limit_micro", BigInteger, nullable=False),
    Column("screening_limit_micro", BigInteger, nullable=False),
    Column("verified_until", BigInteger, nullable=False),
    Column("no_overage", Boolean, nullable=False),
    Column("enabled", Boolean, nullable=False),
    CheckConstraint("mode IN ('test', 'live')", name="ck_inference_mode"),
    CheckConstraint(
        "input_micro_per_million >= 0 AND output_micro_per_million >= 0 AND extra_micro >= 0 "
        "AND lifetime_limit_micro >= 0 AND screening_limit_micro BETWEEN 0 AND lifetime_limit_micro",
        name="ck_inference_rates",
    ),
)
inference_reservations = Table(
    "inference_reservations", metadata,
    Column("attempt_id", String(32), primary_key=True),
    Column("account_id", ForeignKey("inference_accounts.id"), nullable=False),
    Column("user_id", ForeignKey("users.id"), nullable=False),
    Column("rate_version", String(80), nullable=False),
    Column("purpose", String(16)),
    Column("bucket", String(12), nullable=False),
    Column("created_at", BigInteger, nullable=False),
    Column("input_cap", Integer, nullable=False),
    Column("output_cap", Integer, nullable=False),
    Column("input_rate", BigInteger, nullable=False),
    Column("output_rate", BigInteger, nullable=False),
    Column("extra_micro", BigInteger, nullable=False),
    Column("held_micro", BigInteger, nullable=False),
    Column("settled_micro", BigInteger),
    Column("input_used", Integer),
    Column("output_used", Integer),
    CheckConstraint("bucket IN ('normal', 'screening')", name="ck_inference_bucket"),
    CheckConstraint("held_micro >= 0 AND (settled_micro IS NULL OR settled_micro >= 0)", name="ck_reservation_cost"),
    Index("ix_reservation_account_user_day", "account_id", "user_id", "created_at"),
)

group_lists = Table(
    "group_lists", metadata,
    Column("host", ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    Column("digest", String(64), nullable=False, unique=True),
    Column("cart_id", ForeignKey("carts.id", ondelete="CASCADE"), nullable=False),
    Column("restaurant_id", ForeignKey("restaurants.id"), nullable=False),
    Column("expires_at", BigInteger, nullable=False),
    Column("choices", JSON, nullable=False),
)
