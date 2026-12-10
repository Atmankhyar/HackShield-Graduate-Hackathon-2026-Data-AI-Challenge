"""Fraud aggregator: explainable signals and a capped additive score.

A signal is a reason to look closer, never proof of fraud (clause C-04).
Each signal names the evidence ids it is based on, in square brackets.
"""

import datetime as dt

from .models import Evidence, FraudAssessment

REVIEW_THRESHOLD = 0.5  # at or above this score, the claim goes to fraud review
LOW_RISK_BELOW = 0.3
AMOUNT_TOLERANCE = 0.10  # allowed gap between declared amount and estimate

# Every signal below is a material contradiction between the declared date,
# the description, the repair estimate and the photos. Clause C-04 says each
# one requires a fraud review, so each weight alone reaches REVIEW_THRESHOLD.
# The weights are equal because no labelled data exists yet to calibrate them.
# A weaker indicator (one that should only count in combination) would get a
# weight below the threshold.
WEIGHTS = {
    "amount_mismatch": 0.5,
    "estimate_before_incident": 0.5,
    "damage_zone_mismatch": 0.5,
    "description_photo_mismatch": 0.5,
}


def assess(evidences: list[Evidence]) -> FraudAssessment:
    ev = {e.evidence_id: e for e in evidences}
    signals: list[tuple[str, str]] = []  # (code, explanation)

    declared, estimate = ev.get("ev-form-declared-amount"), ev.get("ev-pdf-estimate-amount")
    if declared and estimate:
        a, b = declared.attributes["amount_eur"], estimate.attributes["amount_eur"]
        if abs(a - b) > AMOUNT_TOLERANCE * max(a, b):
            signals.append((
                "amount_mismatch",
                f"declared {a:g} EUR but the estimate says {b:g} EUR "
                f"[{declared.evidence_id}, {estimate.evidence_id}]",
            ))

    incident, estimate_date = ev.get("ev-form-incident-date"), ev.get("ev-pdf-estimate-date")
    if incident and estimate_date:
        incident_day = dt.date.fromisoformat(incident.attributes["incident_date"])
        estimate_day = dt.date.fromisoformat(estimate_date.attributes["estimate_date"])
        if estimate_day < incident_day:
            signals.append((
                "estimate_before_incident",
                f"estimate dated {estimate_day} is earlier than the incident on {incident_day} "
                f"[{incident.evidence_id}, {estimate_date.evidence_id}]",
            ))

    images = [e for e in evidences if e.source_type == "image" and e.attributes.get("zones")]
    image_zones = {zone for e in images for zone in e.attributes["zones"]}
    estimate_zone = ev.get("ev-pdf-estimate-zone")
    estimate_zones = set(estimate_zone.attributes["zones"]) if estimate_zone else set()
    if image_zones and estimate_zones and not image_zones & estimate_zones:
        ids = ", ".join([*(e.evidence_id for e in images), estimate_zone.evidence_id])
        signals.append((
            "damage_zone_mismatch",
            f"photos show {sorted(image_zones)} but the estimate repairs {sorted(estimate_zones)} [{ids}]",
        ))

    # Compared by area (front, rear, left, right): descriptions rarely name the exact part.
    description = ev.get("ev-form-incident-description")
    declared_areas = set(description.attributes.get("areas", [])) if description else set()
    photos = [e for e in evidences if e.source_type == "image" and e.attributes.get("areas")]
    photo_areas = {area for e in photos for area in e.attributes["areas"]}
    if declared_areas and photo_areas and not declared_areas & photo_areas:
        ids = ", ".join([description.evidence_id, *(e.evidence_id for e in photos)])
        signals.append((
            "description_photo_mismatch",
            f"the description points to {sorted(declared_areas)} but the photos show damage "
            f"on {sorted(photo_areas)} [{ids}]",
        ))

    score = min(1.0, sum(WEIGHTS[code] for code, _ in signals))
    return FraudAssessment(
        score=round(score, 2),
        signals=[f"{code}: {text}" for code, text in signals],
    )


def risk_level(score: float) -> str:
    if score >= REVIEW_THRESHOLD:
        return "high"
    if score >= LOW_RISK_BELOW:
        return "medium"
    return "low"
