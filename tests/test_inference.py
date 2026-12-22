from concurrent.futures import ThreadPoolExecutor

import pytest

from backend.app.db import transaction, users
from backend.app.inference import InferenceGate, InferenceUnavailable, Usage
from backend.app.web_tables import inference_accounts, inference_reservations
from conftest import issue, rows
from test_web_agent import rate_account, ScriptedAdapter


def test_concurrent_holds_cannot_exceed_lifetime_limit(engine, clock, client):
    issue(client)
    owner = rows(engine, users)[0]["id"]
    # 2,000 input + 1,024 output + 100 fixed = 3,124 micro-USD.
    rate_account(engine, clock, lifetime_limit_micro=6000, screening_limit_micro=3000)
    gate = InferenceGate(engine, clock, ScriptedAdapter(), enabled=True)

    def reserve(key):
        try:
            gate.reserve(owner, key, 2000)
        except InferenceUnavailable:
            return False
        return True

    with ThreadPoolExecutor(max_workers=2) as executor:
        accepted = list(executor.map(reserve, ("attempt-one", "attempt-two")))
    assert accepted.count(True) == 1
    hold = rows(engine, inference_reservations)[0]
    assert hold["held_micro"] == 3124 and hold["settled_micro"] is None
    with pytest.raises(InferenceUnavailable):
        gate.reserve(owner, hold["attempt_id"], 1)
    assert gate.settle(hold["attempt_id"], Usage(100, 20)) == 240
    assert gate.settle(hold["attempt_id"], Usage(100, 20)) == 240
    clock.seconds += 31 * 86_400
    with transaction(engine, write=True) as connection:
        connection.execute(inference_accounts.update().values(verified_until=clock() + 3600))
    with pytest.raises(InferenceUnavailable):
        gate.reserve(owner, "too-far", 4700)
    assert len(rows(engine, inference_reservations)) == 1


def test_stale_verification_and_screening_budget_fail_closed(engine, clock, client):
    issue(client)
    owner = rows(engine, users)[0]["id"]
    rate_account(engine, clock, verified_until=clock(), screening_limit_micro=1000)
    gate = InferenceGate(engine, clock, ScriptedAdapter(), enabled=True)
    with pytest.raises(InferenceUnavailable, match="expired"):
        gate.reserve(owner, "stale", 10)
    with transaction(engine, write=True) as connection:
        connection.execute(inference_accounts.update().values(verified_until=clock() + 3600))
    with pytest.raises(InferenceUnavailable, match="budget"):
        gate.reserve(owner, "screening", 20, bucket="screening")
    with transaction(engine, write=True) as connection:
        connection.execute(inference_accounts.update().values(no_overage=False))
    with pytest.raises(InferenceUnavailable):
        gate.reserve(owner, "overages", 20)
    assert not rows(engine, inference_reservations)


def test_reported_usage_above_cap_holds_funds_and_disables_account(engine, clock, client):
    issue(client)
    owner = rows(engine, users)[0]["id"]
    rate_account(engine, clock)
    gate = InferenceGate(engine, clock, ScriptedAdapter(), enabled=True)
    gate.reserve(owner, "bad-usage", 100)
    with pytest.raises(InferenceUnavailable, match="reconciliation"):
        gate.settle("bad-usage", Usage(101, 10))
    hold = rows(engine, inference_reservations)[0]
    assert hold["settled_micro"] is None
    assert not rows(engine, inference_accounts)[0]["enabled"]
    with pytest.raises(InferenceUnavailable):
        gate.reserve(owner, "cannot-retry", 100)
