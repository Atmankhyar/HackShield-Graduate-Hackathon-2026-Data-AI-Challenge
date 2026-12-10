"""Vision agent on real photos, with a fake Claude: no network and no cost.

Skipped when the anthropic package is not installed.
"""

import base64
import json
import os
import sys
from types import SimpleNamespace

import pytest

anthropic = pytest.importorskip("anthropic")
httpx2 = pytest.importorskip("httpx2")

from pydantic import ValidationError  # noqa: E402

from vericlaim import vision  # noqa: E402
from vericlaim.agents import image_agent  # noqa: E402
from vericlaim.models import AgentError  # noqa: E402
from vericlaim.pipeline import process_claim  # noqa: E402
from vericlaim.vision import get_client as real_get_client  # noqa: E402
from vericlaim.zones import ZONE_AREAS  # noqa: E402

CLAIM_ID = "CLM-SYN-001"  # lateral impact; the estimate repairs the front left fender and door
API_REQUEST = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")


def reading(**changes) -> vision.DamageReading:
    values = dict(photo_usable=True, damage_visible=True, zones=["front_left_door"],
                  damage_types=["dent"], confidence="high", observation="Dented front left door.")
    return vision.DamageReading(**{**values, **changes})


class FakeClaude:
    """Stands in for anthropic.Anthropic: records each request and returns a canned reply."""

    def __init__(self, reply=None, error=None, stop_reason="end_turn"):
        self.reply, self.error, self.stop_reason = reply, error, stop_reason
        self.requests = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(parse=self._parse))

    def _parse(self, **request):
        self.requests.append(request)
        if self.error:
            raise self.error
        return SimpleNamespace(parsed_output=self.reply, stop_reason=self.stop_reason, model=request["model"],
                               usage=SimpleNamespace(input_tokens=1800, output_tokens=400))


@pytest.fixture(autouse=True)
def clean_env(monkeypatch, tmp_path):
    """Default settings, whatever the developer's shell or .env says."""
    monkeypatch.setattr(vision, "ENV_FILE", tmp_path / "no.env")
    for name in ("LLM_API_KEY", "LLM_MODEL", "LLM_EFFORT"):
        monkeypatch.setenv(name, "")  # recorded first, so the original value comes back afterwards
        monkeypatch.delenv(name)
    real_get_client.cache_clear()
    yield
    real_get_client.cache_clear()


@pytest.fixture
def photo(tmp_path):
    path = tmp_path / "crash-photo.jpg"
    path.write_bytes(b"\xff\xd8\xff\xe0 fake jpeg bytes")
    return path


def use(monkeypatch, client):
    monkeypatch.setattr(vision, "get_client", lambda: client)
    return client


def with_photo(dataset, photo):
    """CLM-SYN-001 with a real photo in place of its synthetic SVG."""
    raw = dataset.claims[CLAIM_ID]
    return {**raw, "attachments": [str(photo) if a.endswith(".svg") else a for a in raw["attachments"]]}


def status_error(cls, code):
    return cls("error", response=httpx2.Response(code, request=API_REQUEST), body=None)


def bad_json_error() -> ValidationError:
    """What parse() raises when the reply is not the expected JSON (refusal text, reply cut off)."""
    try:
        vision.DamageReading.model_validate_json('{"photo_usable": tr')
    except ValidationError as err:
        return err


def test_photo_reading_becomes_evidence(monkeypatch, photo):
    claude = use(monkeypatch, FakeClaude(reading(zones=["front_left_door", "front_left_door"])))

    evidence = image_agent(photo)

    assert evidence.evidence_id == "ev-image-crash-photo"
    assert evidence.confidence == 0.9
    assert evidence.attributes["zones"] == ["front_left_door"]
    assert evidence.attributes["areas"] == ["left"]
    assert evidence.attributes["damage_types"] == ["dent"]
    assert evidence.attributes["method"] == "claude-vision"
    assert evidence.attributes["cost_usd"] == pytest.approx((1800 * 4 + 400 * 20) / 1e6)
    request = claude.requests[0]
    assert request["model"] == "claude-opus-5-5"
    assert request["output_format"] is vision.DamageReading
    image, question = request["messages"][0]["content"]
    assert image["source"] == {"type": "base64", "media_type": "image/jpeg",
                               "data": base64.standard_b64encode(photo.read_bytes()).decode()}
    assert question["type"] == "text"


