"""Load the synthetic dataset: claims, policies and contract clauses."""

import json
from dataclasses import dataclass
from pathlib import Path

from .contract import parse_clauses
from .models import Clause, Policy

DATASET_DIR = Path(__file__).resolve().parent.parent / "data" / "synthetic-dataset"


@dataclass
class Dataset:
    path: Path  # attachment paths in claims.json are relative to this folder
    claims: dict[str, dict]  # raw claims: the pipeline validates them
    policies: dict[str, Policy]
    clauses: list[Clause]


def load_dataset(dataset_dir: Path = DATASET_DIR) -> Dataset:
    def read(name: str) -> str:
        return (dataset_dir / name).read_text(encoding="utf-8")

    return Dataset(
        path=dataset_dir,
        claims={c["claim_id"]: c for c in json.loads(read("claims.json"))},
        policies={p["policy_id"]: Policy.model_validate(p) for p in json.loads(read("policies.json"))},
        clauses=parse_clauses(read("contracts/auto-policy-synthetic.md")),
    )
