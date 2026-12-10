# VeriClaim prototype: team documentation

VeriClaim turns a car insurance claim into a decision that can be checked. For each claim it produces:

- a decision: `covered`, `not_covered` or `undetermined`;
- a route: `automatic`, `human_review` or `fraud_review`;
- a fraud score with the signals behind it;
- the evidence and contract clauses that support the decision.

The prototype targets the **intermediate level** of [BRIEF.md](BRIEF.md). It reads the claim form, a repair estimate and damage images, writes everything into an EvidenceStore, retrieves contract clauses, and routes unclear or contradictory claims to a human.

**Important:** images are read in two ways.

- The synthetic SVG drawings go to a placeholder that reads their embedded text, not the pixels. All the evaluation numbers below come from these drawings.
- Real photos (JPEG, PNG, WebP) go to Claude (`claude-opus-5-5`) through the Anthropic API. This path is tested with a fake model only. It has not been run on real photos yet: that needs an API key and the VehiDE download. See [Real photos](#real-photos-vision-agent).

Team branch: `BRANCH_mysera`.

## Quick start

Requires Python 3.10 or later; tested only with Python 3.14 on Windows 11.

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1          # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt

python -m vericlaim CLM-SYN-001     # run one claim
pytest                              # run the 68 automated tests
python -m vericlaim.evaluate        # score the development set
```

The synthetic claims need no API key, network access or `.env` file. Only real photos do.

| Command | What it does |
| --- | --- |
| `python -m vericlaim CLM-SYN-001 CLM-SYN-003` | Runs claims, prints the decisions and saves them to `results/<claim_id>/` |
| `python -m vericlaim CLM-HOLD-008 --dataset data/holdout-dataset --no-save` | Runs a claim from another dataset without saving |
| `python -m vericlaim.evaluate data/holdout-dataset` | Scores a labelled dataset and saves the report to `results/evaluation/` |
| `python -m vericlaim CLM-SYN-001 --photo photo.jpg` | Same claim, but Claude reads a real photo in place of the drawing. Prints only; needs a key |
| `python -m vericlaim.vision_check data/vehide/image --limit 10` | Measures the vision agent on real photos. Each photo is a paid call |

## Demo

The five steps follow the demonstration format in [SUBMISSION.md](SUBMISSION.md). Checklists, expected output, timing, fallbacks and practice questions are in the [demo runbook](docs/demo-runbook.md).

| Step | Command or file |
| --- | --- |
| 1. Incoming claim | [data/synthetic-dataset/claims.json](data/synthetic-dataset/claims.json) |
| 2. Specialist outputs | `evidences` in [results/CLM-SYN-001/evidence-store.json](results/CLM-SYN-001/evidence-store.json) |
| 3. EvidenceStore and evidence ids | same file: every evidence has an `evidence_id`, a `source_ref` and a `confidence` |
| 4. Decision, citations, fraud score | `python -m vericlaim CLM-SYN-001` (normal) and `python -m vericlaim CLM-SYN-003` (suspicious) |
| 5. Degraded case | `python -m vericlaim CLM-HOLD-008 --dataset data/holdout-dataset --no-save` (unreadable estimate) |

Output for the suspicious claim:

```text
CLM-SYN-003: undetermined (route: fraud_review)
  eligible amount : -
  fraud score     : 1.0 (high)
    - amount_mismatch: declared 9800 EUR but the estimate says 1850 EUR [ev-form-declared-amount, ev-pdf-estimate-amount]
    - estimate_before_incident: estimate dated 2026-11-18 is earlier than the incident on 2026-11-25 [ev-form-incident-date, ev-pdf-estimate-date]
  confidence      : 0.95
  citations       : C-01, C-04, ev-form-declared-amount, ev-pdf-estimate-amount, ev-form-incident-date, ev-pdf-estimate-date
  explanation     : 2 contradiction(s) need a fraud review (C-04). This is not an accusation of fraud.
```

## How it works

```text
Claim ──────> Validation ─> Specialists ─────────────> EvidenceStore ─> Blind arbiter ─> Citation check ─> Decision
                            form agent                  + contract clauses
                            document agent (estimate)   + fraud signals
                            image agent (SVG stub,      + consistency audit
                              Claude for real photos)
```

A fixed sequence of code (the orchestrator) runs every step in the same order. No model decides which checks run.

| Module | Role |
| --- | --- |
| [pipeline.py](vericlaim/pipeline.py) | Orchestrator: validation, specialists, EvidenceStore, arbiter, citation check, latency |
| [agents.py](vericlaim/agents.py) | Form, document and image specialists; amount parsing |
| [vision.py](vericlaim/vision.py) | Claude reads one real photo and returns a validated reading |
| [vision_check.py](vericlaim/vision_check.py) | Measures the vision agent on a folder of photos (VehiDE) |
| [zones.py](vericlaim/zones.py) | Damage location vocabulary: car parts and areas (front, rear, left, right) |
| [contract.py](vericlaim/contract.py) | Policy facts and clause retrieval |
| [fraud.py](vericlaim/fraud.py) | Fraud signals and score |
| [consistency.py](vericlaim/consistency.py) | Missing evidence and contradictions |
| [arbiter.py](vericlaim/arbiter.py) | Decision rules; reads only the EvidenceStore |
| [citations.py](vericlaim/citations.py) | Rejects decisions that cite unknown evidence or nothing |
| [models.py](vericlaim/models.py) | Pydantic models, matching [contracts/evidence-store.schema.json](contracts/evidence-store.schema.json) |
| [evaluate.py](vericlaim/evaluate.py) | Metrics on a labelled dataset |

### EvidenceStore

The store follows [contracts/evidence-store.schema.json](contracts/evidence-store.schema.json). Evidence ids are unique and follow these patterns:

| Prefix | Source | Examples |
| --- | --- | --- |
| `ev-form-` | Claim form | `ev-form-incident-date`, `ev-form-declared-amount`, `ev-form-incident-description` |
| `ev-pdf-` | Repair estimate | `ev-pdf-estimate-amount`, `ev-pdf-estimate-date`, `ev-pdf-estimate-zone` |
| `ev-image-` | Damage image | `ev-image-damage-left-side` |
| `ev-policy-` | Policy | `ev-policy-coverage`, `ev-policy-period`, `ev-policy-deductible` |
| `ev-contract-` | Retrieved clause | `ev-contract-c-01` (cited as `C-01`) |

A decision may cite an evidence id or the id of a clause that was retrieved into the store. Anything else is rejected.

### Decision rules

The arbiter applies these rules in order and stops at the first that matches:

1. The incident type is excluded by the contract (`mechanical_failure`, clause C-02): **not covered**.
2. The incident type has no rule: **human review**.
3. The policy lacks the needed coverage, or the incident is outside the policy period (C-01): **not covered**.
4. The fraud score reaches 0.5: **fraud review** (C-04), decision `undetermined`.
5. Evidence is missing (description, estimate amount, or a photo showing damage), or the claim has several repair estimates: **human review**. Missing evidence cites C-03 and sets the fraud risk to `unknown`; several estimates cite each estimate, and a person chooses which one applies.
6. Otherwise **covered**: eligible amount = estimate minus deductible, never below 0 (C-05). If the weakest cited evidence has confidence below 0.7, the claim goes to human review instead.

The citation check then runs on the arbiter's output. If any citation is unknown, or there is none, the decision is replaced by `undetermined` / `human_review` with a `citation_invalid` error that keeps the rejected proposal.

### Fraud score

| Signal | Raised when | Evidence compared |
| --- | --- | --- |
| `amount_mismatch` | Declared amount and estimate differ by more than 10% | form amount, estimate amount |
| `estimate_before_incident` | Estimate dated before the incident | incident date, estimate date |
| `description_photo_mismatch` | Description and photos share no area (front, rear, left, right) | description, damage images |
| `damage_zone_mismatch` | Photos and estimate name no common car part | damage images, estimate zone |

- Each signal names the evidence it is based on, and the arbiter cites that evidence.
- Each signal weighs 0.5. The score is their sum, capped at 1.
- Fraud review starts at 0.5, so one contradiction is enough: clause C-04 says each material contradiction requires a fraud review.
- Risk levels: `low` below 0.3, `medium` from 0.3 to 0.5, `high` from 0.5. Risk is `unknown` when key evidence is missing.
- A high score is never presented as proof: a fraud review explanation always says it is not an accusation.

### Errors and human review

| State | When it happens |
| --- | --- |
| `invalid_input` | Claim form invalid (for example a malformed date), unknown policy, attachment file missing, unsupported file type, photo over the 10 MB API limit |
| `low_quality` | Empty document or photo, unreadable image, image without a description, photo the vision model judges unusable |
| `extraction_failed` | No total amount found in the estimate; PDF estimates; a photo the vision model could not read (no package or credential, API error, refusal, reply cut off) |
| `citation_invalid` | The arbiter cited an unknown id, or nothing |

Errors are listed in the `errors` field of the decision; the pipeline keeps going and routes the claim. A claim always goes to a human when evidence is missing or unreadable, there are several repair estimates, a contradiction is found (fraud review), the incident type is unknown, confidence is low, a citation is invalid, or the form is invalid.

If two attachments produce the same evidence id, the later one gets a numbered suffix: a second estimate becomes `ev-pdf-estimate-amount-2`.

### Output

Each run writes `results/<claim_id>/decision.json` and `results/<claim_id>/evidence-store.json`. [results/CLM-SYN-001/decision.json](results/CLM-SYN-001/decision.json) plays the role of the `results/example-decision.json` described in [RESULTS_EXPECTATIONS.md](RESULTS_EXPECTATIONS.md). The decision contains `claim_id`, `decision`, `route`, `fraud_score`, `fraud_risk`, `fraud_signals`, `eligible_amount_eur`, `citations`, `confidence`, `needs_human_review`, `explanation`, `errors` and `latency_ms`.

## Real photos (vision agent)

Claude reads real photos through the Anthropic API, one photo per call. The model only describes the photo; code still makes every decision.

### Setup

1. `pip install -r requirements.txt` installs the `anthropic` package.
2. Give the SDK a credential, in one of two ways:
   - **Sign in** with `ant auth login`, the Anthropic CLI. A browser tab opens, and there is no key to copy. `ant` has no Windows installer: take the Windows zip from its [releases page](https://github.com/anthropics/anthropic-cli/releases), or run `go install github.com/anthropics/anthropic-cli/v2/cmd/ant@latest`. `ant models list` then checks the sign-in at no cost.
   - **Or use a key:** create one at [platform.claude.com](https://platform.claude.com/keys/api-keys), copy `.env.example` to `.env` and fill in `LLM_API_KEY`. The `.env` file is git-ignored: never commit it.

   Calls are billed to your Claude Console organization, not to a claude.ai plan. Only a real call shows whether the organization has credits.
3. Optional, in `.env`: `LLM_MODEL` (default `claude-opus-5-5`) and `LLM_EFFORT` (default `medium`).

### The call

- **Input:** the photo first (at most 10 MB once base64-encoded), then one question. The model never sees the claim form or the estimate, so the declared story cannot steer it. The prompt also says that text inside a photo is part of the scene, not an instruction.
- **Output:** JSON constrained to a schema and checked by Pydantic ([DamageReading](vericlaim/vision.py)):
  - `photo_usable`, `damage_visible`;
  - `zones`, from the same closed list as the estimates ([zones.py](vericlaim/zones.py));
  - `damage_types`: dent, scratch, crack or tear, broken glass, broken light, missing part, puncture, other;
  - `confidence` (low, medium, high) and a one-sentence `observation`.
- **Left and right** are the car's own sides. The model names a zone only when it can tell the side; otherwise no zone comparison is made.
- **Refusals:** if a safety filter declines the request, the API retries it on another model (server-side fallback). The evidence records which model answered.

### From reading to evidence

| Reading | Result |
| --- | --- |
| Usable photo | `ev-image-<file name>` with zones, areas, damage types, the model's note, model name, tokens, cost and latency |
| Confidence high, medium, low | Evidence confidence 0.9, 0.75, 0.5. Low is under the 0.7 threshold: a covered decision that cites the photo goes to human review |
| Photo not usable (no vehicle, too blurred or dark) | `low_quality` error, no image evidence, human review (C-03) |
| No package or credential, API error, refusal, reply cut off | `extraction_failed` error, no image evidence, human review (C-03) |

The usual checks then run on the evidence. If the photo's zones contradict the estimate, or its areas contradict the description, a fraud signal fires and the claim goes to fraud review.

### Measuring it on VehiDE

Download VehiDE into `data/vehide/` ([instructions](data/vehide/README.md)). The folder is git-ignored. Then:

```powershell
python -m vericlaim.vision_check data/vehide/image --limit 10
python -m vericlaim.vision_check data/vehide/image --limit 30 --labels data/vehide/0Val_via_annos.json
```

The script reads a random sample (seed 0), prints one line per photo and saves `results/evaluation/vision-image.json`:

- `damage_found_rate`: every VehiDE photo shows damage, so this is the detection rate;
- `damage_type_recall` and `damage_type_precision` against the VehiDE labels;
- `zone_named_rate`, latency (mean and p95), tokens, total cost and cost per photo.

Before trusting the label scores, open the annotation file and check `VEHIDE_CLASSES` in [vision_check.py](vericlaim/vision_check.py). It maps the VehiDE class names, written from memory, to our damage types, and the script lists any class it does not know. VehiDE labels damage types, not car parts: check the zones by eye on about 10 photos.

### Cost and latency before measuring

- **Input:** one token per 28×28-pixel patch of the photo, at most 4,784 on this model, plus the prompt and the schema.
- **Output:** a few hundred to a few thousand tokens, thinking included.
- **Total:** at $4 (input) and $20 (output) per million tokens, roughly 1 to 7 US cents per photo, and seconds rather than milliseconds per claim.

`vision_check` replaces this estimate with measured numbers.

## Evaluation

### Protocol

`python -m vericlaim.evaluate <dataset>` runs every claim that has a label and compares:

- the decision, route, fraud risk and eligible amount with the labels;
- the required clauses with the citations;
- whether any citation is invalid.

It also measures latency per claim, inside the pipeline.

### Results

| Dataset | Cases | Fully correct | Comment |
| --- | ---: | ---: | --- |
| Development: [data/synthetic-dataset](data/synthetic-dataset/) | 4 | 4/4 | Labels provided by the organizers; used to build the prototype |
| Held-out: [data/holdout-dataset](data/holdout-dataset/), first run | 12 | 7/12 | Our honest estimate on unseen claims |
| Held-out, after fixes | 12 | 12/12 | Not a fair score: the fixes came from these failures |
| VehiDE photos, vision agent | - | Not run yet | Needs an API key and the download; see [Measuring it on VehiDE](#measuring-it-on-vehide) |

The held-out set is 12 claims we wrote from the contract, before running the system: 3 covered, 3 not covered, 3 human review, 3 fraud review. They include three broken inputs: a missing photo file, an unreadable estimate and an empty description.

The first run revealed four weaknesses, which we fixed; the details are in [data/holdout-dataset/README.md](data/holdout-dataset/README.md). A final score needs new claims written by someone who has not seen the code: [data/new-cases-template/](data/new-cases-template/) explains how.

On both sets:

- 0 decisions with an invalid citation;
- 0 decisions without a citation;
- 100% of the required clauses cited.

### Automated tests

68 tests in [tests/](tests/). None calls the API: a fixture blocks the real client, even when a key is set.

- the four development cases against their labels;
- the deductible calculation;
- every citation exists in the EvidenceStore;
- the arbiter gives the same decision from a store reloaded from JSON alone (blind arbiter);
- an invented citation is rejected;
- perturbations: missing estimate, malformed date, empty or absent description, a second estimate, the same photo attached twice;
- each single contradiction goes to fraud review;
- amount parsing on 12 examples;
- description areas;
- the vision agent with a fake Claude:
  - a photo that matches the claim is covered;
  - a photo that contradicts it goes to fraud review;
  - an unsure, unusable or unreadable photo goes to a human;
  - API errors, refusals and cut-off replies become `extraction_failed`;
- the request the real SDK builds, checked offline;
- the VehiDE measurement script on fake labels.

The 23 vision tests need the `anthropic` package. Without it, pytest shows `45 passed, 2 skipped`: the two vision test files are skipped. Run `pip install -r requirements.txt` to get all 68.

### Latency and cost

| Measure | Value |
| --- | --- |
| Mean latency per claim | about 1.2 ms (both datasets) |
| p95 latency per claim | about 2 ms |
| Cost per claim | 0 EUR: the synthetic claims make no paid call |
| Cost and latency per real photo | Not measured yet; estimate in [Cost and latency before measuring](#cost-and-latency-before-measuring) |

Measured on the development machine (Windows 11, Python 3.14). The evaluation report also counts vision calls and their cost (`model_calls`, `model_cost_usd`): 0 on both synthetic sets.

### Not measured

- Fraud precision, recall and F1: only 4 claims are labelled for fraud review, too few to measure them.
- The false-alarm rate of fraud review on honest claims.
- Vision accuracy on real photos: the measurement script is ready but not run. VehiDE has no car-part labels, so zone accuracy needs a manual check.
- Extraction from real PDF estimates: not implemented.
- Robustness to wording outside the vocabulary lists.

## Answers to the defence questions

These answer the questions listed in [SUBMISSION.md](SUBMISSION.md).

**Which part is deterministic, which is probabilistic?** One step is probabilistic: Claude's reading of a real photo. The same photo can be read slightly differently on another run. Everything else is deterministic, and the synthetic claims always give the same decision.

The model's role is limited in four ways:

- It writes one piece of evidence, in a closed vocabulary, validated by Pydantic.
- It never sees the form or the estimate, and it never decides.
- The orchestrator, the fraud signals, the arbiter rules and the citation check stay in code.
- Its own confidence (low, medium, high) becomes 0.5, 0.75 or 0.9. A low reading sends a decision that relies on the photo to a human.

The other confidence values are fixed per extraction method, not probabilities: 1.0 for form fields, 0.95 for the estimate amount and date, 0.9 for the estimate zone and the SVG placeholder.

**How do you keep the arbiter away from raw files?** `decide(store)` takes only the EvidenceStore; it receives no file path. A test serializes the store to JSON, reloads it and checks that the arbiter gives the same decision from it alone.

**How do you detect an invented citation?** [citations.py](vericlaim/citations.py) looks up every citation in the store. An unknown id turns the decision into `undetermined` / `human_review` with a `citation_invalid` error. A test injects `ev-made-up` and checks the rejection.

**Which cases must go to a human?** Missing or unreadable evidence (C-03); several repair estimates; any material contradiction (fraud review, C-04); an unknown incident type; low confidence; an invalid citation; an invalid claim form.

**What did you measure, and which errors remain unmeasured?** See [Evaluation](#evaluation) and [Not measured](#not-measured).

## Limits and risks

- **The vision agent is not measured yet.** It is tested with a fake model only. The synthetic SVG drawings still go to a placeholder that reads their `<title>` and `<desc>` text.
- **One photo is judged alone.** Close-ups may not show which side of the car is damaged, and the model's confidence is its own judgement, not a calibrated probability. A wrong zone can raise a false contradiction: the claim then waits for a fraud reviewer, who sees the photo.
- **Photos leave the machine.** They are sent to the Anthropic API. That is fine for synthetic and VehiDE photos; real customer photos would need a privacy review and a data-processing agreement first.
- **Estimates must be text files in one template**: `Montant total TTC:`, `Date du devis:`, `Zone:`. PDFs are not read.
- **Clause retrieval is keyword overlap** with four fixed questions. That is enough for a five-clause contract, not for a real one.
- **The decision rules are written by hand** for this contract (C-01 to C-05). Theft and glass claims map to a coverage but no clause governs them; they are untested.
- **Damage locations come from fixed word lists:**
  - French part names in photos and estimates;
  - English and French words in descriptions.
  Other wording is not understood.
- **The numbers are set by hand, not calibrated:** the signal weights, the 10% amount tolerance and the confidence values, including the 0.5, 0.75 and 0.9 given to the photo readings. One false signal sends an honest claim to fraud review.
- **Several repair estimates always go to human review**, even when they agree. The fraud checks only compare the first estimate.
- **Not built yet:** a draft letter to the customer and a review interface.
- **The evaluation is small and synthetic**, and the held-out set has been used for development.
- **Fraud signals are reasons to look closer, not proof.** Because a person reviews every fraud flag, a false alarm delays an honest claim but never rejects it. Rules that are known in advance can be gamed by a careful fraudster.

## Data and licences

- Only synthetic data is used:
  - the organizers' files in [data/sample-claim](data/sample-claim/) and [data/synthetic-dataset](data/synthetic-dataset/);
  - our evaluation set in [data/holdout-dataset](data/holdout-dataset/), including two new SVG drawings and twelve estimate files.
- We added one file to the development set: an engine repair estimate for `CLM-SYN-004`. All four cases used to share one estimate, which made case 004 look like fraud.
- VehiDE, recommended by the organizers, is listed under the Apache 2.0 licence on its [Kaggle page](https://www.kaggle.com/datasets/hendrichscullen/vehide-dataset-automatic-vehicle-damage-detection). It is used only to measure the vision agent and stays local: `data/vehide/` is git-ignored except its README. Cite it in the presentation.
- The vision agent uses Claude through the Anthropic API; the key stays in the local `.env` file.
- The repository contains no personal data and no secrets.

## Next steps

1. Run `vision_check` on 30 or more VehiDE photos. Record the detection rate, damage-type recall, latency and cost here, and check the zones by eye.
2. Score the system on new claims written by a teammate who has not seen the code ([template](data/new-cases-template/)).
3. Read real PDF estimates.
4. Measure fraud precision and recall on a larger labelled set, and calibrate the weights.
5. Generate the draft letter to the customer.

## Submission checklist

| Item in [SUBMISSION.md](SUBMISSION.md) | Where | Status |
| --- | --- | --- |
| Readable repository with installation instructions | [Quick start](#quick-start) | Done |
| Prototype runs on at least one complete claim | `python -m vericlaim CLM-SYN-001` | Done |
| EvidenceStore schema or contract | [schema](contracts/evidence-store.schema.json), [models.py](vericlaim/models.py) | Done |
| At least one decision with verifiable citations | [results/](results/), [citations.py](vericlaim/citations.py) | Done |
| Fraud score and explained signals | [Fraud score](#fraud-score) | Done |
| Error or human review case | `CLM-SYN-002`, held-out 007 to 009 | Done |
| Evaluation with protocol and numbers | [Evaluation](#evaluation) | Done, except fraud precision/recall |
| Limits, cost, latency and risks | [Limits](#limits-and-risks), [Latency and cost](#latency-and-cost) | Done |
| 5 to 8 minute presentation | | To do |
| No personal data or secrets | [Data and licences](#data-and-licences) | Done |

## Project structure

```text
vericlaim/              Prototype package (python -m vericlaim)
tests/                  Automated tests (pytest)
data/synthetic-dataset/ Development claims, policies, contract and labels
data/holdout-dataset/   Our 12-claim evaluation set and its README
data/new-cases-template/ Empty dataset and instructions for blind evaluation claims
data/sample-claim/      Organizers' demo files (images, estimate)
data/vehide/            VehiDE photos for the vision agent (local only, git-ignored)
contracts/              EvidenceStore JSON schema
docs/demo-runbook.md    Demo commands, timing and fallbacks for the presentation
results/                Saved decisions, EvidenceStores and evaluation reports
requirements.txt        pydantic, pytest, anthropic
pyproject.toml          pytest settings
```
