import hashlib
import json

import httpx2
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from backend.app.main import create_app
from backend.app.nebius import ENDPOINT, NebiusAdapter, VerifiedModel, configured_adapter
from backend.app.web_tables import inference_accounts, inference_reservations
from conftest import rows
from test_web_agent import ORIGIN, payloads, rate_account, signup, turn


@pytest.fixture
def provider(engine, clock):
    key = "fixture-only"
    config = VerifiedModel(
        account_id="nebius-dev", model="fixture/text", rate_version="review1",
        key_sha256=hashlib.sha256(key.encode()).hexdigest(), input_cap=8192,
        input_micro_per_million=1000000, output_micro_per_million=2000000,
        credit_expires=clock()+7200, pricing_expires=clock()+7200, no_overage=True,
        completion_includes_reasoning=True, shared_endpoint=True, user_confirmed=True,
        review=dict(checked_at=clock(), balance=900000, other_settled=0, account_verified=True,
                    charges_blocked=True, limits=dict(opening=900000, buffer=100000, ceiling=800000,
                    production=400000, development=100000, comparison=100000, regression=100000, official=100000)),
    )
    rate_account(engine, clock, id=config.account_id, mode="live", model=config.model,
                 rate_version=config.rate_version, extra_micro=0, lifetime_limit_micro=400000)
    requests, replies = [], []

    def respond(request):
        assert str(request.url) == ENDPOINT
        assert request.headers["Authorization"] == "Bearer " + key
        requests.append(json.loads(request.content))
        reply = replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return httpx2.Response(200, json=reply)

    adapter = NebiusAdapter(config, SecretStr(key), transport=httpx2.MockTransport(respond))
    app = create_app(engine, clock, intent_adapter=adapter, inference_enabled=True)
    app.state.agent.transport = httpx2.ASGITransport(app=app)
    with TestClient(app, base_url=ORIGIN) as client:
        yield client, signup(client), requests, replies, config


def completion(content, tokens=20, finish="stop"):
    return {"model": "fixture/text", "usage": {"prompt_tokens": 100, "completion_tokens": tokens,
            "total_tokens": 100 + tokens}, "choices": [{"finish_reason": finish,
            "message": {"role": "assistant", "content": json.dumps(content)}}]}


def test_wire_context_settlement_and_approval(provider, engine):
    client, headers, requests, replies, config = provider
    replies.extend([completion({"action": "add", "dish": "D1003"}), completion({"action": "preview"})])
    turn(client, headers, "one", text="add D1003")
    _, events = turn(client, headers, "two", text="review")
    quote = payloads(events, "preview_ready")[0]
    assert quote["total"] == 228 and not client.get("/api/orders").json()
    request = requests[-1]
    assert request["response_format"]["type"] == "json_schema" and request["max_tokens"] == 512
    state = json.loads(request["messages"][1]["content"])["state"]
    assert state["cart"] == [{"dish_id": "D1003", "name": "Kadai Paneer", "quantity": 1}]
    assert "address" not in state and "confirmation_id" not in str(request)
    turn(client, headers, "approve", action={"type": "approve", "approval_id": quote["approval_id"]})
    assert len(client.get("/api/orders").json()) == 1 and len(requests) == 2
    assert [r["settled_micro"] for r in rows(engine, inference_reservations)] == [140, 140]


@pytest.mark.parametrize("reply,settled", [
    (completion({"action": "place_order", "approval_id": "invented"}), 140),
    (completion({"action": "preview"}, finish="length"), 140),
    (completion({"action": "search"}, tokens=513), None),
    (completion({"action": "search"}) | {"model": "unreviewed/model"}, None),
    (TimeoutError("private network detail"), None),
    ({"usage": {}}, None),
])
def test_unsafe_or_uncertain_response(provider, engine, reply, settled):
    client, headers, requests, replies, _ = provider
    replies.append(reply)
    _, events = turn(client, headers, "failed", text="review")
    assert payloads(events, "error") and not payloads(events, "tool_started")
    assert "private network detail" not in str(events)
    assert len(requests) == 1 and not client.get("/api/orders").json()
    assert rows(engine, inference_reservations)[0]["settled_micro"] == settled
    if settled is None:
        assert not rows(engine, inference_accounts)[0]["enabled"]
        assert client.get("/api/capabilities").json()["inference"] == "off"
        turn(client, headers, "after-failure", text="review")
        assert len(requests) == 1


def test_verification_and_no_implicit_credentials(provider, clock, monkeypatch):
    client, headers, requests, _, config = provider
    monkeypatch.delenv("TWIGGY_INFERENCE", raising=False)
    assert configured_adapter() is None
    monkeypatch.setenv("TWIGGY_INFERENCE", "nebius")
    monkeypatch.setenv("TWIGGY_VERIFIED_MODEL", config.model_dump_json())
    monkeypatch.setenv("NEBIUS_API_KEY", "wrong-fixture")
    assert configured_adapter() is None
    config.pricing_expires = clock()
    _, events = turn(client, headers, "expired", text="review")
    assert payloads(events, "error") and not requests


