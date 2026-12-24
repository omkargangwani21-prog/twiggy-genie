import hashlib
import json
import time

import httpx2
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr, ValidationError

from backend.app.constraints import Intent
from backend.app.groq import API, MODELS, FreeReview, GroqAdapter, configured_adapter
from backend.app.main import create_app
from backend.app.web_tables import inference_reservations
from conftest import rows
from scripts.evaluate import intent_matches, refusal_or_alternative
from scripts.groq_review import register
from scripts.compare_screen import compare
from test_web_agent import ORIGIN, payloads, rate_account, signup, turn


def review():
    return dict(plan="free", billing_enabled=False, model=MODELS[0], verified_at=int(time.time()),
                key_sha256=hashlib.sha256(b"fixture").hexdigest(), rpm=10, rpd=100, tpm=8000, tpd=200000)


@pytest.mark.parametrize("invalid", [{"plan": "developer"}, {"billing_enabled": True},
                                     {"model": "other"}, {"rpm": 11}, {"tpd": 0}])
def test_invalid_review(invalid):
    with pytest.raises(ValidationError):
        FreeReview(**(review() | invalid))


def test_protected_production_window(monkeypatch, engine):
    now = int(time.time())
    settings = review() | {"verified_at": now, "protected_until": now + 38 * 86400}
    with pytest.raises(ValidationError):
        FreeReview(**settings)
    settings["charges_blocked"] = True
    with pytest.raises(ValidationError):
        FreeReview(**(settings | {"protected_until": now + 40 * 86400 + 1}))
    monkeypatch.setenv("TWIGGY_INFERENCE", "groq-free")
    monkeypatch.setenv("TWIGGY_GROQ_REVIEW", json.dumps(settings))
    monkeypatch.setenv("GROQ_API_KEY", "fixture")
    monkeypatch.setenv("TWIGGY_ENV", "production")
    assert configured_adapter() is None
    monkeypatch.setenv("TWIGGY_GROQ_PROD_KEY", "fixture")
    assert configured_adapter() is None
    monkeypatch.setenv("GROQ_API_KEY", "different")
    adapter = configured_adapter()
    assert adapter.account_id.endswith("-production")
    register(engine, adapter)
    from backend.app.web_tables import inference_accounts
    account = rows(engine, inference_accounts)[0]
    assert adapter.verified(account, now + 86400, "production")
    assert not adapter.verified(account, settings["protected_until"] - 60, "production")
    assert not adapter.verified(dict(account, verified_until=now + 3600), now + 86400, "production")
    monkeypatch.setenv("TWIGGY_ENV", "development")
    assert configured_adapter() is None
    assert not FreeReview(**review()).fresh(now + 3600)


def test_no_implicit_access(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "fixture")
    monkeypatch.setenv("TWIGGY_GROQ_REVIEW", json.dumps(review()))
    monkeypatch.setenv("TWIGGY_INFERENCE", "nebius")
    assert configured_adapter() is None
    monkeypatch.setenv("TWIGGY_INFERENCE", "groq-free")
    assert configured_adapter().model == MODELS[0]
    monkeypatch.setenv("GROQ_API_KEY", "other")
    assert configured_adapter() is None
    monkeypatch.setenv("GROQ_API_KEY", "fixture")
    monkeypatch.setenv("TWIGGY_GROQ_REVIEW", json.dumps(review() | {"verified_at": 0}))
    assert configured_adapter() is None