def test_photo_that_matches_the_claim_is_covered(monkeypatch, dataset, photo):
    use(monkeypatch, FakeClaude(reading()))

    decision, _ = process_claim(with_photo(dataset, photo), dataset)

    assert (decision.decision, decision.route) == ("covered", "automatic")
    assert decision.eligible_amount_eur == 1550
    assert "ev-image-crash-photo" in decision.citations


def test_photo_that_contradicts_the_claim_goes_to_fraud_review(monkeypatch, dataset, photo):
    use(monkeypatch, FakeClaude(reading(zones=["rear_bumper"], observation="Crushed rear bumper.")))

    decision, _ = process_claim(with_photo(dataset, photo), dataset)

    assert decision.route == "fraud_review"
    assert decision.fraud_risk == "high"
    assert "C-04" in decision.citations
    assert any(s.startswith("damage_zone_mismatch") for s in decision.fraud_signals)
    assert any(s.startswith("description_photo_mismatch") for s in decision.fraud_signals)


def test_unsure_reading_goes_to_a_human(monkeypatch, dataset, photo):
    use(monkeypatch, FakeClaude(reading(confidence="low")))

    decision, _ = process_claim(with_photo(dataset, photo), dataset)

    assert decision.decision == "covered"
    assert decision.route == "human_review"
    assert decision.confidence == 0.5


def test_unusable_photo_goes_to_a_human(monkeypatch, dataset, photo):
    use(monkeypatch, FakeClaude(reading(photo_usable=False, damage_visible=False, zones=[], damage_types=[],
                                        observation="A car park; no vehicle in focus.")))

    decision, _ = process_claim(with_photo(dataset, photo), dataset)

    assert decision.route == "human_review"
    assert decision.citations == ["C-03"]
    assert [e.state for e in decision.errors] == ["low_quality"]


def test_without_a_vision_model_photos_go_to_a_human(dataset, photo):
    """No package or no credential: the conftest fixture plays that part."""
    decision, _ = process_claim(with_photo(dataset, photo), dataset)

    assert decision.route == "human_review"
    assert decision.citations == ["C-03"]
    assert [e.state for e in decision.errors] == ["extraction_failed"]


@pytest.mark.parametrize("claude", [
    FakeClaude(error=status_error(anthropic.AuthenticationError, 401)),
    FakeClaude(error=status_error(anthropic.RateLimitError, 429)),
    FakeClaude(error=status_error(anthropic.InternalServerError, 500)),
    FakeClaude(error=anthropic.APIConnectionError(request=API_REQUEST)),
    FakeClaude(error=bad_json_error()),
    FakeClaude(reply=None, stop_reason="refusal"),
    FakeClaude(reply=reading(), stop_reason="max_tokens"),
], ids=["bad-key", "rate-limit", "server-error", "network", "bad-json", "refusal", "cut-off"])
def test_failed_call_becomes_extraction_failed(monkeypatch, photo, claude):
    use(monkeypatch, claude)

    with pytest.raises(AgentError) as caught:
        image_agent(photo)

    assert caught.value.state == "extraction_failed"


def test_oversized_or_empty_photo_is_not_sent(monkeypatch, tmp_path):
    claude = use(monkeypatch, FakeClaude(reading()))
    big = tmp_path / "big.png"
    big.write_bytes(b"\0" * 7_600_000)  # over 10 MB once base64-encoded
    empty = tmp_path / "empty.webp"
    empty.write_bytes(b"")

    with pytest.raises(AgentError) as too_big:
        image_agent(big)
    with pytest.raises(AgentError) as nothing:
        image_agent(empty)

    assert too_big.value.state == "invalid_input"
    assert nothing.value.state == "low_quality"
    assert claude.requests == []


