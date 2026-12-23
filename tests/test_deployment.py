import pytest
from sqlalchemy import text

from backend.app.deployment import validate_production
from backend.app.db import transaction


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


def test_readiness_rejects_old_schema_even_with_seeded_catalogue(client, engine):
    with transaction(engine, write=True) as connection:
        connection.execute(text("UPDATE alembic_version SET version_num = '0001_commerce'"))
    assert client.get("/healthz").status_code == 200
    assert client.get("/readyz").status_code == 503
