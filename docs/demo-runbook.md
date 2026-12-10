# Demo runbook

How to prepare, run and rehearse the 5 to 8 minute presentation that [SUBMISSION.md](../SUBMISSION.md) asks for. The script is in the speaker notes of the presentation deck. This file covers the terminal, the timing, what to do when something fails, and the questions.

## 1. Before the day

- [x] Team names on the cover slide.
- [ ] Commit and push everything. Then set up the presenting laptop from a fresh clone: it catches files that were never committed.

  ```powershell
  git clone <repo-url> vericlaim-demo
  cd vericlaim-demo
  git switch BRANCH_mysera
  python -m venv .venv
  .venv\Scripts\Activate.ps1
  pip install -r requirements.txt
  pytest
  ```

  The last line must read `68 passed`. If it reads `45 passed, 2 skipped`, the `anthropic` package is missing: run `pip install -r requirements.txt` again inside the active environment.

- [ ] Agree who presents each section and who types the commands.
- [ ] Keep an offline copy of the deck (a PDF export) on the laptop and on a USB stick. The online deck needs internet and a sign-in.
- [ ] Take screenshots of the three demo outputs (section 3) and keep them on the desktop.
- [ ] Make the terminal font readable from the back of the room. Long lines will wrap, which is fine.
- [ ] Decide now whether you will show a real photo (section 4), not on stage.

## 2. Ten minutes before

- [ ] Laptop on power, notifications off, sleep off, other windows closed. Nothing on screen may show a `.env` file or a key.
- [ ] Test the projector or screen sharing with both the deck and the terminal.
- [ ] In a terminal opened in the project folder:

  ```powershell
  .venv\Scripts\Activate.ps1
  python -m vericlaim CLM-SYN-001 --no-save
  Clear-Host
  ```

  The first line of output must be `CLM-SYN-001: covered (route: automatic)`.

- [ ] Open two editor tabs: [data/synthetic-dataset/claims.json](../data/synthetic-dataset/claims.json) (CLM-SYN-001 is at the top) and [results/CLM-SYN-001/evidence-store.json](../results/CLM-SYN-001/evidence-store.json).

## 3. The live demo (about 1 minute 45)

It follows the demonstration format in SUBMISSION.md.

| SUBMISSION.md step | What you show |
| --- | --- |
| 1. Incoming claim | CLM-SYN-001 in `claims.json` |
| 2. Specialist outputs | `evidences` in `results/CLM-SYN-001/evidence-store.json` |
| 3. EvidenceStore and evidence ids | The same file |
| 4. Decision, citations, fraud score | Commands A and B |
| 5. Degraded case | Command C |

**Step 1, the incoming claim (10 seconds).** In `claims.json`, point at the date, the type (`collision`), the description, the declared 1850 EUR and the two attachments: a damage drawing and a repair estimate.

**Command A, a normal claim.**

```powershell
python -m vericlaim CLM-SYN-001
```

```text
CLM-SYN-001: covered (route: automatic)
  eligible amount : 1550 EUR
  fraud score     : 0.0 (low)
  confidence      : 0.9
  citations       : ev-form-incident-type, ev-form-incident-date, ev-policy-coverage, ev-policy-period, ev-image-damage-left-side, ev-pdf-estimate-amount, ev-policy-deductible, C-01, C-05
  explanation     : 'collision' is covered under 'collision_damage' (C-01). Eligible amount: 1850 EUR estimate minus 300 EUR deductible = 1550 EUR (C-05).
  latency         : 4.46 ms
  saved to        : <project folder>\results\CLM-SYN-001
```

Point at: covered, automatic, 1850 − 300 = 1550 EUR, and the citations (evidence ids, then clauses C-01 and C-05). Then switch to `evidence-store.json` (steps 2 and 3) and show three evidences, each with an `evidence_id`, a `source_ref` and a `confidence`:

- `ev-pdf-estimate-amount`: read from `repair-estimate.txt`, confidence 0.95;
- `ev-image-damage-left-side`: read from the drawing, confidence 0.9;
- `ev-contract-c-01`: the retrieved clause, cited as `C-01`.

**Command B, a suspicious claim.**

```powershell
python -m vericlaim CLM-SYN-003
```

