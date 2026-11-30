# Meridian Intelligence

**AI-assisted market intelligence with verifiable evidence**

Meridian Intelligence reads a set of market documents together, answers a strategic research question with findings that cite the exact
passages they rest on, and turns the result into a brief that an analyst can check before presenting it.

> **Academic prototype.** Meridian Intelligence is a working prototype built for a business-school market-intelligence project. It is
> not a commercial or production platform: it runs on one machine with SQLite storage, has been used by a small invited team, and its
> outputs are AI drafts that require analyst review.

![Meridian Intelligence Command Center for the Starbucks Grand Synthesis (SBT-07)](docs/images/01-dashboard-command-center.png)

### At a glance

| | |
|---|---|
| **Purpose** | Faster, auditable desk research for consulting-style market questions |
| **Approach** | Claude reads selected documents; every quotation is checked against the source; an analyst approves or rejects each finding |
| **Case study** | Starbucks *Back to Starbucks*, US 2024–2026: five analyses, 18 documents, one Grand Synthesis with three recommendations |
| **Status** | Working academic prototype; case-study findings are AI-generated and **not yet analyst-approved** |
| **Stack** | React + TypeScript, Python + FastAPI, SQLite, Anthropic API (Claude Haiku 5.5) |

---

## The problem

Market-intelligence work means reading analyst reports, company filings, surveys and trade publications side by side, then answering
questions such as *"What is holding back customer visits, and what should the client do?"*. Done by hand this is slow. Done with a
general-purpose AI chat it is fast but hard to trust: claims arrive without sources, conflicts between documents are smoothed over, and
nobody can tell how much of the material was actually read.

Meridian Intelligence keeps the speed of AI reading, makes every claim traceable to a quotation, discloses how much was read, and leaves
the final judgement to an analyst.

## Main features

| | |
|---|---|
| **Cross-source analysis** | Claude reads the selected documents together against one research question and returns findings, patterns, recorded contradictions, company profiles, implications and open questions. |
| **Seven focus areas** | Market trends, competitors, consumer perspective, pricing and positioning, product and customer experience, risks, and strategy. Only the selected areas are analysed and charged. |
| **Citation verification** | Every quotation the model gives is matched against the stored source text. Quotations that do not match are discarded and reported. |
| **Evidence map and coverage** | A network and matrix show which document supports which finding. Coverage figures separate documents indexed, passages actually read by the AI, and documents cited. |
| **Contradiction handling** | A conflict is recorded only between comparable claims (same subject, period, geography and definition). Figures that differ because of revisions or definitions are listed separately. |
| **Evidence Stress Test** | Set documents aside and see, deterministically and without an AI call, which findings keep their recorded support. |
| **Analyst verification** | Every finding stays an unverified draft until an analyst verifies, flags or rejects it. |
| **Grand Synthesis** | Combine several completed analyses, including analyses saved in separate projects, into one consolidated brief. Original citations are carried over and re-checked, and duplicated evidence counts once. No original analysis is re-run or changed. |
| **Intelligence Brief** | An executive visual brief and a complete research report (PDF export) built only from the saved analysis. |
| **Cost control** | The maximum cost is shown and must be confirmed before any paid request, with per-analysis and overall budget limits. |

## What "verified" means here

Meridian Intelligence distinguishes two different kinds of checking. They are easy to confuse, so the interface and this README keep them apart.

| | Citation verification (automated) | Factual validation (human) |
|---|---|---|
| **Question answered** | Do the quoted words actually appear in the cited source passage? | Is the finding true, current, correctly interpreted and relevant? |
| **Who does it** | The software, for every quotation, on every run | An analyst, in Evidence Review |
| **What a pass proves** | The source contains these words | The analyst accepts the claim and its interpretation |
| **What it does not prove** | That the source is right, current, representative or correctly interpreted | — |

A finding can therefore show *"Quotes matched"* and still be *"Needs review"*. Only analyst-verified findings should be presented as confirmed.

---

## How Meridian works

```
1. Source Integration      2. Plan & cost approval      3. Cross-Source Analysis      4. Review & brief
upload PDF/DOCX/TXT/MD  →  focus areas, bounded tasks,  →  Claude reads selected      →  analyst verification,
split into passages        maximum cost shown (free)       passages; citations           stress test, executive
with page references                                       verified and stored           brief, PDF report

                                     5. Grand Synthesis (optional)
                       combine completed analyses into one consolidated brief
```

