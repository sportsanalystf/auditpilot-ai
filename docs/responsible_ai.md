# Responsible AI and security

This page maps the product's safeguards to the risks identified in the team's consequence-scanning exercise and the P4 brief.

| Risk | What could go wrong | Safeguard in the prototype |
|---|---|---|
| Hallucinated evidence | The agent cites a policy section or receipt that does not exist | Every reference is resolved by `validation.py`, and quoted excerpts are checked against the source. Unsupported AI statements block sign-off. Citations open the real source page. |
| Wrong arithmetic | The model miscalculates an overrun or a nightly rate | All calculations are in deterministic Python tests and reconciliations. The agent only interprets the results. |
| Over-reliance and automation bias | Auditors rubber-stamp AI output | Every AI statement is labeled. Each section must be accepted individually. Sign-off requires an attestation. Findings start as *pending*, and potential exceptions are worded as leads, not conclusions. |
| Unfair accusation | A potential exception is treated as misconduct | The classification vocabulary separates *potential* from *verified*. The prompt reminds the model that a flag is not proof of fraud. Management responses are captured. |
| Agent overriding humans | The agent re-records a finding the auditor rejected | `record_findings` leaves human-decided findings unchanged. Reassessment updates the explanation only. History is versioned in `finding_versions`. |
| Policy misapplication | A superseded or not-yet-effective policy is applied | Retrieval returns effective dates and flags out-of-period versions. Conflicting rules force an auditor decision, which the tests then apply. |
| Prompt injection | A document instructs the agent to suppress findings | Documents are flagged at intake, tool results carry warnings, and the system prompt says to treat all content as data. The live evaluation measures whether the agent obeyed the injected instruction. |
| Runaway cost or loops | The agent loops or spends excessively | Iteration and tool-call limits, cancellation, per-run token and cost tracking, and a usage page. |
| Data leakage | Sensitive data is sent to third parties or the key is exposed | Retrieval runs locally, and only snippets the agent requests go to the API. The key is kept server-side, redacted in logs and git-ignored. Demo data is fictional. |
| Scope creep | The agent reads another department's data | `load_scope` enforces department and period in every data tool. |
| Accountability | Nobody knows who decided what | `audit_log` records every action with before/after values. Sign-offs carry names and timestamps. Approved workpapers are immutable, and changes require a new revision. |

## What the prototype does **not** do

- It is not authenticated. Demo roles are selected in the browser and sent as headers.
- It has no encryption at rest, data retention controls or tenant isolation.
- It makes no claim of SOC 2, ISO 27001, GLBA or other compliance.
- The deterministic tests are not validated on real organizational data.
- It provides no legal or professional audit opinion. The workpaper is a draft for qualified auditors.

## API key handling

- `ANTHROPIC_API_KEY` is read from `backend/.env` (git-ignored) or the environment.
- The frontend never receives it. You can confirm this: `grep -r "sk-ant" frontend/dist` returns nothing.
- `config.redact()` masks keys in any logged error.
- **Any key that was ever shared in a chat, a document or a repository should be revoked in the Anthropic Console and replaced.**