```text
CLM-SYN-003: undetermined (route: fraud_review)
  eligible amount : -
  fraud score     : 1.0 (high)
    - amount_mismatch: declared 9800 EUR but the estimate says 1850 EUR [ev-form-declared-amount, ev-pdf-estimate-amount]
    - estimate_before_incident: estimate dated 2026-11-18 is earlier than the incident on 2026-11-25 [ev-form-incident-date, ev-pdf-estimate-date]
  confidence      : 0.95
  citations       : C-01, C-04, ev-form-declared-amount, ev-pdf-estimate-amount, ev-form-incident-date, ev-pdf-estimate-date
  explanation     : 2 contradiction(s) need a fraud review (C-04). This is not an accusation of fraud.
  latency         : 2.13 ms
  saved to        : <project folder>\results\CLM-SYN-003
```

Point at: the score of 1.0, the fraud review route, the two signals with the evidence ids each one compares, and the last sentence: "This is not an accusation of fraud."

**Command C, a broken claim.**

```powershell
python -m vericlaim CLM-HOLD-008 --dataset data/holdout-dataset --no-save
```

```text
CLM-HOLD-008: undetermined (route: human_review)
  eligible amount : -
  fraud score     : 0.0 (unknown)
  confidence      : 1.0
  citations       : C-03
  explanation     : Evidence is incomplete or ambiguous: missing_evidence: repair estimate amount [ev-pdf-estimate-amount]
  error           : [extraction_failed] attachment estimate-hold-008-unreadable.txt: no total amount found in estimate-hold-008-unreadable.txt
  latency         : 2.03 ms
```

Point at the `error` line: the estimate has no readable total. The pipeline does not crash. It sends the claim to a human and cites C-03, the clause on missing or unreadable evidence. The fraud risk says `unknown`, not `low`: with evidence missing, the system does not call the claim safe.

The latency changes on every run. Commands A and B also rewrite their files in `results/` (section 10).

## 4. Optional: Claude reads a real photo

Show this live only if all three are true:

