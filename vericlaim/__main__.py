"""Command line.

    python -m vericlaim CLM-SYN-001
    python -m vericlaim CLM-SYN-001 --photo path/to/real-photo.jpg   # Claude reads the photo
"""

import argparse
from pathlib import Path

from .agents import IMAGE_SUFFIXES
from .data import DATASET_DIR, load_dataset
from .models import Decision, EvidenceStore
from .pipeline import process_claim

RESULTS_DIR = Path(__file__).resolve().parent.parent / "results"


def main() -> None:
    parser = argparse.ArgumentParser(description="Run VeriClaim on synthetic claims.")
    parser.add_argument("claim_ids", nargs="*", default=["CLM-SYN-001"])
    parser.add_argument("--dataset", type=Path, default=DATASET_DIR, help="dataset folder")
    parser.add_argument("--no-save", action="store_true", help="print only, do not write to results/")
    parser.add_argument("--photo", type=Path,
                        help="real photo (JPEG, PNG or WebP) that replaces the claim's images; "
                             "read by Claude, printed and not saved")
    args = parser.parse_args()

    dataset = load_dataset(args.dataset.resolve())
    for claim_id in args.claim_ids:
        if claim_id not in dataset.claims:
            parser.error(f"unknown claim id {claim_id}; available: {', '.join(dataset.claims)}")
        raw = dataset.claims[claim_id]
        if args.photo:
            raw = with_photo(raw, args.photo.resolve())
        decision, store = process_claim(raw, dataset)
        print_summary(decision)
        if args.photo:
            print_photo_reading(store)
        elif not args.no_save:
            save(decision, store)


def with_photo(raw: dict, photo: Path) -> dict:
    """The claim with a real photo in place of its images."""
    others = [a for a in raw.get("attachments", []) if Path(a).suffix.lower() not in IMAGE_SUFFIXES]
    return {**raw, "attachments": [str(photo), *others]}


def print_photo_reading(store: EvidenceStore | None) -> None:
    for e in store.evidences if store else []:
        a = e.attributes
        if a.get("method") == "claude-vision":
            cost = f"${a['cost_usd']:.4f}" if a["cost_usd"] is not None else "cost unknown"
            print(f"  photo reading   : {e.claim}")
            print(f"                    confidence {e.confidence}, {a['model']}, {a['input_tokens']} input + "
                  f"{a['output_tokens']} output tokens, {cost}, {a['latency_ms'] / 1000:.1f} s")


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
