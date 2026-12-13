# Cortensor Hackathon #5 — submission draft

## Description

RegressAI is a local and serverless API quality agent that turns model-selected test hypotheses into independently verified HTTP evidence. OpenMinion exposes bounded custom tools for inspecting a contract, probing operations, reading prior results, and designing multi-step lab scenarios. Failed assertions are replayed and compared with a reference release; the resulting report distinguishes verified regressions from unsupported claims. A versioned fictional shop provides a reproducible benchmark without risking production data.

The hosted edition uses a model-selected bounded batch and an isolated ASGI fixture. Only the local forced-tool smoke run is verified so far; a real cloud run and deployment must be verified before presenting the hosted AI demo.

## Demo recording outline (approximately 3–4 minutes)

- Introduce the problem and show the clean/broken shop endpoints and workspace.
- Select **OpenMinion agent**, configured tool-capable real model, and the lab. Confirm authorization and start.
- Show Agent trace with real SDK calls and real HTTP status codes. Highlight a model-selected sequence if one was executed.
- Open verified findings and show expected vs actual, reference and retry evidence, and cURL. Show coverage and export JSON/JUnit.
- Show a real SDK building-block observation or limitation with reproduction evidence. Mention deterministic tests separately, not as the AI demo.

## Checklist

- [ ] Create public repository and review license, secrets, and redacted evidence.
- [ ] Fork/star official OpenMinion repo and follow official organizer instructions.
- [ ] Install SDK 0.1.25, configure provider, confirm tool behavior.
- [ ] Capture actual real-model run and verify no unsubstantiated findings.
- [ ] Complete building-block and learning notes with actual observations.
- [ ] Record and upload 1–5 minute demo.
- [ ] Publish DoraHacks entry and submit PR to official hackathon repository.

Official rules: https://docs-v2.cortensor.network/ecosystem/hackathon-5/
Contest: https://dorahacks.io/hackathon/2418/detail
