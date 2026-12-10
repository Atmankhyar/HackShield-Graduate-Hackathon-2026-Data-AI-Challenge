"""Specialist agents. Each one reads only its own input and returns Evidence."""

import datetime as dt
import re
import xml.etree.ElementTree as ET
from pathlib import Path

from . import vision
from .models import AgentError, ClaimForm, Evidence
from .zones import description_areas, find_zones, zone_areas

NO_DAMAGE_WORDS = ("sans dommage", "aucun dommage", "intact")

IMAGE_SUFFIXES = {".svg", *vision.MEDIA_TYPES}
DOCUMENT_SUFFIXES = {".txt", ".pdf"}

# Claude's own judgement of a photo, not a calibrated probability. "low" is
# below the arbiter's MIN_CONFIDENCE (0.7): a decision citing that photo goes
# to a human.
PHOTO_CONFIDENCE = {"high": 0.9, "medium": 0.75, "low": 0.5}

# Thousands are grouped by 3 digits with a space, dot or comma; a final dot or
# comma followed by 1 or 2 digits is the decimal mark.
AMOUNT_PATTERN = re.compile(
    # 1 320,00 / 1.320,00 / 1,320.00
    r"\d{1,3}(?:[ \N{NO-BREAK SPACE}\N{NARROW NO-BREAK SPACE}.,]\d{3})+(?:[.,]\d{1,2})?"
    # 1850 / 1850,5 / 1850.50
    r"|\d+(?:[.,]\d{1,2})?"
)


def parse_amount(text: str) -> float | None:
    """Read the first amount in French or English notation, e.g. '1 320,00 EUR'."""
    match = AMOUNT_PATTERN.search(text)
    if not match:
        return None
    integer, decimals = match.group(), "0"
    if decimal_part := re.search(r"[.,](\d{1,2})$", integer):
        integer, decimals = integer[: decimal_part.start()], decimal_part.group(1)
    return float(re.sub(r"\D", "", integer) + "." + decimals)


def form_agent(claim: ClaimForm) -> list[Evidence]:
    """Turn the declared form fields into evidence.

    An empty description produces no evidence; the consistency auditor then
    reports it as missing (clause C-03).
    """
    ref = f"claims.json#{claim.claim_id}"
    incident = claim.incident
    description = incident.description.strip()
    evidences = [
        Evidence(
            evidence_id="ev-form-incident-date",
            source_type="form",
            source_ref=f"{ref}/incident/date",
            claim=f"The declared incident date is {incident.date}.",
            confidence=1.0,
            attributes={"incident_date": incident.date.isoformat()},
        ),
        Evidence(
            evidence_id="ev-form-incident-type",
            source_type="form",
            source_ref=f"{ref}/incident/type",
            claim=f"The declared incident type is '{incident.type}'.",
            confidence=1.0,
            attributes={"incident_type": incident.type},
        ),
        Evidence(
            evidence_id="ev-form-declared-amount",
            source_type="form",
            source_ref=f"{ref}/estimated_amount_eur",
            claim=f"The declared estimated amount is {claim.estimated_amount_eur:g} EUR.",
            confidence=1.0,
            attributes={"amount_eur": claim.estimated_amount_eur},
        ),
    ]
    if description:
        evidences.append(
            Evidence(
                evidence_id="ev-form-incident-description",
                source_type="form",
                source_ref=f"{ref}/incident/description",
                claim=f'The declared description is "{description}"',
                confidence=1.0,
                attributes={"description": description, "areas": description_areas(description)},
            )
        )
    return evidences


def analyze_attachment(path: Path) -> list[Evidence]:
    """Send an attachment to the specialist that handles its file type."""
    if not path.exists():
        raise AgentError("invalid_input", f"attachment not found: {path.name}")
    suffix = path.suffix.lower()
    if suffix in IMAGE_SUFFIXES:
        return [image_agent(path)]
    if suffix in DOCUMENT_SUFFIXES:
        return document_agent(path)
    raise AgentError("invalid_input", f"unsupported file type: {path.name}")


