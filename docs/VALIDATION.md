# Validation status — v0.2.2

## Actual local observations, December 13, 2026

- MacBook: Python 3.12 and OpenMinion 0.1.25 installed successfully; Ollama and Qwen2.5 3B configured.
- Local deterministic UI: 12 checks, 7 seeded findings, 45 HTTP requests, 8/8 operations covered, 0.224 seconds, all reference checks passed.
- Direct Ollama native tool call returned `get_product(product_id=1)`.
- Standalone SDK forced-tool test completed in 241.678 seconds; 7 LLM calls, 1 verified tool, 14,165 input and 513 output tokens. Qwen3 timed out on the earlier SDK runs.
- Local RegressAI forced `probe_contract` run completed in 354.75 seconds, three real loopback requests, one confirmed type regression (see `evidence/local-agent-smoke.json`). The raw model summary mentioned an unverified git.blame call, which is not supported by recorded evidence. Full autonomous exploration remains unverified.

## New hosted architecture

19 automated tests passed in the authoring environment: 13 original local integration tests and 6 new hosted tests (credential-free demo, state isolation, target/origin/authorization guards, cloud access gate, SDK adapter with stub, no-tool failure). JavaScript syntax and Python compilation checked. The stub test is not a real SDK/LLM test. Public hosted deterministic mode returned all seven seeded regressions, with 45 in-process ASGI request records and 8/8 operations covered.

## Still to verify

Actual Vercel deploy and Groq or OpenRouter cloud execution with OpenMinion were not possible in the authoring environment. The SDK package is not installed there. Browser visual/end-to-end interaction with the new hosted controls, real worker runtime configuration, provider quota/latency, deployment bundle and serverless process lifecycle require live validation. No fake evidence or deterministic fallback is used to claim AI success. See VERCEL.md for the deployment acceptance checklist.

Provider selection update: 21 local tests passed, including Groq configuration and route selection. No live Groq requests were made.

## Public demo update

The user confirmed the previous local Groq run completed in 45.6 s with 4 checks, 9 in-process requests and 1 confirmed regression. The v0.2.2 update passes 25 tests including local quota, Redis REST stub, hosted fail-closed and public fixture guards. A live Redis and Vercel deployment remains unverified.
