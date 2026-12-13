# RegressAI

**Evidence-backed API regression investigation, powered by OpenMinion.**

RegressAI is a local, single-user QA workspace for comparing API releases. It combines model-directed investigation with deterministic HTTP assertions, isolated scenario replay, and evidence exports. Built for Cortensor Hackathon #5.

## Start locally (Python 3.11+)

Full agent mode:

```bash
python -m venv .venv
# macOS/Linux
source .venv/bin/activate
# Windows PowerShell: .\.venv\Scripts\Activate.ps1
python -m pip install -U pip
python -m pip install -r requirements.txt
openminion setup --no-chat
openminion doctor --check-turn
python -m regressai.launch
```

Open http://127.0.0.1:8000. Select **OpenMinion agent**, confirm testing authorization, and run. The setup command configures a real provider and tool-capable model; enter an override in the UI only if needed. No API credentials are included. Keep keys in your SDK configuration/environment. The SDK may require explicit approvals for disposable lab mutations; configure a dedicated restricted local SDK profile and do not grant unrestricted filesystem/network access. See [SDK quickstart](https://www.openminion.com/docs/getting-started/quickstart-programmatic/).

### Credential-free QA mode

```bash
python -m venv .venv
# Activate as above
python -m pip install -r requirements-base.txt
python -m regressai.launch
```

Select **Deterministic QA**, then run. This mode executes real HTTP calls and assertions but does not use a model. It is not qualifying AI execution evidence. The UI defaults to this mode if the SDK is absent. Both modes show actual output only; there are no preloaded fake run results.

The launcher starts two services on loopback:
- 8000: RegressAI workspace/API
- 8001: fictional Northstar Shop API, `/v1` (reference) and `/v2` (regressed release).

Swagger: http://127.0.0.1:8001/v1/docs and http://127.0.0.1:8001/v2/docs. Stop with Ctrl+C. Keep the ports free before launching.

## What the agent does

1. The application loads the OpenAPI contract and establishes the bounded HTTP executor.
2. OpenMinion receives decorated custom tools for discovering operations, inspecting contracts, probing concrete GET requests, reading observed evidence, and (in the lab) running business invariants or composing new sequences.
3. The model chooses what to investigate based on tool results. It can write a new multi-request sequence with references to prior response values and an equality/inequality assertion. The Python verifier executes it against the release and reference, repeats failures, and classifies a custom assertion as a confirmed finding only if it passes on the reference and fails twice on the release.
4. Python writes the independent evidence report, including actual status codes, redacted response bodies, durations, reproducible cURL snippets, coverage, and run history. The model's summary is separate from verified results.

A successful-looking model response with no verified checks is a failed run. A failed SDK run is never silently switched to deterministic mode. Real provider execution is not yet verified in the supplied environment; see [validation status](docs/VALIDATION.md).

## Demo lab

The deterministic suite exercises 12 checks across 8 operations. Seven intentionally seeded regressions: response schema type, negative quantity, stock limit, duplicate order, inconsistent read-after-write, payment after cancellation, unknown coupon status. It also checks passing controls. The original clean release has zero findings. Each scenario gets an isolated fictional order namespace so repeated scenarios do not contaminate one another. Reports preserve the namespace in cURL evidence. Fixture state is ephemeral; replay complete sequences on a fresh lab namespace for clean reproduction.

Captured local evidence: [JSON](evidence/deterministic-run.json), [summary](evidence/RESULTS.md). These are deterministic results, not SDK research or real-model results. The lab is intentionally defective, not a third-party vulnerability report.

## Test an authorized external API

Default access is limited to the built-in lab. Set `REGRESSAI_ALLOWED_TARGETS` to a comma-separated list of exact trusted base URLs before starting. Use an OpenAPI 3.x JSON spec served under that base. External targets are GET-only, and paths must match discovered operations. No redirects, traversal, query strings, arbitrary destinations, remote schema references, or non-GET external methods. The optional bearer token is used only for the target, not the reference. Reference endpoints must be accessible without that token. Do not test production systems or sensitive data. This is a local developer tool, not a multi-tenant scanner; do not expose ports publicly. Only trust configured SDK providers and profiles, and restrict their built-in tools separately from the application's HTTP tool guards. Redaction is best-effort, not a DLP guarantee. Review exported evidence before publishing.

Example (macOS/Linux):

```bash
export REGRESSAI_ALLOWED_TARGETS='https://staging.example.test/api,https://reference.example.test/api'
python -m regressai.launch
```

PowerShell: `$env:REGRESSAI_ALLOWED_TARGETS='https://staging.example.test/api,https://reference.example.test/api'`.

## Reports and testing

SQLite stores completed and failed runs in `data/runs.sqlite3`. Export JSON, Markdown, HTML, and JUnit XML from the workspace. The Agent trace tab shows actual application and SDK custom-tool events, not private reasoning. Coverage counts distinct observed target GET/POST operations against discovered GET/POST operations. Pass rate refers to evaluated checks, not all possible API behavior.

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

Tests require port 8001 free. The GitHub Actions workflow runs the deterministic suite. To check a real SDK run after provider setup:

```bash
python -m regressai.cli --mode agent --output evidence/agent-run.json
```

Use `--model` if needed. This command starts no servers; run `python -m regressai.launch` in another terminal first. The output must show real model and tool evidence before submission.

## Project layout

```text
regressai/
  agent.py          OpenMinion adapter and deterministic runner
  engine.py         HTTP execution, contracts, assertion/replay engine
  demo.py           versioned fictional shop fixture
  web.py            local FastAPI workspace and report exports
  store.py          SQLite history
  static/           responsive vanilla HTML/CSS/JS and SVG assets
  launch.py         portable local launcher
  cli.py            reproducible evidence runner
tests/              integration and safety-boundary checks
docs/               architecture, validation, hackathon materials
evidence/           captured deterministic evidence
```

## Hackathon submission

- [Building blocks tested](docs/BUILDING_BLOCKS_TESTED.md)
- [What we learned](docs/WHAT_WE_LEARNED.md)
- [Demo script and submission checklist](docs/SUBMISSION.md)
- [Architecture](docs/ARCHITECTURE.md)

No submission, video, SDK bug report, or real-model execution is claimed until actually completed. See [official contest requirements](https://docs-v2.cortensor.network/ecosystem/hackathon-5/).
