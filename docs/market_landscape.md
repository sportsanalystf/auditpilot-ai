# Market landscape: who already does this, and where AuditPilot fits

The P3 feedback asked us to "look into similar products as some form of this idea might already exist." It does. Agentic AI for audit became a mainstream product category in 2026. This page lists what exists (checked in December 2026, with sources), what that means for us, and where we think a smaller product can still win.

## What the large firms and vendors have shipped

| Who | What | When | What the agents do | Human role (their words) |
|---|---|---|---|---|
| **Deloitte** | Connected agentic intelligence in **Omnia**, its global audit platform | Announced June 24, 2026 | Data extraction, evidence analysis, drafting documentation and preliminary conclusions for auditor review | Positioned as "human-led" |
| **EY** | Enterprise-scale agentic AI in **EY Canvas** | Announced April 2026 | Agents across the audit, rolling out to all phases; Canvas covers about 160,000 engagements and 130,000 professionals | Auditors direct and review |
| **KPMG** | **KPMG Clara intelligence (KCi)**, US launch | November 17, 2026 | Drafts preliminary risk considerations and first-pass documentation; coordinates milestones and **information requests**; analyzes 100% of transactions in selected areas; supports control testing and sample evaluation | "Auditor judgment cannot be automated." Outputs are traced and corroborated before they enter the system of record |
| **Caseware** | **Verity**, an AI layer for Caseware's audit software | May 2026; **Verity for Excel** and **AI-first Client Requests** on September 9, 2026 | Disclosure checklist, document intelligence and risk suggestion agents. Verity for Excel generates workpapers and automates tests inside Excel. A Response Validation Agent checks client (PBC) submissions | "The decision to accept a submission always rests with the auditor" |
| **Fieldguide** | Agentic audit and advisory platform for CPA firms | $75M Series C led by Goldman Sachs Alternatives, 2026 | Engagement automation for audit and advisory firms | Practitioner review |
| **Optro** (formerly AuditBoard) | GRC and internal audit platform, renamed March 9, 2026 | 2026 | An "agentic" system for internal audit, risk and compliance teams | Practitioner review |

Other products we looked at in Phase 1 occupy narrower slots: **DataSnipper** (linking evidence into Excel workpapers), **MindBridge** (risk scoring of 100% of transactions), **Wolters Kluwer TeamMate+** (internal audit management), **Thomson Reuters CoCounsel Audit** (research and document review for audit teams) and **Midship** (SOX control-testing agents).

## What this means for us

1. **The idea is validated, and the giants are not our customers.** Deloitte, EY and KPMG each built their own platform. They are the benchmark for what a credible audit agent looks like, not buyers. Our pitch should not say "PwC or Deloitte will buy this."
2. **Every serious product says the same thing about humans.** Agents draft; auditors review, decide and sign. AuditPilot's design matches this, and we can show it working rather than asserting it.
3. **Features we built are not unique on their own.** KPMG's agents coordinate information requests, Caseware's validate client submissions and work inside Excel, and several products analyze 100% of a population. We do not claim any competitor lacks these.

## Where a smaller product can win

**Customer.** Organizations that run frequent, document-heavy compliance testing but do not own a Big 4 platform:

- **Internal audit teams in higher education**, the domain of our prototype: travel and expense, procurement card, research grant expenses. Universities are audited against their own policies and against sponsor rules.
- **Grant compliance and sponsored-research offices** (federal Uniform Guidance cost principles).
- **Mid-size and regional CPA firms** doing single audits, nonprofit and public-sector work.
- **Healthcare and public-sector internal audit**: policy-driven testing with high documentation standards.

**What we would compete on, all of which the prototype demonstrates and measures:**

| Claim | Evidence in this repo |
|---|---|
| Every citation is resolved against a real record before sign-off; an unverified citation blocks sign-off | `app/tools/validation.py`; sign-off checks in `app/tools/workpaper.py`; 294/294 citations verified across 3 live runs |
| The model never does arithmetic: tests and totals are deterministic code | 11 tests in `app/tools/audit_tests.py`; the Excel lead schedule uses formulas |
| Conflicting policies are escalated to the auditor, not resolved by the model | `request_human_input`; the lodging-cap conflict in the demo |
| The agent can't overrule a human decision, and it says when it can't verify one | The T-1014 reassessment in the demo video |
| Published, repeatable evaluation | `scripts/evaluate.py --live`; [evaluation_results.md](evaluation_results.md) |
| Measured cost: about $0.40 of API usage per full engagement audit | API usage screen; evaluation runs |
| Works with what the team already uses: Excel testing workpaper, Word and PDF reports | `GET /api/audits/{id}/workpaper/export?format=xlsx` |

**What we would need to prove next.** A pilot on anonymized real expense data from one university department, measured against the auditor's own workpaper for the same population. The synthetic dataset shows the system works end to end, not that it generalizes.

## Sources

- [Deloitte unveils connected agentic intelligence in Deloitte Omnia (June 24, 2026)](https://www.deloitte.com/global/en/about/press-room/unveils-connected-agentic-intelligence-omnia-advance-audit-assurance.html)
- [EY launches enterprise-scale agentic AI to redefine the audit experience (April 2026)](https://www.ey.com/en_us/newsroom/2026/04/ey-launches-enterprise-scale-agentic-ai-to-redefine-the-audit-experience-for-the-ai-era)
- [KPMG unveils next era of AI-enabled, human-assured audit with US launch of KPMG Clara intelligence (Nov 17, 2026)](https://kpmg.com/us/en/media/news/kpmg-unveils-next-era-of-ai-enabled-human-assured-audit-with-us-launch-of-kpmg-clara-intelligence.html)
- [Caseware launches Verity to bring workflow-native AI agents into assurance engagements](https://www.caseware.com/news/caseware-launches-verity-to-bring-workflow-native-ai-agents-directly-into-assurance-engagements)
- [Caseware puts agentic AI inside the audit (CPA Practice Advisor, Sept 9, 2026)](https://www.cpapracticeadvisor.com/2026/09/09/caseware-puts-agentic-ai-inside-the-audit/189912/)
- [Fieldguide growth equity investment (Goldman Sachs Asset Management, 2026)](https://am.gs.com/en-us/advisors/news/press-release/2026/fieldguide-growth-equity)
- [AuditBoard is now Optro (CPA Practice Advisor, March 9, 2026)](https://www.cpapracticeadvisor.com/2026/03/09/auditboard-is-now-optro/179518/)
