"""Measure the vision agent on real photos, for example VehiDE.

    python -m vericlaim.vision_check data/vehide/image --limit 10
    python -m vericlaim.vision_check data/vehide/image --limit 30 --labels data/vehide/0Val_via_annos.json
    python -m vericlaim.vision_check path/to/one-photo.jpg

Every photo is one paid API call: start with a small --limit.
Results are saved to results/evaluation/vision-<folder>.json.
"""

import argparse
import json
import math
import os
import random
import sys
from collections import Counter
from pathlib import Path

from . import vision
from .models import AgentError

RESULTS_DIR = Path(__file__).resolve().parent.parent / "results" / "evaluation"

# VehiDE damage classes (Vietnamese) -> our damage types. Check them against the
# annotation file once downloaded: the script lists every class it does not know.
VEHIDE_CLASSES = {
    "mop_lom": "dent",
    "tray_son": "scratch",
    "rach": "crack_or_tear",
    "vo_kinh": "broken_glass",
    "be_den": "broken_light",
    "mat_bo_phan": "missing_part",
    "thung": "puncture",
}


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the vision agent on real photos and measure it.")
    parser.add_argument("photos", type=Path, help="a photo, or a folder of photos")
    parser.add_argument("--limit", type=int, default=10, help="photos to send (default 10); each one is billed")
    parser.add_argument("--labels", type=Path, help="VehiDE annotation file, to score the damage types")
    parser.add_argument("--seed", type=int, default=0, help="seed of the random sample (default 0)")
    args = parser.parse_args()

    labels, unknown = load_labels(args.labels) if args.labels else ({}, set())
    photos = pick_photos(args.photos, args.limit, args.seed, labels)
    if not photos:
        sys.exit(f"No JPEG, PNG or WebP photo found in {args.photos}")
    try:
        vision.get_client()
    except AgentError as err:
        sys.exit(str(err))

    print(f"\nReading {len(photos)} photo(s) with {os.environ.get('LLM_MODEL') or vision.DEFAULT_MODEL}\n")
    rows = [check_photo(path, labels.get(path.name)) for path in photos]
    report = {"source": str(args.photos), "seed": args.seed, "metrics": summarize(rows), "photos": rows}

    print("\nMetrics")
    for key, value in report["metrics"].items():
        print(f"  {key:<24} {value}")
    if unknown:
        print(f"\nVehiDE classes not scored (add them to VEHIDE_CLASSES): {', '.join(sorted(unknown))}")
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    name = args.photos.stem if args.photos.is_file() else args.photos.name
    path = RESULTS_DIR / f"vision-{name}.json"
    path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"\nSaved to {path}")


def check_photo(path: Path, expected: set[str] | None) -> dict:
    try:
        photo = vision.read_photo(path)
    except AgentError as err:
        print(f"  {path.name}  ERROR {err.state}: {err}")
        return {"photo": path.name, "error": err.state, "message": str(err)}

    r = photo.reading
    found = r.photo_usable and r.damage_visible
    row = {
        "photo": path.name,
        "usable": r.photo_usable,
        "damage_visible": r.damage_visible,
        "zones": list(dict.fromkeys(r.zones)) if found else [],
        "damage_types": sorted(set(r.damage_types)) if found else [],
        "expected_damage_types": sorted(expected) if expected is not None else None,
        "confidence": r.confidence,
        "observation": r.observation,
        "model": photo.model,
        "input_tokens": photo.input_tokens,
        "output_tokens": photo.output_tokens,
        "cost_usd": photo.cost_usd,
        "latency_ms": photo.latency_ms,
    }
    cost = f"${photo.cost_usd:.4f}" if photo.cost_usd is not None else "cost unknown"
    line = (f"  {path.name}  damage: {', '.join(row['damage_types']) or 'none'} | "
            f"zones: {', '.join(row['zones']) or '-'} | {r.confidence} | "
            f"{photo.latency_ms / 1000:.1f} s | {cost}")
    if expected is not None:
        line += f" | expected: {', '.join(sorted(expected)) or '-'}"
    print(line)
    return row


def pick_photos(source: Path, limit: int, seed: int, labels: dict) -> list[Path]:
    if source.is_file():
        return [source]
    photos = sorted(p for p in source.rglob("*") if p.suffix.lower() in vision.MEDIA_TYPES)
    if labels:
        photos = [p for p in photos if p.name in labels]
    return random.Random(seed).sample(photos, min(limit, len(photos)))


def load_labels(path: Path) -> tuple[dict[str, set[str] | None], set[str]]:
    """Photo name -> damage types from a VehiDE annotation file, and the classes not mapped.

    Expected shape: {"<key>": {"name": "<photo>.jpg", "regions": [{"class": "mop_lom", ...}]}}.
    A photo with an unmapped class gets None and is not scored. If the file
    looks different after the download, adapt this function.
    """
    data = json.loads(path.read_text(encoding="utf-8"))
    labels: dict[str, set[str] | None] = {}
    unknown: set[str] = set()
    for entry in data.values() if isinstance(data, dict) else []:
        if not isinstance(entry, dict) or "name" not in entry:
            continue
        classes = {region.get("class") for region in entry.get("regions") or [] if isinstance(region, dict)}
        classes.discard(None)
        unknown |= classes - VEHIDE_CLASSES.keys()
        known = not classes - VEHIDE_CLASSES.keys()
        labels[Path(entry["name"]).name] = {VEHIDE_CLASSES[c] for c in classes} if known else None
    if not labels:
        sys.exit(f"{path}: no labelled photo found. Open the file and adapt load_labels() to its format.")
    return labels, unknown


def summarize(rows: list[dict]) -> dict:
    read = [r for r in rows if "error" not in r]
    found = [r for r in read if r["usable"] and r["damage_visible"]]
    latencies = sorted(r["latency_ms"] for r in read)
    costs = [r["cost_usd"] for r in read if r["cost_usd"] is not None]

    def share(part: list, whole: list) -> float | None:
        return round(len(part) / len(whole), 3) if whole else None

    metrics = {
        "photos": len(rows),
        "read": len(read),
        "errors_by_state": dict(Counter(r["error"] for r in rows if "error" in r)),
        "usable_rate": share([r for r in read if r["usable"]], read),
        # Every VehiDE photo shows damage, so this is the detection rate there.
        "damage_found_rate": share(found, read),
        "zone_named_rate": share([r for r in found if r["zones"]], found),
        "confidence": dict(Counter(r["confidence"] for r in read)),
        "latency_ms_mean": round(sum(latencies) / len(latencies), 1) if latencies else None,
        "latency_ms_p95": latencies[math.ceil(0.95 * len(latencies)) - 1] if latencies else None,
        "input_tokens_total": sum(r["input_tokens"] for r in read),
        "output_tokens_total": sum(r["output_tokens"] for r in read),
        "cost_usd_total": round(sum(costs), 4),
        "cost_usd_per_photo": round(sum(costs) / len(costs), 5) if costs else None,
    }
    scored = [r for r in read if r["expected_damage_types"] is not None]
    if scored:
        hits = sum(len(set(r["expected_damage_types"]) & set(r["damage_types"])) for r in scored)
        expected = sum(len(r["expected_damage_types"]) for r in scored)
        predicted = sum(len(r["damage_types"]) for r in scored)
        metrics["labelled_photos"] = len(scored)
        metrics["damage_type_recall"] = round(hits / expected, 3) if expected else None
        metrics["damage_type_precision"] = round(hits / predicted, 3) if predicted else None
    return metrics


if __name__ == "__main__":
    main()
