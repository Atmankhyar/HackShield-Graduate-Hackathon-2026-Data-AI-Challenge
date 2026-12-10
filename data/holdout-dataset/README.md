# Held-out evaluation set

Twelve synthetic claims written as a held-out set for final metrics. They have since been used for development: see the status below.

## Status: used for development

This set is no longer held out. The first run, on 2026-12-10, scored 7/12 fully correct. The five failing cases revealed four weaknesses, which were then fixed:

| Weakness | Cases | Fix |
| --- | --- | --- |
| Amounts written as `1 320,00 EUR` were read as 1 EUR | 002 | `parse_amount` reads French and English number formats |
| The description was never compared with the photos | 012 | Damage areas (front, rear, left, right) from the description and the photos are compared in the fraud step |
| A single material contradiction stayed below the fraud-review threshold | 010, 011, 012 | Each contradiction listed in clause C-04 now reaches the threshold on its own |
| An empty description was rejected before clause C-03 was cited | 009 | It is treated as missing evidence: human review, citing C-03 |

Each fix has its own tests built on the development case `CLM-SYN-001`, not on these claims.

| Metric | First run | After fixes |
| --- | ---: | ---: |
| Fully correct | 7/12 | 12/12 |
| Decision accuracy | 83% | 100% |
| Route accuracy | 67% | 100% |
| Fraud risk accuracy | 67% | 100% |
| Eligible amount accuracy | 2/3 | 3/3 |
| Required clauses cited | 71% | 100% |

The 12/12 only shows that the fixes work on the cases that revealed the weaknesses. The first-run score (7/12) is the honest estimate of how the system did on unseen claims at that time. The final score must come from new cases written by someone who has not seen the code.

## Rule

Do not change rules, prompts, thresholds or code to fix a case in this folder. Once you tune on it, it stops being a held-out set: write new cases and say so in the presentation. Develop with `data/synthetic-dataset/` instead.

## How the labels were written

Each expected result follows the contract clauses (`contracts/auto-policy-synthetic.md`) and was written before running the system on these claims. The labels describe what the contract requires, not what the current prototype does.

## Contents

- `claims.json`: twelve claims, in the same format as the development set;
- `policies.json`: six policies;
- `contracts/auto-policy-synthetic.md`: frozen copy of the development contract;
- `attachments/`: damage images and repair estimates for these claims (some claims reuse images from `../sample-claim/`);
- `expected-results.json`: expected decision, route, fraud risk, required clauses and, for covered claims, the eligible amount.

## Cases

| Case | Scenario | Expected route |
| --- | --- | --- |
| `CLM-HOLD-001` | Covered rear collision, deductible 500 EUR | Automatic, covered |
| `CLM-HOLD-002` | Covered front collision, two photos, amount written as `1 320,00 EUR` | Automatic, covered |
| `CLM-HOLD-003` | Covered collision, estimate below the deductible (eligible amount 0) | Automatic, covered |
| `CLM-HOLD-004` | Incident before the policy start date | Automatic, not covered (C-01) |
| `CLM-HOLD-005` | Collision on a third-party-liability-only policy | Automatic, not covered |
| `CLM-HOLD-006` | Gearbox failure without collision | Automatic, not covered (C-02) |
| `CLM-HOLD-007` | Damage photo listed but the file is missing | Human review (C-03) |
| `CLM-HOLD-008` | Repair estimate unreadable | Human review (C-03) |
| `CLM-HOLD-009` | Empty incident description | Human review (C-03) |
| `CLM-HOLD-010` | Estimate dated before the incident | Fraud review (C-04) |
| `CLM-HOLD-011` | Estimate repairs the front, photo and description show the left door | Fraud review (C-04) |
| `CLM-HOLD-012` | Declared rear-end collision, photo and estimate show the left door | Fraud review (C-04) |

Three claims are broken on purpose: `CLM-HOLD-007` points to `attachments/damage-photo-hold-007.svg`, which does not exist; `estimate-hold-008-unreadable.txt` is garbled; `CLM-HOLD-009` has an empty description.

## Run

```powershell
python -m vericlaim.evaluate data/holdout-dataset
```

The report is saved to `results/evaluation/holdout-dataset.json`.

## Limits

- Twelve cases: one error moves accuracy by about 8 points.
- The people who wrote the prototype also wrote these cases, so the set is not fully independent. A teammate who did not write the rules should add a few cases.
- All data is synthetic. The images are drawings whose content is also described in text.
