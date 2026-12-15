# RegressAI

RegressAI is an API regression testing tool built with OpenMinion SDK 0.1.25 for Cortensor Hackathon #5. It compares API releases, detects defects and provides HTTP evidence for each finding.

**[Live Demo](https://regress-ai-one.vercel.app/)** | **[Demo Video](https://www.youtube.com/watch?v=-l-TpN-QEj4)**

## Features

- **Deterministic QA** - runs a predefined regression suite against two demo API releases.
- **AI Investigation** - uses OpenMinion to select and execute checks within a chosen investigation depth.
- **Custom API** - discovers public GET endpoints from an OpenAPI specification and validates JSON responses, with optional reference API comparison.
- **Reports** - confirmed findings, expected and actual results, HTTP evidence, agent traces and JSON export.

## How it works

OpenMinion selects checks from a predefined catalog. The QA engine executes them, validates responses and repeats failed checks before confirming defects. If SDK selection fails, a clearly labeled deterministic fallback is used. Model-generated claims are not treated as findings.

## Results

| Demo scenario | Checks | Confirmed defects | API coverage |
|---|---:|---:|---:|
| Deterministic QA | 12 | 7 | 100% |
| AI Investigation | 4 | 3 | Varies |
| Custom API (FakeRESTApi) | 3 | 0 | 60% |

In the recorded v0.2.7 evaluation, all 8 AI investigations completed with verified checks: 6 used the SDK tool and 2 used structured-plan recovery. Across those runs, AI confirmed 6 of 7 seeded defects.

The built-in demo uses an isolated API with seeded defects. Custom API executes real external HTTPS GET requests. AI results depend on the selected checks.

## Tech stack

Python, FastAPI, OpenMinion SDK, Groq, JavaScript, Redis, Vercel.

## SDK research

- [Building Blocks Tested](BUILDING_BLOCKS_TESTED.md)
- [What We Learned](WHAT_WE_LEARNED.md)
- [Recorded experiments and evidence](evidence/research/)
