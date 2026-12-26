import shutil

import pytest
from sqlalchemy import text

from backend.app.deployment import validate_production
from backend.app.db import transaction
from backend.app import bootstrap


def hosted_config():
    return dict(TWIGGY_ENV="production",
                TWIGGY_DATABASE_URL="postgresql://service@db.example/twiggy?sslmode=verify-full",
                TWIGGY_ALLOWED_HOSTS="twiggy.example,127.0.0.1:*",
                TWIGGY_WEB_ORIGINS="https://twiggy.example",
                TWIGGY_ALLOWED_ORIGINS="https://twiggy.example")


@pytest.mark.parametrize("override", [
    {"TWIGGY_DATABASE_URL": ""},
    {"TWIGGY_DATABASE_URL": "sqlite:///local.sqlite3"},
    {"TWIGGY_DATABASE_URL": "postgresql://service@db.example/twiggy?sslmode=require"},
    {"TWIGGY_ALLOWED_HOSTS": "twiggy.example"},
    {"TWIGGY_ALLOWED_ORIGINS": "https://other.example"},
    {"TWIGGY_WEB_ORIGINS": "http://twiggy.example"},
])
def test_production_requires_safe_configuration(override):
    with pytest.raises(ValueError):
        validate_production(hosted_config() | override)


def test_production_configuration_preserves_local_defaults():
    validate_production({})
    validate_production(hosted_config())


def test_server_bootstrap_is_opt_in_and_fails_closed(monkeypatch, engine):
    from fastapi.testclient import TestClient
    from backend.app import main

    calls = []

    def fail(db):
        calls.append(db)
        raise ValueError("catalogue incomplete")

    monkeypatch.setattr(main, "make_engine", lambda: engine)
    monkeypatch.setattr(bootstrap, "bootstrap_catalogue", fail)
    monkeypatch.delenv("TWIGGY_BOOTSTRAP_CATALOGUE", raising=False)
    with TestClient(main.create_app()) as client:
        assert client.get("/readyz").status_code == 200
    assert not calls
    monkeypatch.setenv("TWIGGY_BOOTSTRAP_CATALOGUE", "1")
    with pytest.raises(ValueError, match="catalogue incomplete"), TestClient(main.create_app()):
        pytest.fail("Failed bootstrap must prevent serving requests")
    assert calls == [engine]


def test_readiness_rejects_old_schema_even_with_seeded_catalogue(client, engine):
    with transaction(engine, write=True) as connection:
        connection.execute(text("UPDATE alembic_version SET version_num = '0001_commerce'"))
    assert client.get("/healthz").status_code == 200
    assert client.get("/readyz").status_code == 503


def test_bootstrap_catalogue_is_explicit_and_idempotent(engine, dataset, monkeypatch):
    if engine.dialect.name != "postgresql":
        with pytest.raises(ValueError, match="PostgreSQL"):
            bootstrap.bootstrap_catalogue(engine)
        return
    for name, value in hosted_config().items():
        monkeypatch.setenv(name, value)
    downloads = []

    def fixture_download(path):
        downloads.append(path)
        shutil.copyfile(dataset, path)

    monkeypatch.setattr(bootstrap, "_download", fixture_download)
    assert not bootstrap.bootstrap_catalogue(engine)["seeded"]
    assert downloads == []
    with transaction(engine, write=True) as connection:
        connection.execute(text("DELETE FROM dishes WHERE id = 'D1003'"))
    with pytest.raises(ValueError, match="partially seeded"):
        bootstrap.bootstrap_catalogue(engine)
    assert downloads == []
    with transaction(engine, write=True) as connection:
        connection.execute(text("DELETE FROM dishes"))
        connection.execute(text("DELETE FROM restaurants"))
    assert bootstrap.bootstrap_catalogue(engine) == {
        "restaurants": 120, "dishes": 3000, "intents": 40, "seeded": True,
    }
    assert not bootstrap.bootstrap_catalogue(engine)["seeded"]
    assert len(downloads) == 1 and not downloads[0].exists()


@pytest.mark.parametrize("body", [{"status": "ready"}, {"status": "starting"}, "<html>Loading</html>"])
def test_smoke_readiness_requires_application_json(body):
    import asyncio
    import httpx2
    from scripts.mcp_smoke import check_ready

    calls = []

    def reply(request):
        calls.append((request.method, request.url.path))
        return httpx2.Response(200, json=body) if isinstance(body, dict) else httpx2.Response(200, text=body)

    async def run():
        async with httpx2.AsyncClient(transport=httpx2.MockTransport(reply)) as client:
            await check_ready(client, "https://twiggy.example")

    if body == {"status": "ready"}:
        asyncio.run(run())
    else:
        with pytest.raises(ValueError):
            asyncio.run(run())
    assert calls == [("GET", "/readyz")]
