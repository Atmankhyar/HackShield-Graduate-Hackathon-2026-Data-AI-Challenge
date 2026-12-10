# New evaluation claims: instructions for the writer

These claims measure VeriClaim on cases its authors have never seen. The score means something only if you write them **without looking at how the code works**.

## Rules

- **Read only:**
  - [BRIEF.md](../../BRIEF.md);
  - the contract, [contracts/auto-policy-synthetic.md](contracts/auto-policy-synthetic.md);
  - the organizers' examples in [data/synthetic-dataset/](../synthetic-dataset/) and [data/sample-claim/](../sample-claim/);
  - this file.
- **Do not open** `vericlaim/`, `tests/`, `results/`, `data/holdout-dataset/` or `TEAM_README.md`. Do not ask the authors how the rules work.
- **Write each label before running anything.** Base it on the contract, not on a guess of what the system will do.
- **Run the evaluation once**, and report that first score as it is.

## Steps

1. Copy this folder to `data/new-cases/` and work in the copy.
2. Write 10 to 12 claims in `claims.json`:
   - mix the outcomes, for example 3 covered, 3 not covered, 3 human review and 3 fraud review;
   - include 2 or 3 broken inputs, such as a missing file, an unreadable estimate or a missing description.
3. Add the policies the claims use to `policies.json`, and the attachments to `attachments/`.
4. Write the labels in `expected-results.json`.
5. Run the evaluation, once:

   ```powershell
   python -m vericlaim.evaluate data/new-cases
   ```

   It prints the result of each claim and saves the report to `results/evaluation/new-cases.json`.
6. Give the score and the list of failures to the team. If the team then changes the code because of these failures, the set becomes development data: add a note saying so at the top of this README.

## File formats

Paths in `claims.json` are relative to the dataset folder. Dates use the `YYYY-MM-DD` format.

### claims.json

```json
[
  {
    "claim_id": "CLM-NEW-001",
    "policy_id": "POL-NEW-AUTO-001",
    "incident": {
      "date": "2026-11-17",
      "type": "collision",
      "description": "What happened, in the customer's words."
    },
    "estimated_amount_eur": 1850,
    "attachments": ["attachments/estimate-new-001.txt", "../sample-claim/damage-left-side.svg"],
    "reported_by": "policyholder"
  }
]
```

### policies.json

```json
[
  {
    "policy_id": "POL-NEW-AUTO-001",
    "product": "auto-premium",
    "effective_from": "2026-01-01",
    "effective_to": "2026-12-31",
    "coverage": ["collision_damage", "theft", "glass"],
    "deductible_eur": 300
  }
]
```

The organizers' policies use these coverage names: `collision_damage`, `theft`, `glass`, `third_party_liability`.

### Attachments

- **Repair estimates:** text files laid out like the organizers' [repair-estimate.txt](../sample-claim/repair-estimate.txt). You may write a few in another layout to test robustness; say which ones in the label `note`.
- **Damage images**, one of:
  - the organizers' drawings, reused as they are, for example `../sample-claim/damage-left-side.svg`;
  - new SVG drawings with a `<title>` and `<desc>` that describe the damage, like the organizers' files;
  - real photos (JPEG or PNG). Claude reads them, which needs the team's API key and costs a few cents per photo. Do not use photos of real people or readable number plates.

### expected-results.json

One label per claim:

```json
[
  {
    "claim_id": "CLM-NEW-001",
    "coverage_decision": "covered",
    "route": "automatic",
    "fraud_risk": "low",
    "required_citations": ["C-01", "C-05"],
    "eligible_amount_eur": 1550,
    "note": "Ordinary collision inside the policy period."
  }
]
```

| Field | Values |
| --- | --- |
| `coverage_decision` | `covered`, `not_covered` or `undetermined` |
| `route` | `automatic`, `human_review` or `fraud_review` |
| `fraud_risk` | `low`, `medium`, `high` or `unknown`; the organizers' examples use `unknown` when key evidence is missing |
| `required_citations` | The contract clauses the decision must cite, for example `["C-01", "C-05"]` |
| `eligible_amount_eur` | Covered claims only: what should be paid under the contract |
| `note` | Optional: what the case tests. Not scored |

`claim_id`, `route` and `required_citations` are required. Leave out any other field you are unsure about: it is then not scored. The organizers' [expected-results.json](../synthetic-dataset/expected-results.json) shows four labelled examples.
