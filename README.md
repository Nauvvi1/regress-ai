# RegressAI

API regression testing with OpenMinion SDK 0.1.25. An AI agent selects checks for a given investigation goal; a Python QA engine executes them, compares releases and records the actual HTTP evidence. Built for [Cortensor Hackathon #5](https://docs-v2.cortensor.network/ecosystem/hackathon-5/).

**Contest notes:** [Building Blocks Tested](BUILDING_BLOCKS_TESTED.md) · [What We Learned](WHAT_WE_LEARNED.md)

## Run locally

Python 3.12. From the repository root:

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt -r requirements-dev.txt
cp .env.example .env
python -m pytest -q
python -m uvicorn app:app --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000. Deterministic QA requires no API key. To enable AI, set `REGRESSAI_PROVIDER=groq` and `GROQ_API_KEY` in `.env`, then restart the server. Keep `.env` private. For repeated local tests, adjust `REGRESSAI_IP_COOLDOWN_SECONDS`, `REGRESSAI_IP_DAILY_LIMIT` and `REGRESSAI_GLOBAL_DAILY_LIMIT` as needed.

## Working example

1. Select the demo e-commerce environment (v2 against v1).
2. Select AI investigation, Extended, Business logic and start the run.
3. Inspect Findings and Agent trace, then export the JSON report. Results depend on the checks selected by the model.

[Recorded example A07](evidence/research/final/reports/A07.json): the SDK tool selected four business checks; all four exposed seeded regressions. [D01](evidence/research/final/reports/D01.json) is the deterministic example: 12 checks, 45 requests, seven confirmed findings and coverage of all eight API operations.

## How it works

```mermaid
flowchart TD
  A[Goal and check budget] --> B[OpenMinion Agent]
  B --> C[run_checks tool]
  C -->|Checks executed| E[QA engine]
  C -->|No checks; time remains| D[SDK typed CheckPlan]
  D -->|Validate IDs and budget| E
  E --> F[Versioned API fixture]
  F --> G[Reference comparison and failure replay]
  G --> H[Report with HTTP evidence]
```

The agent chooses from a predefined catalog (Quick: up to 2 checks; Standard: 3; Extended: 4). If the first SDK turn returns without verified checks, one additional SDK turn can return a typed plan. The application validates that plan and executes it, recording `sdk_structured_plan` rather than `sdk_tool`. Model prose cannot create findings. Deterministic mode runs the full catalog without a model.

The web app is stateless: each cloud run uses temporary SDK configuration, workspace and SQLite state; the fixture is isolated per run, and history is browser-local. The hosted edition supports the built-in fixture and a bounded public Custom API mode (see below). Source: [`cloud_worker.py`](regressai/cloud_worker.py), [`engine.py`](regressai/engine.py), [`serverless.py`](regressai/serverless.py).

## Evaluation

14 December 2026 · OpenMinion 0.1.25 · Groq `qwen/qwen3.8-27b` · Python 3.12 on macOS x86_64 · measured commit `6c1916e15e3aedcdd814ae6c41fad66ea5e3aa4f`.

| Measure | Observed result |
|---|---:|
| Deterministic seeded defects detected | 7/7 |
| Clean deterministic control | 12/12 checks passed |
| Live AI investigations completed with verified checks | 8/8 |
| Direct SDK tool / typed-plan recovery | 6 / 2 |
| Distinct seeded defects selected and confirmed by AI | 6/7 |
| Clean AI control | 4/4 selected checks passed |
| AI checks / fixture requests | 29 / 111 |
| LLM calls / reported tokens | 32 / 80,960 |
| AI wall time, median (range) | 36.9 s (11.3-63.0 s) |
| Pytest (Groq and OpenRouter configurations) | 31/31 each |

![Investigation outcomes](evidence/research/results.svg)

### Recorded runs

| Run | Goal / depth | Execution | Checks | Findings | Seconds |
|---|---|---|---:|---:|---:|
| [A01](evidence/research/final/reports/A01.json) | Contracts / Quick | Plan | 2 | 0 | 14.2 |
| [A02](evidence/research/final/reports/A02.json) | Contracts / Standard | Tool | 3 | 1 | 63.0 |
| [A03](evidence/research/final/reports/A03.json) | Contracts / Extended | Tool | 4 | 0 | 38.6 |
| [A04](evidence/research/final/reports/A04.json) | Lifecycle / Extended | Tool | 4 | 3 | 36.5 |
| [A05](evidence/research/final/reports/A05.json) | Validation / Extended | Plan | 4 | 2 | 11.3 |
| [A06](evidence/research/final/reports/A06.json) | Explore / Extended | Tool | 4 | 1 | 37.4 |
| [A07](evidence/research/final/reports/A07.json) | Lifecycle / Extended (repeat) | Tool | 4 | 4 | 36.2 |
| [A08](evidence/research/final/reports/A08.json) | Contracts / Extended (clean) | Tool | 4 | 0 | 45.0 |

The deterministic repeat [D03](evidence/research/final/reports/D03.json) found the same seven defects. [D04](evidence/research/final/reports/D04.json) compared v2 with itself: seven existing failures, zero new regressions. AI did not select the stock-limit scenario; the other six seeded defects were confirmed across the seven broken-release AI runs.

## Reproduce and inspect the evidence

With dependencies installed and Groq configured, stop the development server and run:

```bash
python evidence/research/verify_evidence.py
python evidence/research/final/collector.py --pause 90
```

The verifier checks 91 recorded evidence hashes. The 28 source hashes describe the measured v0.2.7 commit; `--source` is intended for that historical checkout, not later releases. The collector runs the actual `/api/runs` route through FastAPI TestClient using fresh fixtures, real provider requests, a clean control and 90-second pauses after AI runs. It records reports, checks, configuration and source hashes. Keep unsuccessful and skipped trials; provider quota can interrupt a new collection.

| Evidence | Files |
|---|---|
| Final evaluation | [CSV](evidence/research/final/summary.csv) · [Aggregate](evidence/research/final/aggregate.json) · [Protocol](evidence/research/final/plan.json) · [Environment](evidence/research/final/manifest.json) |
| Full clean control | [D02](evidence/research/final/reports/D02.json) |
| Automated tests | [Groq XML](evidence/research/final/tests/groq.xml) · [OpenRouter XML](evidence/research/final/tests/openrouter.xml) |
| Earlier application failures | [Baseline CSV](evidence/research/baseline/summary.csv) |
| SDK diagnostics | [Direct provider and SDK](evidence/research/diagnostic/summary.json) · [Argument encoding](evidence/research/matched/summary.json) · [Shortlisting](evidence/research/shortlisting/summary.json) |
| Evidence provenance | [Archive hashes](evidence/research/archive_provenance.json) |

### Limitations

The model is real, but HTTP evidence comes from an isolated fictional ASGI API with known seeded defects. This evaluates model-directed check selection, not discovery of unknown vulnerabilities. The eight AI runs are a small sample; the clean AI control covers only four selected checks. The two pytest profiles execute the same suite, with mocks where appropriate; OpenRouter was not live-tested. SDK-reported token usage is not a billing export. See [What We Learned](WHAT_WE_LEARNED.md) for SDK failure cases and feedback.

## Deployment

The public edition is designed for Vercel Hobby. Import the repository using the FastAPI preset and Python 3.12; confirm the function duration configuration. Set `REGRESSAI_PROVIDER=groq`, `GROQ_API_KEY`, `UPSTASH_REDIS_REST_URL` and `UPSTASH_REDIS_REST_TOKEN` in Vercel environment variables. Suggested initial limits: `REGRESSAI_IP_DAILY_LIMIT=4`, `REGRESSAI_GLOBAL_DAILY_LIMIT=10`, `REGRESSAI_IP_COOLDOWN_SECONDS=240`. Redeploy, check `/api/config`, then run deterministic and real AI investigations; confirm cooldown rejection and report exports. No live Vercel or Redis validation is claimed by this local evaluation.

### Custom API (v0.2.12)

[Hosted workspace](https://regress-ai-one.vercel.app/). Enter the public HTTPS base URL for an API you are authorized to test, an optional reference base URL, and a relative OpenAPI JSON path (default `/openapi.json`). Choose Deterministic QA or AI investigation. The deterministic mode checks up to eight eligible concrete GET operations; AI uses OpenMinion to select up to two, three or four checks via a typed plan, with one bounded text-plan recovery validated against the same catalog. If neither plan validates, the application performs deterministic checks from that catalog within the requested depth and labels the result `deterministic_fallback` (not an AI-selected run). Responses are evaluated against the target's documented JSON schema, including the reference release when supplied. No request bodies or external credentials are accepted. The SDK receives only candidate path labels, not response bodies or hostnames. No POST, path parameters or query generation is supported in this public mode. Only a bounded subset of response schemas is supported; unsupported or failed network checks are reported as skipped, not invented findings. Failed assertions are repeated before confirmation.

External requests use public IPv4 DNS pinning, verified TLS with the original hostname, no proxies or redirects, 512 KiB response and 256 KiB spec limits, with redacted report bodies capped at 12 KiB each, and a maximum of 25 external requests per run including discovery. The existing Redis quota protects both modes of Custom API as well as demo AI. Demo Deterministic QA is unaffected. Browser history and report export can include public response evidence; do not test sensitive data. This is a bounded QA demonstration, not an unrestricted API scanner or a security audit. Starting an investigation is a declaration that the user is authorized to test the selected APIs; it is not independent proof of ownership.

The v0.2.7 evaluation above is preserved as historical evidence. v0.2.8 adds isolated transport, admission, schema and SDK-plan tests (72 tests total, including the original 31). Those tests use controlled fixtures and mocks. A live Vercel run discovered five GET operations in FakeRESTApi but failed before executing checks. v0.2.9 adds stage-specific SDK diagnostics and one bounded plan retry. Three additional recovery and diagnostic tests bring the local suite to 75 tests. A subsequent live run failed twice with AgentOutputValidationError. v0.2.10 replaces the identical retry with a bounded SDK text-plan recovery; unknown, duplicate or out-of-budget IDs and prose are rejected. The selection path is recorded separately from typed output. A subsequent live run rejected both the typed and text plans. v0.2.11 accepts independently validated exact SDK selections and adds a clearly labeled deterministic fallback if no valid selection is returned, including provider errors. A live v0.2.11 report verified AI selection and external HTTPS responses, but skipped all selected checks: parameterized JSON media types were not recognized and one response exceeded 32 KiB. v0.2.12 recognizes parameterized JSON media types and bounds full-body validation separately from redacted report previews. Conflicting equally ranked media variants are skipped. The new deployment still requires live verification. The separate local edition (`python -m regressai.launch`) remains available for explicitly configured targets.

### Demo AI recovery (v0.2.13)

The December 15 hosted reports show a completed external investigation (3/3 checks passed, 60% eligible GET coverage) and a demo investigation with no tool execution followed by an SDK typed-output validation error. Demo AI now has a bounded short-ID structured plan and text-plan recovery, plus a clearly labeled deterministic fallback within the requested depth if no SDK selection validates. Provider rate limits stop further SDK attempts. A complete fixture batch remains required; no model claims count as findings. Regression tests reproduce both SDK failures with stubs; live provider behavior in v0.2.13 is not yet verified. Historical v0.2.7 evidence is unchanged.
