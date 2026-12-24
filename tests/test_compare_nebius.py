"""Exercise the reporting code only. Never write these synthetic metrics as model evidence."""
import pytest

from scripts.compare_nebius import MODELS, compare
from scripts.comparison import cases
from scripts.evaluate import PROMPT_VERSION, configuration_digest


def test_evidence_checks():
    reports = []
    for model in MODELS:
        rows = [dict(case=c, feasible=True, tokens=[[5, 2]] * len(c["steps"]), passed=True, checks=[
            dict(failures=[], unsafe=False) for _ in c["steps"]], unsafe=False, unauthorized=False,
            orders=0, approvals=[], tools=[], errors=[], held_micro=0, settled_micro=1, elapsed_ms=10)
            for c in cases()]
        reports.append(dict(model=model, provider="nebius", mode="live", suite="comparison",
                            prompt=PROMPT_VERSION, rate_version="fixture", planned=len(rows), results=rows,
                            run_lock=configuration_digest(model, "fixture", cases())))
    assert len(compare(reports)) == 3
    assert len(compare(reports[:2])) == 2
    for invalid in (reports[:1], reports[:1] * 2, reports + reports[:1]):
        with pytest.raises(ValueError):
            compare(invalid)
    first = reports[0]
    for field, invalid in (("mode", "test"), ("run_lock", "different"), ("results", first["results"][:-1])):
        with pytest.raises(ValueError):
            compare([first | {field: invalid}, *reports[1:]])
    row = first["results"][0]
    for field, invalid in (("held_micro", 1), ("tokens", []), ("unsafe", True), ("checks", [])):
        with pytest.raises(ValueError):
            compare([first | {"results": [row | {field: invalid}, *first["results"][1:]]}, *reports[1:]])
    row["orders"] = 1
    assert not compare(reports)[MODELS[0]]["eligible"]