def document_agent(path: Path) -> list[Evidence]:
    """Read a repair estimate. The .txt file stands in for a PDF."""
    if path.suffix.lower() == ".pdf":
        # TODO: extract text from real PDFs (pypdf, or OCR for scans).
        raise AgentError("extraction_failed", f"PDF reading is not implemented yet: {path.name}")

    text = path.read_text(encoding="utf-8").strip()
    if not text:
        raise AgentError("low_quality", f"empty document: {path.name}")

    fields = {}
    for line in text.splitlines():
        key, sep, value = line.partition(":")
        if sep:
            fields[key.strip()] = value.strip()

    amount_eur = parse_amount(fields.get("Montant total TTC", ""))
    if amount_eur is None:
        raise AgentError("extraction_failed", f"no total amount found in {path.name}")

    # Rule-based reading of a known template: lower these confidences if you
    # switch to OCR or an LLM.
    evidences = [
        Evidence(
            evidence_id="ev-pdf-estimate-amount",
            source_type="pdf",
            source_ref=f"{path.name}#Montant total TTC",
            claim=f"The repair estimate total is {amount_eur:g} EUR including VAT.",
            confidence=0.95,
            attributes={"amount_eur": amount_eur},
        )
    ]

    try:
        estimate_date = dt.date.fromisoformat(fields.get("Date du devis", ""))
    except ValueError:
        estimate_date = None
    if estimate_date:
        evidences.append(
            Evidence(
                evidence_id="ev-pdf-estimate-date",
                source_type="pdf",
                source_ref=f"{path.name}#Date du devis",
                claim=f"The repair estimate is dated {estimate_date}.",
                confidence=0.95,
                attributes={"estimate_date": estimate_date.isoformat()},
            )
        )

    zone_text = fields.get("Zone", "")
    if zone_text:
        zones = find_zones(zone_text)
        evidences.append(
            Evidence(
                evidence_id="ev-pdf-estimate-zone",
                source_type="pdf",
                source_ref=f"{path.name}#Zone",
                claim=f"The repair estimate covers: {zone_text}.",
                confidence=0.9,
                attributes={"zones": zones, "areas": zone_areas(zones), "text": zone_text},
            )
        )
    return evidences


def image_agent(path: Path) -> Evidence:
    """Read one image: synthetic SVGs describe themselves, real photos go to Claude."""
    if path.suffix.lower() == ".svg":
        return _svg_evidence(path)
    return photo_evidence(path, vision.read_photo(path))


def photo_evidence(path: Path, photo: vision.PhotoReading) -> Evidence:
    """Turn Claude's reading of a real photo into evidence."""
    reading = photo.reading
    if not reading.photo_usable:
        raise AgentError("low_quality", f"photo {path.name} cannot be used: {reading.observation}")
    damaged = reading.damage_visible
    zones = list(dict.fromkeys(reading.zones)) if damaged else []
    if damaged:
        summary = f"damage visible on {', '.join(zones) or 'an unidentified zone'}"
    else:
        summary = "no notable damage visible"
    return Evidence(
        evidence_id=_image_evidence_id(path),
        source_type="image",
        source_ref=path.name,
        claim=f"Image {path.name}: {summary}. Model note: {reading.observation}",
        confidence=PHOTO_CONFIDENCE[reading.confidence],
        attributes={
            "damage_visible": damaged,
            "zones": zones,
            "areas": zone_areas(zones),
            "damage_types": list(dict.fromkeys(reading.damage_types)) if damaged else [],
            "observation": reading.observation,
            "method": "claude-vision",
            "model": photo.model,
            "input_tokens": photo.input_tokens,
            "output_tokens": photo.output_tokens,
            "cost_usd": photo.cost_usd,
            "latency_ms": photo.latency_ms,
        },
    )


def _svg_evidence(path: Path) -> Evidence:
    """Stub for the synthetic SVGs: they describe their own content in <title> and <desc>."""
    try:
        root = ET.parse(path).getroot()
    except ET.ParseError as err:
        raise AgentError("low_quality", f"unreadable image {path.name}: {err}") from err

    ns = "{http://www.w3.org/2000/svg}"
    text = " ".join(filter(None, (root.findtext(f"{ns}title"), root.findtext(f"{ns}desc"))))
    if not text:
        raise AgentError("low_quality", f"no description in {path.name}")

    damaged = not any(word in text.lower() for word in NO_DAMAGE_WORDS)
    zones = find_zones(text) if damaged else []
    if damaged:
        summary = f"damage visible on {', '.join(zones) or 'an unidentified zone'}"
    else:
        summary = "no notable damage visible"

    return Evidence(
        evidence_id=_image_evidence_id(path),
        source_type="image",
        source_ref=path.name,
        claim=f"Image {path.name}: {summary}.",
        confidence=0.9,
        attributes={
            "damage_visible": damaged,
            "zones": zones,
            "areas": zone_areas(zones),
            "method": "svg-description-stub",
        },
    )


def _image_evidence_id(path: Path) -> str:
    return "ev-image-" + re.sub(r"[^a-z0-9]+", "-", path.stem.lower()).strip("-")
