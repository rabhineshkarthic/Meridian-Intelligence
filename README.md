# Meridian Intelligence

**AI-Powered Market Intelligence & Decision Support Platform**

Meridian Intelligence reads a set of market documents together, answers a strategic research question with findings that cite the exact
passages they rest on, and turns the result into an evidence-backed brief an analyst can verify before presenting it.

> **Prototype.** Meridian Intelligence is a research prototype built for a business-school consulting project. It is not a production service.
> All screenshots below show the real application running locally on **synthetic documents about fictional companies**.

![Meridian Intelligence Research Launchpad](docs/images/research-launchpad.png)

---

## The problem

Market intelligence work means reading analyst reports, earnings calls, surveys and news side by side, then answering questions such as
*"How is competition changing, and what should our client do?"*. Done by hand this is slow; done with a generic AI chat it is fast but
hard to trust: claims arrive without sources, contradictions between documents are smoothed over, and nobody can tell how much of the
material was actually read.

## What Meridian Intelligence does

| | |
|---|---|
| **Cross-source analysis** | Claude reads the selected documents together against one research question and returns findings, patterns, contradictions, company comparisons, implications and open questions. |
| **Verified citations** | Every quotation is matched against the extracted source text. Unmatched quotations are discarded and reported; findings without verified support are flagged. |
| **Evidence mapping** | An interactive network and heatmap show which document supports, contradicts or adds context to which finding. |
| **Contradiction detection** | Conflicts are recorded only between comparable claims (same subject, period, geography and definition), with both original quotations. |
| **Evidence Stress Test** | Set documents aside and see, deterministically, which findings keep their recorded support. No AI call. |
| **Analyst verification** | Every finding stays a draft until an analyst verifies, flags or rejects it; decisions are stored per analysis run. |
| **Intelligence Brief** | An executive visual brief and a complete research report (PDF export) built only from the saved analysis. |
| **Cost control** | The exact maximum cost is shown and confirmed before any paid request, with per-analysis and overall budget limits. |

## Workflow

```
Source Integration  →  Cross-Source Analysis  →  Evidence Stress Test  →  Intelligence Brief
  upload & extract       findings + citations      what-if on sources       visual brief / full report
```

---

## Interface

### 1. Source Integration
Uploads are extracted into citable passages. The coverage view separates what was **indexed**, what was **sent to the AI** and what is
**cited**, so a document is never presented as analysed when it was not.

![Source Integration with source coverage](docs/images/source-integration.png)

### 2. Cross-Source Analysis: overview
Headline counts (findings, documents analysed, agreements, recorded contradictions, evidence gaps, review progress), findings per theme
and the priority insights. Every number counts saved records of the analysis; nothing is estimated or scored.

![Cross-Source Analysis overview](docs/images/cross-source-analysis.png)

### 3. Evidence relationship network
Documents → findings → themes, joined only by recorded relationships. Select a finding to highlight its documents, select a line to open
the exact quotation, filter by theme or review status.

![Evidence relationship network](docs/images/evidence-network.png)

### 4. Competitor comparison
Companies against the comparison dimensions the analysis found evidence for. Each populated cell carries a short signal and its source;
anything without quotation-backed evidence is shown as *Insufficient evidence* rather than guessed.

![Competitor comparison matrix](docs/images/competitor-comparison.png)

### 5. Contradiction overview
Recorded conflicts only, grouped by the documents involved, with the AI's summary of each claim and the original quotation underneath.

![Contradiction overview](docs/images/contradiction-overview.png)

### 6. Evidence Stress Test
Here document D1 is set aside: five findings drop from two supporting documents to one. The test recounts the saved citations in the
browser; it never re-runs the AI and never claims a finding has become false.

![Evidence Stress Test](docs/images/evidence-stress-test.png)

### 7. Intelligence Brief: executive visual view
Executive takeaway, priority insights with their evidence support and review status, strategic implications, key risks and evidence
gaps. The complete research report (all findings, quotations, contradictions and limitations) is one click away and is what the PDF
export contains.

