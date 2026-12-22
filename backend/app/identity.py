import hashlib
import secrets
import time
from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import delete, exists, func, select

from backend.app.contract import EvalProfile, to_paise
from backend.app.db import addresses, carts, eval_limits, profiles, restaurants, tokens, transaction, upsert, users
from backend.app.web_tables import agent_grants, web_sessions


TOKEN_LIFETIME = 24 * 60 * 60
ISSUE_WINDOW = 60
ISSUE_LIMIT = 120
SCOPE = "simulated-commerce"


class EvalRateLimit(Exception):
    pass


class CatalogUnavailable(Exception):
    pass


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def timestamp(value: int) -> str:
    return datetime.fromtimestamp(value, UTC).isoformat().replace("+00:00", "Z")


def issue_eval_token(engine, profile: EvalProfile, client: str, now: int) -> str:
    user_id = uuid4().hex
    raw = secrets.token_urlsafe(32)
    window = now - now % ISSUE_WINDOW
    with transaction(engine, write=True) as connection:
        counter = upsert(connection, eval_limits).values(client=digest(client), window_start=window, count=1)
        count = connection.scalar(counter.on_conflict_do_update(
            index_elements=[eval_limits.c.client, eval_limits.c.window_start],
            set_={"count": eval_limits.c.count + 1},
            where=eval_limits.c.count < ISSUE_LIMIT,
        ).returning(eval_limits.c.count))
        if count is None:
            raise EvalRateLimit

        city = connection.execute(select(func.avg(restaurants.c.lat), func.avg(restaurants.c.lng))
                                  .where(restaurants.c.city == profile.city)).one()
        if city[0] is None:
            raise CatalogUnavailable
        connection.execute(users.insert().values(id=user_id, account_kind="eval", created_at=now))
        connection.execute(profiles.insert().values(
            user_id=user_id, city=profile.city, diet=profile.diet, allergens=profile.allergens,
            budget_paise=to_paise(profile.budget), version=0,
        ))
        connection.execute(addresses.insert().values(
            user_id=user_id, lat=city[0], lng=city[1], label=f"{profile.city} simulated destination", version=0,
        ))
        connection.execute(carts.insert().values(id=uuid4().hex, user_id=user_id, version=0))
        connection.execute(tokens.insert().values(
            digest=digest(raw), scope=SCOPE, user_id=user_id, expires_at=now + TOKEN_LIFETIME,
        ))
    return raw


def resolve_mcp_user(engine, raw: str, now: int) -> str | None:
    with engine.connect() as connection:
        key = digest(raw)
        owner = connection.scalar(select(tokens.c.user_id).where(
            tokens.c.digest == key, tokens.c.scope == SCOPE,
            tokens.c.expires_at > now, tokens.c.revoked_at.is_(None),
        ))
        if owner is not None:
            return owner
        return connection.scalar(select(web_sessions.c.user_id).join(
            agent_grants, agent_grants.c.session_digest == web_sessions.c.digest,
        ).where(agent_grants.c.digest == key, agent_grants.c.expires_at > now,
                web_sessions.c.expires_at > now, web_sessions.c.revoked_at.is_(None)))


def prune_expired_evaluators(engine, now: int | None = None) -> int:
    now = int(time.time()) if now is None else now
    with transaction(engine, write=True) as connection:
        user_has_active_token = exists(select(tokens.c.digest).where(
            tokens.c.user_id == users.c.id, tokens.c.expires_at > now, tokens.c.revoked_at.is_(None),
        ))
        deleted = connection.execute(delete(users).where(
            users.c.account_kind == "eval", ~user_has_active_token,
        ))
        connection.execute(delete(eval_limits).where(eval_limits.c.window_start < now - ISSUE_WINDOW))
    return deleted.rowcount