1. **Source Integration.** Documents are split into citable passages with page or section references.
2. **Planning.** A deterministic, free planner decides which focus areas the question needs, what evidence each area has, and the
   bounded AI tasks and maximum cost. Nothing is sent to the AI until the cost is confirmed.
3. **Analysis.** For large collections only relevance-selected passages are sent to the model (*focused reading*), and the share of
   words read is shown on every view. The model must cite passages verbatim; each quotation is matched against the stored text.
4. **Review.** Findings are drafts. An analyst verifies, flags or rejects each one, and the brief marks every unverified finding.
5. **Grand Synthesis.** Completed analyses of one project, or of matching projects gathered into a consolidated workspace, are combined.
   Their citations are mapped to the same passages and re-verified.

## Architecture: five layers

```
┌───────────────────────────────────────────────────────────────────────────────┐
│ 1. Presentation     React 18 + TypeScript SPA (Vite, Tailwind, Radix, Recharts)  │
│                     dashboards, evidence map, review, brief; charts derived      │
│                     from saved records in the browser (src/lib/visual.ts)        │
├───────────────────────────────────────────────────────────────────────────────┤
│ 2. API & control    FastAPI routes (projects, sources, analysis, workflow,       │
│                     synthesis); cost estimate, approval and budget ledger        │
│                     (budget.py); optional invite-only team mode (auth.py)        │
├───────────────────────────────────────────────────────────────────────────────┤
│ 3. Documents &      extraction.py (PDF, DOCX, TXT, MD → passages)                │
│    retrieval        retrieval.py (relevance selection for focused reading)       │
├───────────────────────────────────────────────────────────────────────────────┤
│ 4. AI workflow      workflow/plan.py (free planner) → tasks.py (bounded tasks)   │
│                     → orchestrator.py (checkpointed runs) → merge.py             │
│                     workflow/synthesis.py, workspace.py (Grand Synthesis)        │
│                     llm/ (Anthropic client, strict output schema, offline mock)  │
├───────────────────────────────────────────────────────────────────────────────┤
│ 5. Evidence, trust  citations.py (verbatim matching), insight_checks.py,         │
│    & storage        trust.py (coverage and read-time checks), analyst reviews;   │
│                     SQLite (db.py), backups and archives                         │
└───────────────────────────────────────────────────────────────────────────────┘
```

- The Anthropic API key lives only in `backend/.env` on the server; the browser never sees it.
- Source documents are treated as untrusted input in the prompt.
- Without explicit configuration the local app runs as an **offline sandbox** that cannot make paid requests.

## Technology

| Layer | Stack |
|---|---|
| Frontend | React 18, TypeScript, Vite, Tailwind CSS, Radix UI, Recharts, custom SVG charts |
| Backend | Python 3.12, FastAPI, SQLite |
| Extraction | PyMuPDF (PDF), python-docx (DOCX), plain text / Markdown |
| AI | Anthropic API, Claude Haiku 5.5 (`claude-haiku-5-5`), structured output validated locally |
| Tests | pytest, offline with mocked model responses (284 tests) |

---

## Case study: Starbucks "Back to Starbucks", US 2024–2026

> **AI-generated, not analyst-approved.** Every finding and recommendation in this section was drafted by Claude Haiku 5.5 inside
> Meridian Intelligence. All citations were automatically matched to their sources, but **none of the 20 findings has yet been reviewed
> or approved by an analyst**. Treat them as an evidence-backed starting point, not as validated conclusions.

The results and screenshots below come from a **real analysis** completed with Meridian Intelligence on 17 November 2026. The
screenshots were taken from the application running locally in offline sandbox mode on a sanitized copy of the saved results. No
analysis was re-run and no result was edited. Internal project identifiers were hidden in one screenshot, and the source-document
reading panel was cropped out of another. The source documents themselves are not included in this repository.

### Research design

The project studied Starbucks' *Back to Starbucks* turnaround in the US coffee-shop market. Five separate analyses were run, each with
its own research question, focus area and set of seven documents, and then combined into one Grand Synthesis (workspace **SBT-07**).

| | Perspective | Focus area | Verified findings |
|---|---|---|---|
| A1 | Consumer preferences, motivations and satisfaction | Consumer perspective | 4 |
| A2 | Pricing and value positioning | Pricing & positioning | 4 |
| A3 | Product offering and coffeehouse experience | Product & customer experience | 4 |
| A4 | Starbucks vs Dutch Bros vs McDonald's | Competitors | 0 findings · 3 company profiles |
| A5 | Market trends reshaping US coffee shops | Market trends | 8 |