![Intelligence Brief, executive visual view](docs/images/intelligence-brief.png)

### 8. Command Center
A quick decision dashboard: takeaway, key insights, evidence coverage, findings per theme and the company comparison.

![Command Center](docs/images/command-center.png)

### 9. Analysis complete
Shown only after the run is saved: what was read, verified citations, recorded contradictions and the cost Anthropic reported.

![Analysis complete screen](docs/images/analysis-complete.png)

---

## How evidence citations work

1. Documents (PDF, DOCX, TXT, Markdown) are split into passages with page or section references.
2. The model must cite passages verbatim: `"D2-14 | supports | quotation"`.
3. Each quotation is matched against the stored passage text (typography-tolerant, never paraphrase). Non-matching quotations are
   discarded and listed in the run's validation report.
4. A finding's **evidence basis** counts distinct documents with a verified supporting quotation. There are no numeric confidence scores.
5. A match proves the words appear in the source, not that the interpretation is right, which is why findings stay drafts until an
   analyst reviews them.

## How the Evidence Stress Test works

For a chosen set of excluded documents, each finding is re-classified from its saved citations alone:

| Category | Meaning |
|---|---|
| Multiple distinct documents retained | Two or more included documents still support it |
| Single supporting document retained | Exactly one included document supports it |
| No recorded support remaining | No included document has a recorded supporting quotation (not evidence that it is false) |
| Conflicting evidence remains | An included document has a verified contradicting quotation |

The scenario lives in the URL (`?exclude=D1`), is never saved and can be previewed inside the brief.

---

## Technology

| Layer | Stack |
|---|---|
| Frontend | React 18, TypeScript, Vite, Tailwind CSS, Radix UI, Recharts, custom SVG charts |
| Backend | Python 3.12, FastAPI, SQLite |
| Extraction | PyMuPDF (PDF), python-docx (DOCX), plain text / Markdown |
| AI | Anthropic API, Claude Haiku 5.5 (`claude-haiku-5-5`), structured output validated locally |
| Tests | pytest (offline, mocked model responses) |

## Architecture

```
Browser (React SPA) ──/api──▶ FastAPI ──▶ Anthropic API
                                │
                                ├─ extraction.py   documents → passages
                                ├─ retrieval.py    relevance selection for large collections
                                ├─ pipeline.py     run orchestration, citation verification, evidence storage
                                ├─ citations.py    verbatim quotation matching
                                ├─ budget.py       cost estimate, reservation and spending ledger
                                ├─ view.py         stored records → frontend project shape
                                └─ db.py           SQLite schema
```

- The API key lives only in `backend/.env` on the server; the browser never sees it.
- `src/lib/visual.ts` and `src/lib/stressTest.ts` derive every chart and the Stress Test from saved records in the browser.
- An invite-only team mode adds email sign-in codes, per-member analysis allowances and a shared workspace.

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
real file. Variable names keep the project's original `MERIDIAN_` prefix for compatibility.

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
cd backend && .venv/bin/python -m pytest -q tests   # 166 tests, offline, no network or paid requests
npm run typecheck                                    # TypeScript
npm run build                                        # production build
```

---

## Known limitations

- **Prototype.** Single-machine SQLite storage, local file uploads, no horizontal scaling.
- **Provenance is not tracked.** Two reports repeating one study count as two documents: *distinct*, not necessarily *independent*.
- **Focused reading.** For very large collections only relevance-selected passages are sent to the AI; this is disclosed on every view.
- **Citation checks are lexical.** They confirm the quoted words exist, not that the interpretation is correct.
- **No market time series.** Meridian Intelligence does not extract numbers from free text to plot trends.
- **Scanned PDFs** need OCR beforehand; pages without extractable text are flagged.
- **English-first** prompts and keyword selection.
- The PDF export contains the complete research report; the executive visual brief is on-screen only.
- Some internal identifiers (environment variables, storage keys) keep the original project codename *Meridian*.

## Status

Academic prototype, under active development. Not affiliated with Anthropic.
