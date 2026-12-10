"""The VehiDE measurement script, run offline with a fake Claude."""

import base64
import json
import sys
from types import SimpleNamespace

import pytest

pytest.importorskip("anthropic")

from vericlaim import vision, vision_check  # noqa: E402
from vericlaim.models import AgentError  # noqa: E402


def fake_claude(readings: dict):
    """A fake client that answers from the photo bytes: each test photo holds its own name."""
    def parse(**request):
        name = base64.standard_b64decode(request["messages"][0]["content"][0]["source"]["data"]).decode()
        reading = readings[name]
        if isinstance(reading, Exception):
            raise reading
        return SimpleNamespace(parsed_output=reading, stop_reason="end_turn", model=request["model"],
                               usage=SimpleNamespace(input_tokens=1000, output_tokens=200))
    return SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(parse=parse)))


def reading(damage_types, zones=(), damage_visible=True):
    return vision.DamageReading(photo_usable=True, damage_visible=damage_visible, zones=list(zones),
                                damage_types=damage_types, confidence="high", observation="-")


def test_vehide_labels_are_mapped_and_unknown_classes_listed(tmp_path):
    annotations = tmp_path / "annos.json"
    annotations.write_text(json.dumps({
        "a": {"name": "1.jpg", "regions": [{"class": "mop_lom"}, {"class": "tray_son"}]},
        "b": {"name": "2.jpg", "regions": [{"class": "nap_capo"}]},
    }), encoding="utf-8")

    labels, unknown = vision_check.load_labels(annotations)

    assert labels == {"1.jpg": {"dent", "scratch"}, "2.jpg": None}
    assert unknown == {"nap_capo"}


def test_run_on_a_folder(monkeypatch, tmp_path):
    folder = tmp_path / "image"
    folder.mkdir()
    for name in ("1.jpg", "2.jpg", "3.jpg"):
        (folder / name).write_bytes(name.encode())
    annotations = tmp_path / "annos.json"
    annotations.write_text(json.dumps({k: {"name": k, "regions": [{"class": "mop_lom"}]}
                                       for k in ("1.jpg", "2.jpg", "3.jpg")}), encoding="utf-8")
    monkeypatch.setattr(vision, "get_client", lambda: fake_claude({
        "1.jpg": reading(["dent"], zones=["rear_bumper"]),
        "2.jpg": reading(["dent", "scratch"]),
        "3.jpg": AgentError("extraction_failed", "refused"),
    }))
    monkeypatch.setattr(vision_check, "RESULTS_DIR", tmp_path / "results")
    monkeypatch.setattr(sys, "argv", ["vision_check", str(folder), "--labels", str(annotations)])
    monkeypatch.delenv("LLM_MODEL", raising=False)

    vision_check.main()

    report = json.loads((tmp_path / "results" / "vision-image.json").read_text(encoding="utf-8"))
    m = report["metrics"]
    assert (m["photos"], m["read"], m["errors_by_state"]) == (3, 2, {"extraction_failed": 1})
    assert m["damage_found_rate"] == 1.0
    assert m["zone_named_rate"] == 0.5
    assert m["damage_type_recall"] == 1.0  # dent expected twice, found twice
    assert m["damage_type_precision"] == pytest.approx(2 / 3, abs=1e-3)  # one extra scratch
    assert m["cost_usd_total"] == pytest.approx(2 * (1000 * 4 + 200 * 20) / 1e6)
