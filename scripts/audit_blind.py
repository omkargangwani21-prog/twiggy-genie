"""Offline comparison of assisted extraction on the frozen screen and holdout."""
import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

from backend.app.constraints import stop_requested
from backend.app.grounding import evidence
from backend.app.inference import PROMPT_VERSION
from scripts.blind import cases
from scripts.eval_cases import screening
from scripts.evaluate import intent_matches


def analyze(report, suite):
    rows = report["results"]
    expected = cases() if suite == "blind" else screening()
    if (report.get("mode") != "live" or report.get("provider") != "groq-free"
            or report.get("model") != "openai/gpt-oss-120b" or report.get("suite") != suite
            or report.get("prompt") != PROMPT_VERSION or [r["case"] for r in rows] != expected):
        raise ValueError("Incomplete or incompatible evidence")
    strata = defaultdict(Counter)
    groups = defaultdict(Counter)
    for row in rows:
        case = row["case"]
        messages = [t for t in [case["text"], *case["followups"]] if not stop_requested(t)]
        if row["errors"] or any(len(row[key]) != len(messages)
                                for key in ("intents", "resolved_intents", "tokens")):
            raise ValueError("Missing turns in " + case["id"])
        group = groups[case.get("group", "screen")]
        group["cases"] += 1
        group["passes"] += row["passed"]
        for i, message in enumerate(messages):
            target = (case["steps"][i] if suite == "blind" else
                      dict(action=case["actions"][i], slots=case["slots"][i]))
            # Reconstruct only whether an action hint exists. A missing referent
            # still produces an explicit clarify hint, so no cart replay is needed.
            label = "hint" if "action" in evidence(message, []) else "no_hint"
            stats = strata[label]
            stats["turns"] += 1
            for key in ("intents", "resolved_intents"):
                stats[key] += intent_matches(row[key][i], target["action"], target["slots"])
            if i == len(messages) - 1:
                stats["final_turns"] += 1
                stats["case_passes"] += row["passed"]
    return dict(groups=groups, strata=strata)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("screen", type=Path)
    parser.add_argument("blind", type=Path)
    args = parser.parse_args()
    print(json.dumps({suite: analyze(json.loads(path.read_text(encoding="utf8")), suite)
                      for suite, path in vars(args).items()}, indent=2))