def test_enum_case_from_the_model_is_normalised():
    parsed = vision.DamageReading.model_validate_json(json.dumps({
        "photo_usable": True, "damage_visible": True, "zones": ["Rear_Bumper"],
        "damage_types": ["Dent"], "confidence": "High", "observation": "Dent."}))

    assert (parsed.zones, parsed.damage_types, parsed.confidence) == (["rear_bumper"], ["dent"], "high")


def test_settings_come_from_the_environment(monkeypatch, photo):
    monkeypatch.setenv("LLM_MODEL", "claude-haiku-5-5")
    monkeypatch.setenv("LLM_EFFORT", "low")
    claude = use(monkeypatch, FakeClaude(reading()))

    result = vision.read_photo(photo)

    request = claude.requests[0]
    assert (request["model"], request["output_config"]) == ("claude-haiku-5-5", {"effort": "low"})
    assert "fallbacks" not in request  # Haiku has no server-side fallback
    assert result.cost_usd == pytest.approx((1800 * 0.10 + 400 * 0.50) / 1e6)


def test_env_file_is_read_without_overriding_the_shell(monkeypatch, tmp_path):
    env = tmp_path / ".env"
    env.write_text('# local settings\nLLM_MODEL="claude-sonnet-5-5"\nexport LLM_EFFORT=low\nLLM_API_KEY=\n',
                   encoding="utf-8")
    monkeypatch.setenv("LLM_EFFORT", "high")

    vision.load_env_file(env)

    assert os.environ["LLM_MODEL"] == "claude-sonnet-5-5"
    assert os.environ["LLM_EFFORT"] == "high"
    assert "LLM_API_KEY" not in os.environ


def test_client_needs_the_package(monkeypatch):
    monkeypatch.setitem(sys.modules, "anthropic", None)

    with pytest.raises(AgentError, match="not installed"):
        real_get_client()


def test_client_needs_a_credential(monkeypatch):
    monkeypatch.setattr(anthropic, "Anthropic",
                        lambda **kwargs: SimpleNamespace(api_key=None, auth_token=None, credentials=None))

    with pytest.raises(AgentError, match="no credential"):
        real_get_client()


def test_client_uses_llm_api_key(monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "test-key")
    monkeypatch.setattr(anthropic, "Anthropic", lambda **kwargs: SimpleNamespace(**kwargs))

    assert real_get_client().api_key == "test-key"


def test_request_built_by_the_real_sdk(photo):
    """The real SDK with a fake network: the request it sends and how it reads the reply."""
    sent = []
    reply = reading(zones=["front_left_door"]).model_dump_json()

    def fake_api(request):
        sent.append(request)
        return httpx2.Response(200, json={
            "id": "msg_test", "type": "message", "role": "assistant", "model": "claude-opus-5-5",
            "content": [{"type": "thinking", "thinking": "", "signature": "sig"}, {"type": "text", "text": reply}],
            "stop_reason": "end_turn", "stop_sequence": None,
            "usage": {"input_tokens": 1800, "output_tokens": 400},
        })

    client = anthropic.Anthropic(api_key="test-key", max_retries=0, http_client=anthropic.DefaultHttpxClient(
        transport=httpx2.MockTransport(fake_api)))
    result = vision.read_photo(photo, client)

    body = json.loads(sent[0].content)
    assert body["model"] == "claude-opus-5-5"
    assert body["thinking"] == {"type": "adaptive"}
    assert body["output_config"]["effort"] == "medium"
    assert body["output_config"]["format"]["schema"]["properties"]["zones"]["items"]["enum"] == list(ZONE_AREAS)
    assert body["fallbacks"] == "default"
    assert "server-side-fallback-2026-07-01" in sent[0].headers["anthropic-beta"]
    assert body["messages"][0]["content"][0]["type"] == "image"
    assert result.reading.zones == ["front_left_door"]
    assert (result.model, result.input_tokens, result.output_tokens) == ("claude-opus-5-5", 1800, 400)
