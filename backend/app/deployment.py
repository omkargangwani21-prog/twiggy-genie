"""Validate the configuration of an explicitly selected hosted deployment."""

import os
from urllib.parse import urlsplit

from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError


def production_database_url(environment=os.environ):
    """Require libpq to verify the database certificate and hostname."""
    try:
        url = make_url(environment.get("TWIGGY_DATABASE_URL", ""))
    except ArgumentError:
        raise ValueError("Production requires a PostgreSQL connection URL.") from None
    if url.drivername not in {"postgresql", "postgresql+psycopg"} or not url.host or not url.database:
        raise ValueError("Production requires a PostgreSQL connection URL.")
    if url.query.get("sslmode") != "verify-full":
        raise ValueError("Production PostgreSQL requires sslmode=verify-full.")
    return url


def validate_production(environment=os.environ):
    if environment.get("TWIGGY_ENV") != "production":
        return
    production_database_url(environment)
    hosts = {host.strip() for host in environment.get("TWIGGY_ALLOWED_HOSTS", "").split(",")}
    browser_origins = {origin.strip() for origin in environment.get("TWIGGY_WEB_ORIGINS", "").split(",")}
    browser_origins.discard("")
    mcp_origins = {origin.strip() for origin in environment.get("TWIGGY_ALLOWED_ORIGINS", "").split(",")}
    if not browser_origins or not browser_origins.issubset(mcp_origins):
        raise ValueError("Configure the public HTTPS origin for both browser writes and MCP.")
    if "127.0.0.1:*" not in hosts or any("*" in host and host != "127.0.0.1:*" for host in hosts):
        raise ValueError("Allow the loopback MCP client and use exact public hosts.")
    for origin in mcp_origins - {""}:
        try:
            parsed = urlsplit(origin)
            approved = (parsed.scheme == "https" and parsed.hostname and parsed.netloc in hosts
                        and origin == f"https://{parsed.netloc}" and not parsed.username and not parsed.password
                        and "*" not in parsed.netloc)
        except ValueError:
            approved = False
        if not approved:
            raise ValueError("Configure exact HTTPS origins with matching hosts.")
