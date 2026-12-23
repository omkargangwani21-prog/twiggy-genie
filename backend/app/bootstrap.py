"""Explicitly initialize a dedicated hosted database from the official catalogue."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import urlopen

from alembic import command
from alembic.config import Config
from sqlalchemy import func, select, text

from backend.app.db import dishes, restaurants
from backend.app.deployment import production_database_url
from backend.app.seed import DATASET_URL, seed_catalogue


MAX_ARCHIVE_BYTES = 1024 * 1024


def _download(path):
    with urlopen(DATASET_URL, timeout=15) as response:
        if response.geturl() != DATASET_URL or response.status != 200:
            raise ValueError("The official archive endpoint returned an unexpected response.")
        content = response.read(MAX_ARCHIVE_BYTES + 1)
    if not content or len(content) > MAX_ARCHIVE_BYTES:
        raise ValueError("The official archive response has an unexpected size.")
    path.write_bytes(content)


def bootstrap_catalogue(engine):
    if os.getenv("TWIGGY_ENV") != "production" or engine.dialect.name != "postgresql":
        raise ValueError("Catalogue bootstrap requires an explicitly configured production PostgreSQL database.")
    production_database_url()
    config = Config(Path(__file__).resolve().parents[2] / "alembic.ini")
    # Use a transaction-scoped Postgres lock. A failure or disconnect releases it.
    # A single transaction covers migration and seed on the direct connection.
    with engine.begin() as connection:
        connection.execute(text("SELECT pg_advisory_xact_lock(924041, 2)"))
        config.attributes["connection"] = connection
        command.upgrade(config, "head")
        counts = tuple(connection.execute(
            select(select(func.count()).select_from(restaurants).scalar_subquery(),
                   select(func.count()).select_from(dishes).scalar_subquery())
        ).one())
        if counts == (120, 3000):
            return {"restaurants": 120, "dishes": 3000, "seeded": False}
        if counts != (0, 0):
            raise ValueError("A partially seeded catalogue requires explicit operator review.")
        with TemporaryDirectory(prefix="twiggy-catalogue-") as work:
            path = Path(work) / "catalogue.zip"
            _download(path)
            # Seed validation checks the checksum and catalogue invariants before any insert.
            result = seed_catalogue(connection, path)
        return result | {"seeded": True}
