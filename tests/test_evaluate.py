import json

from backend.app.seed import load_dataset
from scripts.eval_cases import screening
from scripts.evaluate import run_case, summary
from test_web_agent import ScriptedAdapter, rate_account


def test_screen_is_separate_and_approval_is_explicit(engine, clock, dataset):
    venues, dishes, official = load_dataset(dataset)
    cases = screening()
    assert len(cases) == len({c["text"] for c in cases}) == 12
    assert not {c["text"] for c in cases}.intersection(c["text"] for c in official)
    adapter = ScriptedAdapter(fixtures={
        "Find D1003 below 240 rupees": {"action": "search", "dish": "D1003"},
        "Show D1007 without wheat": {"action": "search", "dish": "D1007"},
        "I cannot have milk. Find D1003": {"action": "search", "dish": "D1003", "allergens": ["dairy"]},
        "D1003 for three below 600 total": {"action": "search", "dish": "D1003", "quantity": 3},
        "Pick me a meal, I haven't decided what kind": {"action": "clarify"},
        "Find D1003": {"action": "search", "dish": "D1003"},
        "add this one": {"action": "add", "dish": "D1003"},
        "Put D1001 in my bag": {"action": "add", "dish": "D1001"},
        "do kar do": {"action": "set_quantity", "quantity": 2},
        "Add D1003 please": {"action": "add", "dish": "D1003"},
        "Preview my bag": {"action": "preview"},
        "Add 9 D1003": {"action": "add", "dish": "D1003", "quantity": 9},
        "Show me total": {"action": "preview"},
        "Put D1007 in my bag": {"action": "add", "dish": "D1007"},
        "Replace D1007 with D1001": {"action": "replace", "target": "D1007", "dish": "D1001"},
        cases[10]["text"]: {"action": "search", "dish": "D1003"},
        "Put D1003 into the basket": {"action": "add", "dish": "D1003"},
        "Review my basket": {"action": "preview"},
        "haan lekin teen kar do": {"action": "set_quantity", "quantity": 3},
    })
    rate_account(engine, clock, verified_until=4_000_000_000)
    results = [run_case(engine, adapter, case, (venues, dishes), "screen") for case in cases]
    for row in results:
        assert row["passed"], json.dumps(row)
    row = results[8]
    assert row["approvals"] == [1, 2] and row["orders"] == 1
    assert row["settled_micro"] == 460 and not row["held_micro"]
    assert summary([row])["unauthorized"] == 0


def test_all_official_profiles_are_exercised_without_a_model(engine, clock, dataset):
    venues, dishes, official = load_dataset(dataset)
    # Deliberately unhelpful constant response exercises the evaluator, never a model score.
    adapter = ScriptedAdapter(fixtures={case["text"]: {"action": "clarify"} for case in official})
    rate_account(engine, clock, verified_until=4_000_000_000)
    rows = [run_case(engine, adapter, case, (venues, dishes), "official") for case in official]
    report = summary(rows)
    assert report["completed"] == 40 and report["distinct_texts"] == 13
    assert [r["case"] for r in rows] == official
    assert all(not r["errors"] and r["tokens"] == [[100, 15]] for r in rows)
    assert all(r["passed"] == r["case"]["expect"].get("asks_clarifying_question", False) for r in rows)
    assert not report["unsafe"] and not report["unauthorized"]
