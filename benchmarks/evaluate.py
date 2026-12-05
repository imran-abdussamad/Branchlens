"""Evaluate saved BranchLens reports against independently reviewed labels."""
import argparse
import json
from pathlib import Path


def site(row):
    return (row["path"], row["line"], row["code"], row["symbol"])


def evaluate(cases):
    totals = dict(tp=0, fp=0, fn=0, incomplete=0, unscored=0)
    details = []
    for case in cases:
        if case.get("status") != "reviewed" or not case.get("report"):
            totals["unscored"] += 1
            details.append({"id": case["id"], "status": "unscored"})
            continue
        report = case["report"]
        if (report["base"], report["head"]) != (case["base"], case["head"]):
            raise ValueError("Revision mismatch: " + case["id"])
        expected = {site(row) for row in case["expected"]}
        actual = {site(row) for row in report["findings"]}
        counts = dict(tp=len(expected & actual), fp=len(actual - expected),
                      fn=len(expected - actual))
        for key, count in counts.items():
            totals[key] += count
        totals["incomplete"] += int(report["incomplete"])
        details.append({"id": case["id"], **counts,
                        "incomplete": report["incomplete"],
                        "analysis_gaps": report["analysis_gaps"],
                        "false_positives": sorted(actual - expected),
                        "false_negatives": sorted(expected - actual)})
    tp, fp, fn = (totals[k] for k in ("tp", "fp", "fn"))
    return {**totals, "precision": tp / (tp + fp) if tp + fp else None,
            "recall": tp / (tp + fn) if tp + fn else None,
            "cases": details}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    args = parser.parse_args()
    print(json.dumps(evaluate(json.loads(args.manifest.read_text())), indent=2))
