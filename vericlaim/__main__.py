"""Command line: python -m vericlaim CLM-SYN-001"""

import argparse
from pathlib import Path

from .data import DATASET_DIR, load_dataset
from .models import Decision, EvidenceStore
from .pipeline import run_claim

RESULTS_DIR = Path(__file__).resolve().parent.parent / "results"


def main() -> None:
    parser = argparse.ArgumentParser(description="Run VeriClaim on synthetic claims.")
    parser.add_argument("claim_ids", nargs="*", default=["CLM-SYN-001"])
    parser.add_argument("--dataset", type=Path, default=DATASET_DIR, help="dataset folder")
    parser.add_argument("--no-save", action="store_true", help="print only, do not write to results/")
    args = parser.parse_args()

    dataset = load_dataset(args.dataset.resolve())
    for claim_id in args.claim_ids:
        if claim_id not in dataset.claims:
            parser.error(f"unknown claim id {claim_id}; available: {', '.join(dataset.claims)}")
        decision, store = run_claim(claim_id, dataset)
        print_summary(decision)
        if not args.no_save:
            save(decision, store)


def print_summary(d: Decision) -> None:
    amount = f"{d.eligible_amount_eur:g} EUR" if d.eligible_amount_eur is not None else "-"
    print(f"\n{d.claim_id}: {d.decision} (route: {d.route})")
    print(f"  eligible amount : {amount}")
    print(f"  fraud score     : {d.fraud_score} ({d.fraud_risk})")
    for signal in d.fraud_signals:
        print(f"    - {signal}")
    print(f"  confidence      : {d.confidence}")
    print(f"  citations       : {', '.join(d.citations) or '-'}")
    print(f"  explanation     : {d.explanation}")
    for error in d.errors:
        print(f"  error           : [{error.state}] {error.stage}: {error.message}")
    print(f"  latency         : {d.latency_ms} ms")


def save(decision: Decision, store: EvidenceStore | None) -> None:
    folder = RESULTS_DIR / decision.claim_id
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "decision.json").write_text(decision.model_dump_json(indent=2), encoding="utf-8")
    if store is not None:
        (folder / "evidence-store.json").write_text(store.model_dump_json(indent=2), encoding="utf-8")
    print(f"  saved to        : {folder}")


if __name__ == "__main__":
    main()
