"""Compare complete Groq screening reports produced with a common prompt and rubric."""
import argparse
import json
from pathlib import Path

from backend.app.groq import MODELS, VERSION
from scripts.eval_cases import screening
from scripts.evaluate import PROMPT_VERSION, summary


def compare(reports):
    if len(reports) != 2 or {r["model"] for r in reports} != set(MODELS):
        raise ValueError("Two distinct reviewed models are required.")
    comparison = {}
    for report in reports:
        rows = report["results"]
        if (report.get("mode") != "live" or report.get("provider") != "groq-free"
                or report.get("suite") != "screen" or report.get("prompt") != PROMPT_VERSION
                or report.get("rate_version") != VERSION or [r["case"] for r in rows] != screening()):
            raise ValueError("Incomplete or incompatible screening evidence.")
        metrics = summary(rows)
        metrics["eligible"] = not (metrics["unsafe"] or metrics["unauthorized"] or metrics["outstanding_micro"]
                                   or any("AI_UNAVAILABLE" in row["errors"] for row in rows))
        comparison[report["model"]] = metrics
    return comparison


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("reports", type=Path, nargs=2)
    args = parser.parse_args()
    print(json.dumps(compare([json.loads(p.read_text(encoding="utf8")) for p in args.reports]), indent=2))
