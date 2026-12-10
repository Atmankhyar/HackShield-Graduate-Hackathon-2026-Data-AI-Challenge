"""Score the pipeline on a labelled dataset.

    python -m vericlaim.evaluate                          # development set
    python -m vericlaim.evaluate data/holdout-dataset     # final evaluation set
"""

import argparse
import json
import math
from collections import Counter
from pathlib import Path

from .data import DATASET_DIR, load_dataset
from .models import Decision
from .pipeline import run_claim

RESULTS_DIR = Path(__file__).resolve().parent.parent / "results" / "evaluation"
ROUTES = ["automatic", "human_review", "fraud_review"]
# check name -> (key in expected-results.json, Decision attribute)
FIELDS = {
    "decision": ("coverage_decision", "decision"),
    "route": ("route", "route"),
    "fraud_risk": ("fraud_risk", "fraud_risk"),
    "amount": ("eligible_amount_eur", "eligible_amount_eur"),
}


def evaluate(dataset_dir: Path) -> dict:
    dataset = load_dataset(dataset_dir)
    expected_all = json.loads((dataset_dir / "expected-results.json").read_text(encoding="utf-8"))
    if not expected_all:
        raise SystemExit(f"{dataset_dir / 'expected-results.json'} has no labelled case yet")
    rows = []
    for expected in expected_all:
        decision, store = run_claim(expected["claim_id"], dataset)
        model_calls = [e for e in (store.evidences if store else []) if e.attributes.get("method") == "claude-vision"]
        rows.append({
            "claim_id": expected["claim_id"],
            "checks": _checks(expected, decision),
            "expected_route": expected["route"],
            "route": decision.route,
            "needs_human_review": decision.needs_human_review,
            "has_citations": bool(decision.citations),
            "errors": [e.state for e in decision.errors],
            "latency_ms": decision.latency_ms,
            "model_calls": len(model_calls),
            "model_cost_usd": sum(e.attributes.get("cost_usd") or 0 for e in model_calls),
        })
    return {"dataset": dataset_dir.name, "metrics": _metrics(rows), "cases": rows}


def _checks(expected: dict, decision: Decision) -> dict:
    checks = {}
    for name, (key, attr) in FIELDS.items():
        if key in expected:
            want, got = expected[key], getattr(decision, attr)
            checks[name] = {"ok": want == got, "expected": want, "got": got}
    required = expected["required_citations"]
    missing = [c for c in required if c not in decision.citations]
    checks["citations"] = {"ok": not missing, "expected": required, "got": decision.citations,
                           "missing": missing}
    return checks


def _metrics(rows: list[dict]) -> dict:
    n = len(rows)

    def accuracy(name: str) -> float | None:
        scored = [r["checks"][name]["ok"] for r in rows if name in r["checks"]]
        return round(sum(scored) / len(scored), 3) if scored else None

    required = sum(len(r["checks"]["citations"]["expected"]) for r in rows)
    missing = sum(len(r["checks"]["citations"]["missing"]) for r in rows)
    latencies = sorted(r["latency_ms"] for r in rows)
    confusion = {want: {got: 0 for got in ROUTES} for want in ROUTES}
    for r in rows:
        confusion[r["expected_route"]][r["route"]] += 1

    return {
        "cases": n,
        "fully_correct": round(sum(all(c["ok"] for c in r["checks"].values()) for r in rows) / n, 3),
        "decision_accuracy": accuracy("decision"),
        "route_accuracy": accuracy("route"),
        "fraud_risk_accuracy": accuracy("fraud_risk"),
        "eligible_amount_accuracy": accuracy("amount"),
        "required_citation_recall": round((required - missing) / required, 3) if required else None,
        "decisions_without_citation": sum(not r["has_citations"] for r in rows),
        "citation_invalid_errors": sum(r["errors"].count("citation_invalid") for r in rows),
        "human_review_rate": round(sum(r["needs_human_review"] for r in rows) / n, 3),
        "latency_ms_mean": round(sum(latencies) / n, 2),
        "latency_ms_p95": latencies[math.ceil(0.95 * n) - 1],
        # Calls to the vision model (real photos only; the synthetic SVGs cost nothing).
        "model_calls": sum(r["model_calls"] for r in rows),
        "model_cost_usd": round(sum(r["model_cost_usd"] for r in rows), 4),
        "errors_by_state": dict(Counter(s for r in rows for s in r["errors"])),
        "route_confusion": confusion,
    }


def print_report(report: dict) -> None:
    print(f"\nDataset: {report['dataset']}\n")
    for r in report["cases"]:
        failed = {name: c for name, c in r["checks"].items() if not c["ok"]}
        if not failed:
            print(f"  {r['claim_id']}  ok")
            continue
        details = []
        for name, c in failed.items():
            if name == "citations":
                details.append(f"citations: missing {c['missing']}")
            else:
                details.append(f"{name}: expected {c['expected']}, got {c['got']}")
        print(f"  {r['claim_id']}  FAIL  " + "; ".join(details))

    m = report["metrics"]
    print("\nMetrics")
    for key, value in m.items():
        if key != "route_confusion":
            print(f"  {key:<27} {value}")

    print("\nRoute confusion (rows = expected, columns = predicted)")
    print(" " * 16 + "".join(f"{route:>14}" for route in ROUTES))
    for want, counts in m["route_confusion"].items():
        print(f"  {want:<14}" + "".join(f"{counts[got]:>14}" for got in ROUTES))


def main() -> None:
    parser = argparse.ArgumentParser(description="Score VeriClaim on a labelled dataset.")
    parser.add_argument("dataset_dir", nargs="?", type=Path, default=DATASET_DIR)
    args = parser.parse_args()

    report = evaluate(args.dataset_dir.resolve())
    print_report(report)
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    path = RESULTS_DIR / f"{report['dataset']}.json"
    path.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    print(f"\nSaved to {path}")


if __name__ == "__main__":
    main()
