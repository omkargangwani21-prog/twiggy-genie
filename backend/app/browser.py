import hmac
import os
import secrets
from dataclasses import dataclass
from typing import Annotated
from uuid import uuid4

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import HTTPException, Request, Response
from pydantic import Field, SecretStr, field_validator
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from backend.app.contract import EvalProfile, StrictModel, to_paise
from backend.app.db import addresses, carts, eval_limits, profiles, restaurants, tokens, transaction, upsert, users
from backend.app.identity import ISSUE_WINDOW, SCOPE, digest, timestamp
from backend.app.web_tables import agent_grants, web_credentials, web_sessions


SESSION_COOKIE = "__Host-twiggy_session"
CSRF_COOKIE = "__Host-twiggy_csrf"
SESSION_LIFETIME = 8 * 60 * 60
PERSONAL_TOKEN_LIFETIME = 24 * 60 * 60
AGENT_GRANT_LIFETIME = 120
hasher = PasswordHasher(memory_cost=19_456, time_cost=2, parallelism=1)
dummy_hash = hasher.hash(secrets.token_urlsafe(24))


class Login(StrictModel):
    email: Annotated[str, Field(min_length=3, max_length=254, pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$")]
    password: Annotated[SecretStr, Field(min_length=1, max_length=128)]


class Signup(Login):
    password: Annotated[SecretStr, Field(min_length=8, max_length=128)]
    profile: EvalProfile

    @field_validator("password")
    @classmethod
    def no_outer_spaces(cls, value):
        raw = value.get_secret_value()
        if raw != raw.strip():
            raise ValueError("Remove leading or trailing whitespace.")
        return value


@dataclass(frozen=True)
class BrowserSession:
    owner: str
    key: str
    csrf_digest: str
    expires_at: int


def browser_origin(request: Request):
    origins = request.headers.getlist("origin")
    permitted = os.getenv("TWIGGY_WEB_ORIGINS", "https://localhost:8000,https://127.0.0.1:8000").split(",")
    if origins and (len(origins) != 1 or origins[0] not in {value.strip() for value in permitted}):
        raise HTTPException(403, "Origin is not allowed.")


def browser_session(request: Request, *, write=False):
    service = request.app.state.commerce
    raw = request.cookies.get(SESSION_COOKIE, "")
    session = session_by_digest(service.engine, digest(raw), service.now()) if 1 <= len(raw) <= 128 else None
    if session is None:
        raise HTTPException(401, "Sign in to continue.")
    if write:
        browser_origin(request)
        headers = request.headers.getlist("x-csrf-token")
        if len(headers) != 1 or not 1 <= len(headers[0]) <= 128 or not hmac.compare_digest(
            digest(headers[0]), session.csrf_digest,
        ):
            raise HTTPException(403, "A valid CSRF token is required.")
    return session


def session_by_digest(engine, key, now):
    with engine.connect() as connection:
        row = connection.execute(select(web_sessions).where(
            web_sessions.c.digest == key, web_sessions.c.revoked_at.is_(None), web_sessions.c.expires_at > now,
        )).mappings().one_or_none()
    if row is None:
        return None
    return BrowserSession(row["user_id"], key, row["csrf_digest"], row["expires_at"])


def set_cookies(response: Response, raw, csrf):
    response.headers["Cache-Control"] = "no-store"
    for name, value, http_only in ((SESSION_COOKIE, raw, True), (CSRF_COOKIE, csrf, False)):
        response.set_cookie(name, value, max_age=SESSION_LIFETIME, httponly=http_only, secure=True, samesite="strict")


def revoke_session(engine, session, now):
    with transaction(engine, write=True) as connection:
        connection.execute(web_sessions.update().where(
            web_sessions.c.digest == session.key, web_sessions.c.revoked_at.is_(None),
        ).values(revoked_at=now))


def limit_browser_requests(engine, client, now, limit):
    window = now - now % ISSUE_WINDOW
    with transaction(engine, write=True) as connection:
        statement = upsert(connection, eval_limits).values(client=digest(client), window_start=window, count=1)
        count = connection.scalar(statement.on_conflict_do_update(
            index_elements=[eval_limits.c.client, eval_limits.c.window_start], set_={"count": eval_limits.c.count + 1},
            where=eval_limits.c.count < limit,
        ).returning(eval_limits.c.count))
    if count is None:
        raise HTTPException(429, "Too many authentication attempts.", headers={"Retry-After": str(ISSUE_WINDOW)})


def city_destination(connection, city):
    lat, lng = connection.execute(select(func.avg(restaurants.c.lat), func.avg(restaurants.c.lng))
                                  .where(restaurants.c.city == city)).one()
    if lat is None:
        raise HTTPException(503, "The catalogue is unavailable.")
    return {"lat": lat, "lng": lng, "label": f"{city} simulated destination"}


def _new_session(connection, owner, previous, now):
    if previous and len(previous) <= 128:
        connection.execute(web_sessions.update().where(
            web_sessions.c.digest == digest(previous), web_sessions.c.revoked_at.is_(None),
        ).values(revoked_at=now))
    raw, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    connection.execute(web_sessions.insert().values(
        digest=digest(raw), user_id=owner, csrf_digest=digest(csrf), expires_at=now + SESSION_LIFETIME,
    ))
    return raw, csrf


def signup(engine, args, client, previous, now):
    limit_browser_requests(engine, f"web-signup:{client}", now, 8)
    owner = uuid4().hex
    password_hash = hasher.hash(args.password.get_secret_value())
    try:
        with transaction(engine, write=True) as connection:
            address = city_destination(connection, args.profile.city)
            connection.execute(users.insert().values(id=owner, account_kind="web", created_at=now))
            connection.execute(web_credentials.insert().values(
                user_id=owner, login=args.email.casefold(), password_hash=password_hash,
            ))
            connection.execute(profiles.insert().values(
                user_id=owner, city=args.profile.city, diet=args.profile.diet, allergens=args.profile.allergens,
                budget_paise=to_paise(args.profile.budget), version=0,
            ))
            connection.execute(addresses.insert().values(user_id=owner, version=0, **address))
            connection.execute(carts.insert().values(id=uuid4().hex, user_id=owner, version=0))
            return _new_session(connection, owner, previous, now)
    except IntegrityError:
        raise HTTPException(409, "An account with that email already exists.") from None


def login(engine, args, client, previous, now):
    limit_browser_requests(engine, f"web-login:{client}", now, 16)
    with engine.connect() as connection:
        record = connection.execute(select(web_credentials).where(
            web_credentials.c.login == args.email.casefold(),
        )).mappings().one_or_none()
    password_hash = record["password_hash"] if record else dummy_hash
    try:
        hasher.verify(password_hash, args.password.get_secret_value())
    except VerificationError:
        raise HTTPException(401, "Email or password is invalid.") from None
    if record is None:
        raise HTTPException(401, "Email or password is invalid.")
    with transaction(engine, write=True) as connection:
        return _new_session(connection, record["user_id"], previous, now)


def issue_personal_token(engine, owner, now):
    raw = secrets.token_urlsafe(32)
    key = digest(raw)
    with transaction(engine, write=True) as connection:
        connection.execute(tokens.insert().values(
            user_id=owner, digest=key, scope=SCOPE, expires_at=now + PERSONAL_TOKEN_LIFETIME,
        ))
    return {"token": raw, "token_id": key, "expires_at": timestamp(now + PERSONAL_TOKEN_LIFETIME)}


def revoke_personal_token(engine, owner, key, now):
    with transaction(engine, write=True) as connection:
        result = connection.execute(tokens.update().where(
            tokens.c.user_id == owner, tokens.c.digest == key,
        ).values(revoked_at=func.coalesce(tokens.c.revoked_at, now)))
        if result.rowcount != 1:
            raise HTTPException(404, "Token not found.")


def issue_agent_grant(engine, session, now):
    raw = secrets.token_urlsafe(32)
    with transaction(engine, write=True) as connection:
        connection.execute(agent_grants.delete().where(agent_grants.c.expires_at <= now))
        connection.execute(agent_grants.insert().values(
            digest=digest(raw), session_digest=session.key, expires_at=min(session.expires_at, now + AGENT_GRANT_LIFETIME),
        ))
    return raw


def delete_agent_grant(engine, raw):
    with transaction(engine, write=True) as connection:
        connection.execute(agent_grants.delete().where(agent_grants.c.digest == digest(raw)))
