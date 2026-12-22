import os
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import event, select
from sqlalchemy.schema import CreateSchema, DropSchema

from backend.app.db import make_engine, transaction
from backend.app.main import create_app
from backend.app.seed import seed_database


@dataclass
class TestClock:
    seconds: int = 1_800_000_000

    def __call__(self):
        return self.seconds


@pytest.fixture(scope="session")
def dataset():
    path = Path(os.getenv("TWIGGY_DATASET", "data/twiggy_genie_v1.zip"))
    if not path.is_file():
        pytest.fail("Set TWIGGY_DATASET to the official Twiggy Genie v1 ZIP.")
    return path


@pytest.fixture
def engine(tmp_path, dataset):
    postgres_url = os.getenv("TWIGGY_TEST_DATABASE_URL")
    url = postgres_url or f"sqlite:///{(tmp_path / 'test.sqlite3').as_posix()}"
    engine = make_engine(url)
    admin = None
    if postgres_url:
        if engine.dialect.name != "postgresql":
            pytest.fail("TWIGGY_TEST_DATABASE_URL must point to a PostgreSQL test database.")
        admin = make_engine(postgres_url)
        schema = f"twiggy_test_{uuid4().hex}"
        with admin.begin() as connection:
            connection.execute(CreateSchema(schema))

        @event.listens_for(engine, "connect")
        def set_test_schema(raw_connection, _):
            raw_connection.execute("SELECT set_config('search_path', %s, false)", (schema,))
            raw_connection.commit()

    config = Config("alembic.ini")
    try:
        with transaction(engine, write=True) as connection:
            config.attributes["connection"] = connection
            command.upgrade(config, "head")
        seed_database(engine, dataset)
        yield engine
    finally:
        engine.dispose()
        if admin is not None:
            with admin.begin() as connection:
                connection.execute(DropSchema(schema, cascade=True))
            admin.dispose()


@pytest.fixture
def clock():
    return TestClock()


@pytest.fixture
def client(engine, clock):
    with TestClient(create_app(engine, clock), base_url="http://127.0.0.1:8000") as client:
        yield client


def issue(client, *, city="Pune", diet="veg", allergens=(), budget=2500):
    result = client.post("/api/eval/token", json={
        "city": city, "diet": diet, "allergens": list(allergens), "budget": budget,
    })
    assert result.status_code == 200, result.status_code
    assert list(result.json()) == ["token"]
    assert result.headers["cache-control"] == "no-store"
    return result.json()["token"]


def rpc(client, token, method, params=None, **extra_headers):
    headers = {"Accept": "application/json, text/event-stream", "MCP-Protocol-Version": "2025-11-25"}
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    return client.post("/mcp", json={
        "jsonrpc": "2.0", "id": 1, "method": method, "params": params or {},
    }, headers={**headers, **extra_headers})


def tool(client, token, name, code=None, **args):
    response = rpc(client, token, "tools/call", {"name": name, "arguments": args})
    assert response.status_code == 200, response.text
    wire = response.json()
    assert "result" in wire, wire
    result = wire["result"]
    assert result["isError"] == (code is not None), result
    details = result["structuredContent"]
    assert details["ok"] == (code is None), details
    if code:
        assert details["error"]["code"] == code, details
    return details["data"]


def rows(engine, table):
    with engine.connect() as connection:
        return list(connection.execute(select(table)).mappings())
