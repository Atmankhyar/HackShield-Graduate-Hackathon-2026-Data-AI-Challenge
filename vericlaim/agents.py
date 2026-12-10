"""Specialist agents. Each one reads only its own input and returns Evidence."""

import datetime as dt
import re
import xml.etree.ElementTree as ET
from pathlib import Path

from .models import AgentError, ClaimForm, Evidence

# Damage zones recognised in the French synthetic files.
ZONES = {
    "portiere avant gauche": "front_left_door",
    "aile avant gauche": "front_left_fender",
    "pare-chocs avant": "front_bumper",
}
NO_DAMAGE_WORDS = ("sans dommage", "aucun dommage", "intact")

IMAGE_SUFFIXES = {".svg", ".png", ".jpg", ".jpeg"}
DOCUMENT_SUFFIXES = {".txt", ".pdf"}


def find_zones(text: str) -> list[str]:
    text = text.lower()
    return [zone for phrase, zone in ZONES.items() if phrase in text]


def form_agent(claim: ClaimForm) -> list[Evidence]:
    """Turn the declared form fields into evidence."""
    ref = f"claims.json#{claim.claim_id}"
    incident = claim.incident
    return [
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
            evidence_id="ev-form-incident-description",
            source_type="form",
            source_ref=f"{ref}/incident/description",
            claim=f'The declared description is "{incident.description}"',
            confidence=1.0,
            attributes={"description": incident.description},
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

    amount = re.search(r"\d+(?:[.,]\d+)?", fields.get("Montant total TTC", ""))
    if not amount:
        raise AgentError("extraction_failed", f"no total amount found in {path.name}")
    amount_eur = float(amount.group().replace(",", "."))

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
        evidences.append(
            Evidence(
                evidence_id="ev-pdf-estimate-zone",
                source_type="pdf",
                source_ref=f"{path.name}#Zone",
                claim=f"The repair estimate covers: {zone_text}.",
                confidence=0.9,
                attributes={"zones": find_zones(zone_text), "text": zone_text},
            )
        )
    return evidences


def image_agent(path: Path) -> Evidence:
    """Placeholder vision agent.

    The synthetic SVGs describe their own content in <title> and <desc>, so
    this stub reads that text. TODO: replace it with a real model (for example
    a damage detector trained on VehiDE) before using photos.
    """
    if path.suffix.lower() != ".svg":
        raise AgentError("extraction_failed", f"no vision model configured for {path.name}")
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
        evidence_id="ev-image-" + re.sub(r"[^a-z0-9]+", "-", path.stem.lower()).strip("-"),
        source_type="image",
        source_ref=path.name,
        claim=f"Image {path.name}: {summary}.",
        confidence=0.9,
        attributes={"damage_visible": damaged, "zones": zones, "method": "svg-description-stub"},
    )