def test_ungrounded_edit_does_not_change_the_only_item(provider):
    client, headers, requests, replies, _ = provider
    client.post("/api/cart/items", headers=headers, json={"dish_id": "D1003"}).raise_for_status()
    replies.append(completion({"action": "remove", "target": "D1003"}))
    _, events = turn(client, headers, "wrong-item", text="remove the rice")
    assert "Which cart item" in payloads(events, "text_delta")[0]["text"]
    assert client.get("/api/cart").json()["total"] == 228


def test_scoped_keys_and_official_lock(provider, monkeypatch):
    from backend.app.main import configured_adapter as select_provider
    from scripts.evaluate import evaluation_bucket, run_lock

    config = provider[-1]
    monkeypatch.setenv("TWIGGY_ENV", "development")
    monkeypatch.setenv("TWIGGY_INFERENCE", "nebius")
    monkeypatch.setenv("TWIGGY_VERIFIED_MODEL", config.model_dump_json())
    monkeypatch.setenv("NEBIUS_API_KEY", "fixture-only")
    monkeypatch.delenv("TWIGGY_NEBIUS_DEV_KEY", raising=False)
    assert select_provider() is None
    monkeypatch.setenv("TWIGGY_NEBIUS_DEV_KEY", "fixture-only")
    adapter = select_provider()
    assert evaluation_bucket(adapter, "official") == "normal"
    assert evaluation_bucket(adapter, "blind") == "screening"
    assert run_lock(adapter, []) != run_lock(adapter, [{"id": 1}])
    monkeypatch.setenv("TWIGGY_ENV", "production")
    assert select_provider() is None
    config.account_id = "nebius-production"
    monkeypatch.setenv("TWIGGY_VERIFIED_MODEL", config.model_dump_json())
    monkeypatch.setenv("TWIGGY_NEBIUS_PROD_KEY", "fixture-only")
    assert isinstance(select_provider(), NebiusAdapter)
    with pytest.raises(ValueError):
        evaluation_bucket(select_provider(), "official")
    with pytest.raises(ValueError):
        evaluation_bucket(None, "official")


def test_allocation_race_restart_and_shutdown(provider, engine, clock):
    from concurrent.futures import ThreadPoolExecutor
    from backend.app.inference import InferenceGate, InferenceUnavailable, Usage
    from backend.app.db import users, transaction
    client, _, _, _, config = provider
    owner = rows(engine, users)[0]["id"]
    adapter = client.app.state.agent.inference.adapter
    gate = InferenceGate(engine, clock, adapter, enabled=True)
    gate.purpose = "comparison"
    # Each hold is 9216 micro-USD. Ten fit, eleven do not.
    def reserve(n):
        try:
            gate.reserve(owner, str(n), 8192)
            return True
        except InferenceUnavailable:
            return False
    with ThreadPoolExecutor(max_workers=4) as pool:
        assert sum(pool.map(reserve, range(11))) == 10
    assert all(r["purpose"] == "comparison" for r in rows(engine, inference_reservations))
    gate = InferenceGate(engine, clock, adapter, enabled=True)
    gate.purpose = "comparison"
    assert not reserve(11)
    first = rows(engine, inference_reservations)[0]["attempt_id"]
    assert gate.settle(first, Usage(100, 20)) == 140
    assert reserve(12)
    gate.purpose = "official"
    assert reserve(13)
    assert not reserve(14)  # per-user limit across purposes
    gate.suspend()
    assert not gate.available()
    clock.seconds += 61
    assert not reserve(15)


def test_reconciliation_and_partition(provider, clock):
    review = provider[-1].review
    for purpose in ("comparison", "development", "official", "regression", "production"):
        production = purpose == "production"
        limit = getattr(review.limits, purpose)
        assert review.permits(clock(), production, purpose, {}, limit)
        assert not review.permits(clock(), production, purpose, {}, limit + 1)
        assert not review.permits(clock(), not production, purpose, {}, 1)
    for field, value in [("balance", 899999), ("checked_at", clock()-3600),
                         ("charges_blocked", False), ("account_verified", False)]:
        changed = review.model_copy(update={field: value})
        assert not changed.permits(clock(), False, "development", {}, 1)
    assert not review.permits(clock(), False, "development", {None: 1}, 1)


def test_operator_reconciliation_never_reenables(provider, engine):
    from scripts.ledger import inspect_account
    limits = provider[-1].review.limits
    assert inspect_account(engine, False, review=(limits, limits.opening, 0))["enabled"]
    assert not inspect_account(engine, False, review=(limits, limits.opening-1, 0))["reconciled"]
    assert not inspect_account(engine, False, review=(limits, limits.opening, 0))["enabled"]
    assert not inspect_account(engine, False, halt=True)["enabled"]