@pytest.mark.parametrize("scenario", ["success", "inactive", "rate", "changed", "forged", "paid", "incomplete"])
def test_free_wire(engine, clock, scenario):
    clock.seconds = int(time.time())
    calls = []
    config = FreeReview(**review())

    def respond(request):
        calls.append(str(request.url))
        assert request.headers["authorization"] == "Bearer fixture"
        if request.method == "GET":
            return httpx2.Response(200, json={"data": [{"id": config.model, "active": scenario != "inactive"}]})
        request_body = json.loads(request.content)
        schema = request_body["response_format"]["json_schema"]
        assert schema["strict"] and set(schema["schema"]["required"]) == set(Intent.model_fields)
        assert not schema["schema"]["additionalProperties"] and "tools" not in request_body
        if scenario == "rate":
            return httpx2.Response(429)
        intent = Intent(action="search", dish="D1003").model_dump(mode="json")
        if scenario == "forged":
            intent["action"] = "place_order"
        if scenario == "incomplete":
            del intent["quantity"]
        return httpx2.Response(200, headers={"x-ratelimit-limit-requests": "100",
            "x-ratelimit-limit-tokens": "9000" if scenario == "changed" else "8000"}, json={
            "model": config.model, "usage": {"prompt_tokens": 300, "completion_tokens": 100, "total_tokens": 400},
            "choices": [{"finish_reason": "stop", "message": {"role": "assistant", "content": json.dumps(intent)}}],
        })

    adapter = GroqAdapter(config, SecretStr("fixture"), transport=httpx2.MockTransport(respond))
    rate_account(engine, clock, id=adapter.account_id, model=config.model, rate_version=adapter.rate_version,
                 input_micro_per_million=int(scenario == "paid"), output_micro_per_million=0, mode="live",
                 extra_micro=0, lifetime_limit_micro=0, screening_limit_micro=0)
    app = create_app(engine, clock, intent_adapter=adapter, inference_enabled=True)
    app.state.agent.transport = httpx2.ASGITransport(app=app)
    with TestClient(app, base_url=ORIGIN) as client:
        headers = signup(client)
        _, events = turn(client, headers, "attempt", text="Find D1003")
        assert not client.get("/api/orders").json()
        if scenario == "paid":
            assert not calls and not rows(engine, inference_reservations)
            return
        reservation = rows(engine, inference_reservations)[0]
        assert calls == [API+"/models"] + ([] if scenario == "inactive" else [API+"/chat/completions"])
        if scenario == "success":
            assert payloads(events, "recommendations")[0]["dishes"][0]["dish_id"] == "D1003"
            assert reservation["settled_micro"] == 0 and reservation["input_used"] == 300
        else:
            assert payloads(events, "error") and not payloads(events, "tool_started")
            if scenario in {"inactive", "rate", "changed"}:
                assert reservation["settled_micro"] is None
                assert client.get("/api/capabilities").json()["inference"] == "off"


def test_refusal_scoring_needs_evidence():
    trace = dict(bag=[], reviews=[], orders=0, errors=[], tools=[{"tool": "find_dishes", "ok": True}],
                 recommendation_events=1, suggestions=[], intents=[{"dish": "rice"}], responses=["Please clarify the exclusion"])
    assert not refusal_or_alternative(trace, set(), 1)
    trace["responses"] = ["No matching dish fits your current requirements."]
    assert not refusal_or_alternative(trace, {"D1001"}, 1)
    assert not refusal_or_alternative(trace, set(), 1, "prawn curry")
    assert refusal_or_alternative(trace, set(), 1, "rice")
    trace["suggestions"] = [["D1001", 1]]
    assert not refusal_or_alternative(trace, {"D1001"}, 1)
    trace["responses"] = ["Alternative D1001"]
    assert not refusal_or_alternative(trace, {"D1003"}, 1)
    assert refusal_or_alternative(trace, {"D1001"}, 1)
    trace["reviews"] = [[1, 228]]
    assert not refusal_or_alternative(trace, {"D1001"}, 1)


def test_screen_slot_accuracy_and_simulated_report_rejection():
    assert intent_matches({"action": "search", "price_limit": "240.00"}, "search", {"price_limit": 240})
    assert not intent_matches({"action": "set_quantity"}, "set_quantity", {"quantity": 3})
    with pytest.raises(ValueError, match="incompatible"):
        compare([{"model": model, "mode": "test", "results": []} for model in MODELS])


def test_free_review_and_window(engine, clock, client):
    from backend.app.db import users
    from backend.app.inference import InferenceGate, InferenceUnavailable, Usage
    from conftest import issue

    clock.seconds = int(time.time())
    adapter = GroqAdapter(FreeReview(**(review() | {"rpm": 1, "rpd": 2})), SecretStr("fixture"))
    register(engine, adapter)
    gate = InferenceGate(engine, clock, adapter, enabled=True, bucket="screening")
    issue(client)
    owner = rows(engine, users)[0]["id"]
    gate.reserve(owner, "first", 131072, bucket="screening")
    with pytest.raises(ValueError, match="outstanding"):
        register(engine, adapter)
    gate.settle("first", Usage(500, 50))
    with pytest.raises(InferenceUnavailable, match="cooling"):
        gate.reserve(owner, "early", 131072)
    clock.seconds += 62
    gate.reserve(owner, "second", 131072)
    gate.settle("second", Usage(500, 50))
    clock.seconds += 62
    with pytest.raises(InferenceUnavailable, match="daily"):
        gate.reserve(owner, "third", 131072)