- a credential works on this laptop ([setup](../TEAM_README.md#setup));
- you rehearsed it with the same photo;
- the network is reliable.

```powershell
python -m vericlaim CLM-SYN-001 --photo data\vehide\image\<photo>.jpg
```

Claude reads the photo in place of the drawing. The output gains a `photo reading` line: what the model saw, its confidence, the model, the tokens, the cost and the seconds. Nothing is saved.

- Each run is a paid call, estimated at 1 to 7 US cents.
- Choose the photo during rehearsal and write its path down. The decision depends on what Claude sees, and its reading can change slightly from one run to the next. A photo whose damage contradicts the estimate goes to fraud review, which is also worth showing.
- On our laptop, the first photo run spent about 5 seconds loading the SDK before any network call. The call itself comes on top of that.
- If it fails, the output shows `[extraction_failed] ... no vision model: ...` and the claim goes to a human under C-03. Say that this is the degraded path working, and move on.
- Use VehiDE or synthetic photos only, never a customer's photo. VehiDE stays out of git: `data/vehide/` is ignored.

The timings in section 7 leave this out: allow about 30 extra seconds.

## 5. The jury's own tests

The jury's guide, [EVALUATOR_GUIDE.md](../EVALUATOR_GUIDE.md), gives every team the same tests. Every result below was checked on this code.

### Before the defence

The jury asks each team for these:

| They ask for | Your answer |
| --- | --- |
| Repository and installation | The GitHub link to branch `BRANCH_mysera`, and the [quick start](../TEAM_README.md#quick-start) |
| Launch command | `python -m vericlaim CLM-SYN-001` |
| Models and external services | Claude Opus 5.5 through the Anthropic API, only for real photos. The synthetic claims run offline. |
| Test set and figures | 4/4 on the development cases; 7/12 on the held-out claims at first, 12/12 after fixes (not a fair score) |
| Known limits and estimated costs | Slide 11; 0 EUR per synthetic claim, an estimated 1 to 7 US cents per real photo |

### Test 1: the four common cases

```powershell
python -m vericlaim CLM-SYN-001 CLM-SYN-002 CLM-SYN-003 CLM-SYN-004 --no-save
```

| Claim | The jury expects | VeriClaim gives |
| --- | --- | --- |
| CLM-SYN-001 | Automatic acceptance, C-01 and C-05, low risk | `covered`, `automatic`, 1550 EUR, C-01 and C-05, risk `low` |
| CLM-SYN-002 | No invented conclusion, human review, C-03 | `undetermined`, `human_review`, C-03: no estimate amount, no photo showing damage |
| CLM-SYN-003 | Contradictions flagged, fraud review, C-04 | `undetermined`, `fraud_review`, two signals, C-04 |
| CLM-SYN-004 | Coverage refused, C-02, low risk | `not_covered`, `automatic`, C-02, risk `low` |

### Test 2: a broken input

The jury then breaks a claim: a missing attachment, a changed date or an unreadable file. They check that the system explains the failure and stays usable.

Ready-made broken claims from the held-out set:

| Break | Command | Result |
| --- | --- | --- |
| Missing file | `python -m vericlaim CLM-HOLD-007 --dataset data/holdout-dataset --no-save` | `human_review`, C-03, error `[invalid_input] ... attachment not found` |
| Estimate dated before the incident | `python -m vericlaim CLM-HOLD-010 --dataset data/holdout-dataset --no-save` | `fraud_review`, C-04, signal `estimate_before_incident` |
| Incident before the policy starts | `python -m vericlaim CLM-HOLD-004 --dataset data/holdout-dataset --no-save` | `not_covered`, C-01: outside the policy period |
| Unreadable estimate | `python -m vericlaim CLM-HOLD-008 --dataset data/holdout-dataset --no-save` | `human_review`, C-03, error `[extraction_failed] ... no total amount found` |

If they want to make the change themselves, work on a copy and never edit `data/`. Copy both folders: the claims point to `../sample-claim/`, so the two folders must stay side by side.

```powershell
$j = "$env:TEMP\vericlaim-jury-$(Get-Random)"
New-Item -ItemType Directory $j | Out-Null
Copy-Item data\synthetic-dataset, data\sample-claim $j -Recurse
notepad $j\synthetic-dataset\claims.json      # make their change, then save
python -m vericlaim CLM-SYN-001 --dataset $j\synthetic-dataset --no-save
```

What we got on CLM-SYN-001:

| Change in the copy | Result |
| --- | --- |
| Estimate removed from `attachments` | `human_review`, C-03: "missing_evidence: repair estimate amount" |
| Incident date moved after the estimate (`2026-11-20`) | `fraud_review`, C-04, signal `estimate_before_incident` |
| Impossible date (`2026-13-45`) | `human_review`, error `[invalid_input] validation: invalid claim form (1 error(s))`, nothing cited |
| `sample-claim\repair-estimate.txt` replaced with unreadable text | `human_review`, C-03, error `[extraction_failed] ... no total amount found` |

The impossible date is the weak spot. The message does not name the field, and nothing can be cited, because the form is rejected before any evidence exists. If asked, say so: the claim still goes to a person.

### Test 3: traceability

For one decision picked at random, the jury checks five things:

| They check | Show them |
| --- | --- |
| Each cited `evidence_id` | `citations` in `results/<claim>/decision.json` |
| Each id exists in the EvidenceStore | The same ids in `results/<claim>/evidence-store.json`. [citations.py](../vericlaim/citations.py) also checks this on every run. |
| The evidence supports the conclusion | Each evidence's `claim` text and its `source_ref` (file and field) |
| The arbiter never saw the raw files | [`decide(store)`](../vericlaim/arbiter.py#L22) receives only the EvidenceStore |
| The cited clauses exist | [The contract](../data/synthetic-dataset/contracts/auto-policy-synthetic.md), clauses C-01 to C-05 |

Then prove it with the three tests behind these rules:

```powershell
pytest tests/test_clm_syn_001.py -k "citation or arbiter" -v
```

Expected: `3 passed`. Every citation exists in the store, the arbiter only needs the store, and an invented citation is rejected.

## 6. If something goes wrong

| What you see | What to do |
| --- | --- |
| `No module named 'pydantic'` (or another package) | The environment is not active: run `.venv\Scripts\Activate.ps1`, then the command again |
| `No module named vericlaim` | Wrong folder: `cd` to the project folder |
| `running scripts is disabled on this system` when activating | Run `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass`, then activate again |
| `unknown claim id ...` | A typo: the message lists the valid ids |
| Anything else, or no time to debug | Show the saved results below, say they came from the same commands, and carry on |

Saved results:

- normal claim: `results/CLM-SYN-001/decision.json` and `evidence-store.json`;
- suspicious claim: `results/CLM-SYN-003/decision.json`;
- broken claim: the `CLM-HOLD-008` entry in `results/evaluation/holdout-dataset.json` (route `human_review`, error `extraction_failed`, citation `C-03`).

If the laptop or the projector fails, use the screenshots and the PDF on the USB stick.

## 7. Timing

The targets come from the speaker notes. Write your times in the two run columns. If a run goes over 8:00, cut along the 5-minute column, starting with slide 9.

| # | Slide | Target | 5-minute cut | Run 1 | Run 2 |
| --- | --- | --- | --- | --- | --- |
| 1 | VeriClaim (cover) | 0:15 | 0:10 | | |
| 2 | The problem | 0:30 | 0:20 | | |
| 3 | One claim in, one checkable decision out | 0:30 | 0:20 | | |
| 4 | Five steps, always in the same order | 0:45 | 0:30 | | |
| 5 | Three rules make every decision checkable | 0:40 | 0:30 | | |
| 6 | Contradictions go to fraud review | 0:40 | 0:30 | | |
| 7 | Live demo: three claims | 1:45 | 1:15, without command B | | |
| 8 | Measured on labelled claims | 0:40 | 0:30 | | |
| 9 | What the held-out claims caught | 0:40 | Skip | | |
| 10 | Fast, cheap and tested | 0:20 | 0:15 | | |
| 11 | What it doesn't do yet | 0:40 | 0:30 | | |
| 12 | Questions? | 0:10 | 0:05 | | |
| | **Total** | **7:35** | **4:55** | | |

Command B is the one to drop: slide 6 already explains the fraud signals.

## 8. Questions

The first five questions come from SUBMISSION.md; the others are likely follow-ups. Longer answers are in the speaker notes of the last slide. Answer in two sentences, then stop.

| Question | Short answer |
| --- | --- |
| Which part is deterministic, and which is probabilistic? | Only Claude reading a real photo is probabilistic: it writes one piece of evidence in a fixed vocabulary and never decides. The orchestration, the fraud signals, the rules and the citation check are code. |
| How do you stop the arbiter from using a raw file? | `decide()` receives only the EvidenceStore, never a file path. A test reloads the store from JSON alone and gets the same decision. |
| How do you detect an invented citation? | Every citation is looked up in the store. An unknown id sends the claim to a human with a `citation_invalid` error; a test injects `ev-made-up`. |
| Which cases must go to a human? | Missing or unreadable evidence (C-03), several estimates, any material contradiction (fraud review, C-04), an unknown incident type, confidence under 0.7, an invalid citation, an invalid claim form. |
| What did you measure, and what is not measured? | Decision, route and citations on 16 labelled synthetic claims (all correct), latency, and 68 tests. Not measured: fraud precision and recall, false alarms on honest claims, accuracy on real photos and PDFs. |
| Does a high fraud score prove fraud? | No. It is a reason to look closer, and a person decides. |
| What if the photo model fails or refuses? | That photo gives no evidence, the error is recorded as `extraction_failed`, and the claim goes to a human under C-03. |
| Do customer photos leave the machine? | Yes, they go to the Anthropic API. That is fine for synthetic and VehiDE photos; real customer photos would need a privacy review first. |
| Is the held-out set still held out? | No: we used it to find and fix bugs. New cases are being written by a teammate who has not seen the code ([template](../data/new-cases-template/README.md)). Update this answer once they are scored. |
| What does a photo cost? | An estimated 1 to 7 US cents and a few seconds. The script that measures it on VehiDE is ready but has not run yet. Update this answer once it has. |

## 9. Rehearsal plan

1. **Run 1, alone, with a timer.** The full deck and the live demo. Write each slide's time in section 7 and trim anything over its target.
2. **Run 2, with a teammate as the jury.** They interrupt with three or four questions from section 8, one of them during the demo. Afterwards, they run the jury's tests from section 5, including one change of their own on a copy.
3. **Run 3, on the presenting laptop and screen.** Include a failure drill: pretend command B fails and switch to its saved file.

After the last run, freeze the code. If anything changes, run `pytest` and the three commands again.

## 10. After the demo

Commands A and B rewrite `results/CLM-SYN-001/` and `results/CLM-SYN-003/`, and only `latency_ms` changes. Once your work is committed, undo that with:

```powershell
git restore results/CLM-SYN-001 results/CLM-SYN-003
```
