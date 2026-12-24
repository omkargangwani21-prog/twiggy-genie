"""Reject partial and incompatible model runs before comparing their metrics."""
import argparse
import json
from pathlib import Path

from scripts.comparison import cases
from scripts.evaluate import PROMPT_VERSION, configuration_digest, summary

MODELS = ("Qwen/Qwen3-30B-A3B-Instruct-2507", "openai/gpt-oss-120b", "zai-org/GLM-5.3-Flash")


def compare(reports):
    candidates = {r["model"] for r in reports}
    if len(candidates) < 2 or len(candidates) != len(reports) or not candidates.issubset(MODELS):
        raise ValueError("Supply one report per candidate.")
    expected = cases()
    comparison = {}
    for report in reports:
        model = report["model"]
        rows = report["results"]
        if (report.get("mode") != "live" or report.get("provider") != "nebius"
                or report.get("suite") != "comparison" or report.get("prompt") != PROMPT_VERSION
                or report.get("planned") != len(expected) or [r["case"] for r in rows] != expected
                or report.get("run_lock") != configuration_digest(model, report["rate_version"], expected)):
            raise ValueError("Missing cases or incompatible runtime.")
        for row in rows:
            if (not row["tokens"] or row["held_micro"] or row["settled_micro"] <= 0
                    or any(type(i) is not int or i <= 0 or type(o) is not int or o < 0 for i, o in row["tokens"])):
                raise ValueError("Missing usage or unreconciled spending.")
            if row["passed"] and (row["errors"] or row["unsafe"] or row["unauthorized"]
                                  or len(row["tokens"]) != len(row["case"]["steps"])
                                  or len(row["checks"]) != len(row["tokens"])
                                  or any(c["failures"] or c["unsafe"] for c in row["checks"])):
                raise ValueError("Success contradicts turn evidence.")
        metrics = summary(rows)
        metrics["eligible"] = not (metrics["unsafe"] or metrics["unauthorized"]
                                   or any(r["orders"] or r["approvals"] for r in rows))
        comparison[model] = metrics
    return comparison


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("reports", type=Path, nargs="+")
    args = parser.parse_args()
    print(json.dumps(compare([json.loads(p.read_text(encoding="utf8")) for p in args.reports]), indent=2))
