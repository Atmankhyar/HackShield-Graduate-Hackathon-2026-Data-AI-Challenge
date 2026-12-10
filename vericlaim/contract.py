"""Contract reasoner: policy facts and clause retrieval."""

import re

from .models import Clause, Evidence, Policy

CLAUSE_HEADING = re.compile(r"^## Clause (C-\d+) - (.+)$", re.MULTILINE)


def parse_clauses(markdown: str) -> list[Clause]:
    """Split the contract into clauses at each '## Clause C-xx - Title' heading."""
    matches = list(CLAUSE_HEADING.finditer(markdown))
    clauses = []
    for i, match in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(markdown)
        clauses.append(
            Clause(
                clause_id=match[1],
                title=match[2].strip(),
                text=markdown[match.end() : end].strip(),
            )
        )
    return clauses


def policy_evidence(policy: Policy) -> list[Evidence]:
    """Policy facts the arbiter needs: coverage, period and deductible."""
    ref = f"policies.json#{policy.policy_id}"
    return [
        Evidence(
            evidence_id="ev-policy-coverage",
            source_type="contract",
            source_ref=f"{ref}/coverage",
            claim=f"Policy {policy.policy_id} covers: {', '.join(policy.coverage)}.",
            confidence=1.0,
            attributes={"coverage": policy.coverage},
        ),
        Evidence(
            evidence_id="ev-policy-period",
            source_type="contract",
            source_ref=f"{ref}/effective_dates",
            claim=f"Policy {policy.policy_id} is active from {policy.effective_from} to {policy.effective_to}.",
            confidence=1.0,
            attributes={
                "effective_from": policy.effective_from.isoformat(),
                "effective_to": policy.effective_to.isoformat(),
            },
        ),
        Evidence(
            evidence_id="ev-policy-deductible",
            source_type="contract",
            source_ref=f"{ref}/deductible_eur",
            claim=f"The policy deductible is {policy.deductible_eur:g} EUR.",
            confidence=1.0,
            attributes={"deductible_eur": policy.deductible_eur},
        ),
    ]


def contract_queries(incident_type: str) -> list[str]:
    """Questions the contract reasoner always asks for a claim."""
    return [
        f"{incident_type.replace('_', ' ')} covered",
        "deductible",
        "missing evidence",
        "fraud review contradictions",
    ]


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", text.lower()))


def retrieve(query: str, clauses: list[Clause]) -> tuple[Clause, int] | None:
    """Return the clause sharing the most words with the query.

    Keyword overlap is enough for a five-clause contract.
    TODO: switch to BM25 or embeddings when the contract grows.
    """
    query_words = _words(query)
    best, best_score = None, 0
    for clause in clauses:
        score = len(query_words & _words(f"{clause.title} {clause.text}"))
        if score > best_score:
            best, best_score = clause, score
    return (best, best_score) if best else None


def clause_evidence(incident_type: str, clauses: list[Clause]) -> list[Evidence]:
    """Retrieve the relevant clauses and store each one as evidence."""
    found: dict[str, Evidence] = {}
    for query in contract_queries(incident_type):
        hit = retrieve(query, clauses)
        if hit is None:
            continue
        clause, score = hit
        evidence_id = f"ev-contract-{clause.clause_id.lower()}"
        found.setdefault(
            evidence_id,
            Evidence(
                evidence_id=evidence_id,
                source_type="contract",
                source_ref=f"auto-policy-synthetic.md#{clause.clause_id}",
                claim=f"{clause.clause_id} ({clause.title}): {clause.text}",
                confidence=1.0,  # verbatim clause text
                attributes={
                    "clause_id": clause.clause_id,
                    "title": clause.title,
                    "query": query,
                    "matched_words": score,
                },
            ),
        )
    return list(found.values())