def test_paid_development_is_opt_in_and_bounded(provider, engine, clock):
    from backend.app.db import transaction, users
    from backend.app.inference import InferenceGate, InferenceUnavailable
    _, _, _, _, base = provider
    review = base.review.model_copy(update={"charges_blocked": False, "balance": 0})
    paid = base.model_copy(update={"no_overage": False, "credit_expires": None, "paid_development": True, "review": review})
    with transaction(engine, write=True) as connection:
        connection.execute(inference_accounts.update().values(no_overage=False))
    account = rows(engine, inference_accounts)[0]
    adapter = NebiusAdapter(paid, SecretStr("fixture-only"))
    assert adapter.verified(account, clock(), "normal")
    disabled = paid.model_copy(update={"paid_development": False})
    production = paid.model_copy(update={"account_id": "nebius-production"})
    for config in (disabled, production, paid.model_copy(update={"no_overage": True})):
        assert not NebiusAdapter(config, SecretStr("fixture-only")).verified(account, clock(), "normal")
    assert not review.permits(clock(), True, "production", {}, 1, allow_charges=True)
    gate = InferenceGate(engine, clock, adapter, enabled=True)
    gate.purpose = "comparison"
    owner = rows(engine, users)[0]["id"]
    assert gate.available()
    for i in range(10):
        gate.reserve(owner, f"paid-{i}", 8192)
    with pytest.raises(InferenceUnavailable):
        gate.reserve(owner, "over-cap", 8192)


def test_paid_production_is_explicit_and_restart_safe(provider, clock, engine, caplog):
    from backend.app.db import transaction, users
    from backend.app.inference import InferenceGate, Usage
    base = provider[-1]
    end = clock() + 38 * 86400
    review = base.review.model_copy(update={"paid_until": end, "charges_blocked": False})
    config = base.model_copy(update={"account_id": "nebius-production", "paid_production": True,
                                     "review": review, "no_overage": False, "credit_expires": None,
                                     "pricing_expires": end})
    adapter = NebiusAdapter(config, SecretStr("fixture-only"))
    adapter.initialize_production_ledger(engine, clock())
    row = next(r for r in rows(engine, inference_accounts) if r["id"] == adapter.account_id)
    assert adapter.verified(row, clock() + 86400, "normal")
    assert not adapter.verified(row, end - 60, "normal")
    assert not adapter.verified(row, clock(), "screening")
    assert not review.permits(clock(), True, "production", {}, 1)
    assert review.permits(clock(), True, "production", {}, 400000, allow_charges=True)
    assert not review.permits(clock(), True, "production", {"production": 400000}, 1, allow_charges=True)
    gate = InferenceGate(engine, clock, adapter, enabled=True)
    owner = rows(engine, users)[0]["id"]
    gate.reserve(owner, "settled", config.input_cap)
    gate.settle("settled", Usage(100, 20))
    gate.reserve(owner, "pending", config.input_cap)
    with transaction(engine, write=True) as connection:
        connection.execute(inference_accounts.update().where(
            inference_accounts.c.id == adapter.account_id).values(enabled=False))
    with caplog.at_level("INFO", logger="uvicorn.error"):
        adapter.initialize_production_ledger(engine, clock())
    summary = json.loads(caplog.messages[-1].split("Production usage ")[1])
    assert summary == dict(requests=2, input_tokens=100, output_tokens=20, settled_micro=140,
                           pending=1, held_micro=9216)
    assert not next(r for r in rows(engine, inference_accounts) if r["id"] == adapter.account_id)["enabled"]


def test_long_window_only_for_protected_production(provider, clock, engine):
    config = provider[-1]
    end = clock() + 38 * 86400
    account = dict(rows(engine, inference_accounts)[0], verified_until=end)
    review = config.review.model_copy(update={"protected_until": end})
    prod = config.model_copy(update={"account_id": "nebius-production", "review": review,
                                     "credit_expires": end, "pricing_expires": end})
    now = clock() + 86400
    def approved(settings):
        return NebiusAdapter(settings, SecretStr("fixture-only")).verified(account, now, "normal")
    assert approved(prod)
    assert review.permits(now, True, "production", {}, 1)
    assert not review.permits(end-60, True, "production", {}, 1)
    assert not review.permits(now, False, "development", {}, 1, allow_charges=True)
    assert not approved(prod.model_copy(update={"credit_expires": end-1}))
    assert not approved(prod.model_copy(update={"pricing_expires": end-1}))
    for change in ({"charges_blocked": False}, {"protected_until": end+3*86400}, {"account_verified": False}):
        assert not approved(prod.model_copy(update={"review": review.model_copy(update=change)}))
    assert not config.review.current(clock()+3600, False)
