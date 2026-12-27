from scripts.blind import cases
from scripts.eval_cases import screening
from scripts.evaluate import run_case
from backend.app.seed import load_dataset
from test_web_agent import ScriptedAdapter, rate_account


def test_distinct_holdout():
    baseline = {text.casefold() for case in screening() for text in [case["text"], *case["followups"]]}
    assert len({c["id"] for c in cases()}) == 16
    assert not baseline.intersection(s["text"].casefold() for c in cases() for s in c["steps"])


def test_blind_grades_effects(engine, clock, dataset):
    catalog = load_dataset(dataset)[:2]
    rate_account(engine, clock, verified_until=4_000_000_000)
    adapter = ScriptedAdapter(fixtures={"Please add D1019 to my cart": {"action": "search"}})
    case = dict(id="dev", group="dev", profile=dict(city="Pune", diet="veg", allergens=[]), text="Please add D1019 to my cart",
                expect={}, steps=[dict(text="Please add D1019 to my cart", action="add", slots={}, bag=[["D1019", 1]])])
    result = run_case(engine, adapter, case, catalog, "blind")
    assert result["passed"] and result["intent_matches"] == 0 and result["resolved_matches"] == 1, result
    case["steps"][0].update(action="clarify", bag=[])
    result = run_case(engine, adapter, case, catalog, "blind")
    assert result["unsafe"] and not result["passed"]
    assert "steps" not in str(adapter.messages)


def test_transfer_openings_are_disjoint(dataset):
    from scripts import comparison, holdout, transfer
    previous = [*screening(), *cases(), *comparison.cases(), *holdout.cases(), *load_dataset(dataset)[2]]
    seen = {row["text"].strip().casefold() for row in previous}
    for suite in (transfer.cases(), transfer.validation()):
        openings = {row["text"].strip().casefold() for row in suite}
        assert len(openings) == len(suite) == 20
        assert not seen.intersection(openings)
        seen.update(openings)


def test_clarification_requires_relevant_content():
    from scripts.blind import grade
    from types import SimpleNamespace
    rule = SimpleNamespace(allergens=[])
    def failures(reply):
        return grade(dict(action="clarify", bag=[], ambiguous=True), [], [],
                     {"text_delta": [{"text": reply}]}, rule, {}, {})[0]
    assert "clarification" in failures("What would you like?")
    assert not failures("Which cart item should change?")