*"Verified findings" means findings whose citations matched the source text, not analyst-approved findings.*

The 18 documents combined in SBT-07 include public company filings and earnings releases (Starbucks, Dutch Bros, McDonald's),
restaurant-industry trend reports, a customer-satisfaction index, and a November 2025 report on Starbucks customer and worker surveys
published by the Strategic Organizing Center, a labour-affiliated advocacy organisation.

![Combining the five completed analyses into a Grand Synthesis](docs/images/03-analysis-setup-five-perspectives.png)

### What the evidence says (AI-generated)

The synthesis returned 20 findings. Paraphrased, the main threads are:

- **Service speed is the clearest brake on visits.** In survey results reported by the advocacy report above, about a third of customers
  who had experienced problems said long waits made them visit less often, and a majority said more staff would make them more likely to
  visit (a stated intention, not observed behaviour). Wait-time complaints were reported as largely unchanged between January 2024 and
  August 2025. The analysis itself notes that the survey's sponsor, sample size and method are not stated in the passages it read.
- **Value is under pressure.** Industry reports rank value for money among the top reasons diners choose a restaurant, and value
  promotions weigh heavily in delivery, drive-thru and takeout choices. Starbucks' own filings note a history of menu price increases
  and the risk that weaker spending shifts demand to cheaper options.
- **Company claims and customer evidence diverge.** Starbucks describes its store refreshes as low-cost and quick to complete, and a
  worker survey reports new store mandates as widely implemented, yet customer-reported wait times had not improved over the same period.
- **Financial recovery is visible but unexplained.** Starbucks' filings show comparable transactions falling in fiscal 2024 and 2025,
  then US comparable sales rising in fiscal 2026. The analysis does not identify what drove the rebound.

![Finding F1 with its verified source citation, awaiting analyst review](docs/images/05-finding-with-verified-citation.png)

![Evidence relationship network: documents, findings and themes](docs/images/06-evidence-network.png)

### Evidence quality: what was and was not established

| Measure | Result |
|---|---|
| Documents analysed | 18 of 18 (8 cited by findings) |
| Focused reading | The AI read 27 of 3,854 passages, 0.9% of 305,918 words, from 12 documents |
| Citations | 46 quotations, all matched exactly in the source text; 0 rejected |
| Corroboration | All 20 findings rest on a single supporting document; 0 findings supported by two or more |
| Contradictions | 0 recorded between comparable claims; 2 figure differences explained by different periods or definitions |
| Competitor benchmark | 3 companies profiled; no like-for-like comparison could be verified |
| Analyst review | **0 of 20 findings reviewed.** All findings are AI-drafted and not yet analyst-approved |
| AI cost of the synthesis | US$0.011 (Claude Haiku 5.5) |

![Cross-Source Analysis overview with coverage and review status](docs/images/04-cross-source-overview.png)

![Contradiction overview and definition differences](docs/images/07-contradictions-and-definition-differences.png)

### Grand Synthesis: three recommendations (AI-generated, not analyst-approved)

| # | Recommendation | Priority · horizon | Rests on |
|---|---|---|---|
| R1 | **Prioritise staffing and drive-thru throughput to shorten customer waits.** Pilot added staffing and process changes in a sample of stores and track wait times and visits against the January 2024 baseline. | High · near term | F1, F2, F3, F9, F10 |
| R2 | **Test value-led offers that do not depend on further menu price rises.** Run controlled promotional tests in off-premises channels and compare them with the current price-led approach. | Medium · mid term | F4–F8 |
| R3 | **Measure whether store refreshes and new mandates change the in-store experience.** Set store-level wait-time and experience measures and compare refreshed stores with comparable stores that were not refreshed. | Medium · near term | F3, F11, F12 |

Each recommendation rests on findings that have not been approved by an analyst. Before acting, the analysis itself calls for a second
independent source on US wait times, a dated US-specific source for price history, and independent store-level measurement of the
refresh programme.

![Intelligence Brief: executive takeaway for SBT-07](docs/images/08-grand-synthesis-brief.png)

![Grand Synthesis: the three strategic recommendations](docs/images/09-grand-synthesis-recommendations.png)

### Lessons from the case study

- **The citation layer worked as intended.** All 46 quotations were found in their sources, and no claim appeared without a reference.
- **Breadth was the binding constraint.** Focused reading covered under 1% of the words, every finding relied on one document, and the
  competitor benchmark found no comparable metrics. More, and more comparable, sources would be needed to raise confidence.
- **Source balance matters.** The strongest consumer evidence comes from a labour-affiliated advocacy report; an independent customer
  dataset would be the first addition before presenting these conclusions to a client.
- **Set questions per analysis.** The question text stored for A2 is the market-trends question, although the analysis ran the pricing
  focus area, so the combined synthesis question repeats the trends wording. The results are unaffected.
- **Analyst review is the remaining step.** The findings are ready for review in Evidence Review; none has been approved yet.

### Interface: Intelligence Library

Every saved analysis with its focus areas, reading coverage, citation count, model and recorded cost. Opening one only reads it.

![Intelligence Library with the saved Starbucks analyses](docs/images/02-intelligence-library.png)

Further interface screens (Research Launchpad, Source Integration, Evidence Stress Test and others) are shown with **synthetic demo data**
in [`docs/images/demo-synthetic`](docs/images/demo-synthetic/README.md).

---

## Local development

Requirements: Python 3.12, Node.js 20+.

```bash
# Backend
cd backend
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env              # then edit backend/.env (see below)
.venv/bin/uvicorn app.main:app --port 8000

# Frontend (second terminal, repository root)
npm install
npm run dev                       # http://localhost:5173, proxies /api to :8000
```

Without `MERIDIAN_LOCAL_LIVE_AI=true` the local app runs as an **offline sandbox**: only the mock provider is available and no paid
request can be made. Synthetic sample documents are in `backend/samples/`.

### Configuration

All settings live in `backend/.env`, which is git-ignored. Copy `backend/.env.example` and fill in your own values; never commit the
real file. Variable names keep the project's original `MERIDIAN_` prefix.

| Variable | Purpose |
|---|---|
| `ANTHROPIC_API_KEY` | Your Anthropic key (required for live analysis) |
| `MERIDIAN_LOCAL_LIVE_AI` | `true` enables paid analysis in the local app; otherwise offline sandbox |
| `MERIDIAN_BUDGET_USD` | Total spend the installation may commit |
| `MERIDIAN_MAX_COST_PER_ANALYSIS_USD` | Refuse an analysis whose maximum cost is higher |
| `MERIDIAN_MAX_INPUT_TOKENS` / `MERIDIAN_MAX_OUTPUT_TOKENS` | Prompt and output limits |
| `MERIDIAN_TEAM_ADMINS` | Team mode: comma-separated administrator emails |
| `MERIDIAN_SMTP_*`, `MERIDIAN_MAIL_FROM` | Team mode: mail server for sign-in codes (use an app password) |

The budget is a **local safeguard, not an Anthropic billing cap**: also set a spend limit in the Anthropic Console.

## Testing

```bash
cd backend && .venv/bin/python -m pytest -q tests   # 284 tests, offline, no network or paid requests
npm run typecheck                                    # TypeScript
npm run build                                        # production build
```

---

## Limitations

- **Prototype, not a product.** Single-machine SQLite storage, local file uploads, no horizontal scaling and no formal security audit.
- **Citation checks are lexical.** They confirm that the quoted words exist in the source, not that the claim is true, current or correctly interpreted.
- **Focused reading.** For large collections only relevance-selected passages reach the AI (0.9% of words in the case study); this is disclosed on every view.
- **AI drafts.** Findings, implications and recommendations are generated by a language model and require analyst review.
- **Provenance is not tracked.** Two reports repeating one study count as two documents: *distinct*, not necessarily *independent*.
- **No market time series.** Numbers are not extracted from free text to plot trends.
- **Scanned PDFs** need OCR beforehand; pages without extractable text are flagged.
- **English-first** prompts and keyword selection. AI output quality above 25 documents per project has not been validated.

## Future improvements

- Source provenance and independence tracking, including a publisher-type label (company, industry body, advocacy group, media).
- Broader reading for synthesis runs, so that cross-document corroboration can be established rather than single-source findings.
- Structured extraction of comparable metrics to enable like-for-like competitor benchmarks.
- Analyst workflow features: assignment, second-reviewer sign-off and an audit trail exported with the brief.
- Multi-user deployment on a managed database, with encrypted off-machine backups.
- OCR for scanned documents and multilingual prompts.

## Status

Academic prototype, under active development. Not affiliated with, sponsored or endorsed by Anthropic or Starbucks. Company names are
used only to describe publicly reported information analysed in the case study.
