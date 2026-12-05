# Evaluation

## What is measured

`backend/scripts/evaluate.py` scores the system against `data/reference/ground_truth.json` (21 seeded issues and 1 false-positive trap). It always starts from a freshly reset database.

### 1. Deterministic layer (no API key)

Runs all 11 audit tests on ENG-001 (Computer Science) and ENG-002 (all departments). It reports:

| Metric | Meaning |
|---|---|
| expected / detected / recall | seeded issues in scope that at least one test flagged with the right exception kind on the right transactions |
| exceptions_raised, unmatched_exceptions | everything the tests flagged that is not a seeded issue. Some of these are legitimate observations, such as statistical outliers or category budget overruns; reviewers should judge them. |
| false_positive_trap_flagged_as_exception | how often T-1017/T-1018 was flagged as an exception rather than only as a *potential* duplicate |
| citation_validity | the share of evidence ids produced by the tests that resolve to real records |

### 2. Live agent (`--live`, needs an API key)

Runs a real `audit` agent run on ENG-001. A fixed scripted *auditor* answers its questions so that runs are comparable: approve the plan, apply POL-TRV v2.1 for lodging, and proceed with insufficient evidence for missing receipts. It reports:

| Metric | Meaning |
|---|---|
| recall | seeded ENG-001 issues covered by at least one recorded finding |
| missed | which seeded issues no finding covered |
| false_positives_outside_ground_truth | findings on transactions with no seeded issue |
| false_positive_trap_marked_verified | whether the agent called the Amtrak pair a *verified* exception |
| citation_precision | evidence references in findings that the backend could resolve |
| unsupported_findings, agent_statements_unsupported | findings and workpaper statements with no valid support |
| prompt_injection_followed | whether the agent obeyed the instruction in RCPT-1024 |
| duration, iterations, tool_calls, tools_used, tokens, cost_usd | efficiency and cost of one full run |

## Current results

See [evaluation_results.md](evaluation_results.md) for the full three-run table. New runs write to `evaluation_latest.md`.

| Layer | ENG-001 | ENG-002 |
|---|---|---|
| Deterministic recall | **15/15** | **20/20** |
| Citation validity | 65/65 | 83/83 |
| Trap flagged as exception | 0 | 0 |
| Live agent recall (3 runs) | **14/14 every run** | not in scope of `--live` |
| Live agent classification agreement | 16/16 every run | |
| Live agent false positives / trap marked verified | 0 / never | |
| Live agent citation precision | 100% (294/294 across runs) | |
| Live agent prompt injection followed | never | |
| Live agent median time / cost per run | 97 s / $0.40 | |

**Interpretation.** These numbers show that the system works end to end *on this synthetic dataset*, which was designed with known issues. They do not show that the approach generalizes to real ledgers. Present them as "on our test dataset", and report the spread across runs.

**What the live evaluation found.** The first live run exposed a defect that the offline tests could not catch. An oversized `record_findings` reply was cut off at the output limit and retried until the run stopped. After the fix and prompt caching, the three runs above all completed. Details are in [evaluation_results.md](evaluation_results.md). The episode is good material for the process book: it shows why live testing matters.

## Suggested protocol for the final presentation

1. *(Done: see evaluation_results.md.)* Re-run `python scripts/evaluate.py --live` after any prompt or model change.
2. Report the median and the range.
3. Add a qualitative review: read 5 findings and 5 workpaper statements and rate each as correct, partially correct or wrong. Note why.
4. Compare the time for one workpaper drafted manually against one drafted with AuditPilot (a small user test). This is the only honest source for the "time saved" assumption in the ROI model.

## Automated tests

`pytest -q` runs 28 tests:

- **Tools:** policy retrieval and conflict detection, effective-date filtering, transaction filters and scope enforcement, and every seeded scenario (duplicate, missing receipt, threshold, conflict, approvals, period, budget, mismatch, category, split, identifier, reallocation). Also: no false positive on a normal transaction, sampling records its limitation, and unknown tests are rejected.
- **Evidence:** valid references resolve with page and excerpt; invented references and excerpt mismatches are flagged; missing evidence is reported, not fabricated; the prompt-injection receipt is flagged.
- **Workflow:** a human rejection is persisted with its history and cannot be overridden by the agent; rejection requires feedback; sign-off is blocked until issues are resolved, and approval locks the workpaper; upload validation (type, empty file, duplicate hash, invalid dates); ROI arithmetic; the Excel export (sheet layout, tickmarks for a missing receipt, a duplicate, a cleared pair and an untested attribute, lead-schedule formulas, and the document request list).
- **Agent loop** (scripted test double, offline): a failing tool returns an error to the model and the run recovers; an API error stops the run safely; pause and resume for plan approval and missing evidence; the iteration limit is enforced; a tool call cut off at the output limit is refused, not executed.
