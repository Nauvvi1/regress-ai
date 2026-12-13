# Deploy RegressAI v0.2.2 on Vercel Hobby

This version adds a stateless hosted edition, not a VPS or always-on laptop. Local mode remains available. No database is required for reports or deterministic runs. Public AI requires shared Redis rate-limit counters (Upstash free tier). Vercel's Python/FastAPI integration uses the root `app.py` entrypoint and Python 3.12. `vercel.json` sets a 300-second function limit; Fluid Compute must be enabled. Check current Hobby limits at https://vercel.com/docs/functions/limitations and https://vercel.com/docs/frameworks/backend/fastapi. The free plan is subject to Vercel's usage limits and non-commercial-use terms.

## Local serverless preview (macOS/Linux)

```sh
cd ~/Projects/regress-ai
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pytest -q  # install requirements-dev.txt first if needed
python -m uvicorn app:app --host 127.0.0.1 --port 8000
```

Stop any old local RegressAI launcher before starting. Open http://127.0.0.1:8000, choose Deterministic QA and run. Expect 12 checks, 7 findings, 45 recorded requests, 8/8 operations covered. No AI key, Ollama or port 8001 needed. Reload the page, open History, export JSON, Markdown, HTML and JUnit XML. Browser history is limited to 20 runs (fewer if browser quota is exhausted). To clear it, remove this site's local storage. Export before closing a private browsing session.

## Deploy

1. Push the updated source to the personal GitHub repository. Do not commit `.env`, `.openminion`, keys, generated databases or `.venv`.
2. In https://vercel.com/new import `Nauvvi1/regress-ai`. Root directory: repository root. Framework preset: FastAPI (automatic detection), no custom build command or output directory. Ensure Fluid Compute is enabled. Deploy. The root route, `/static/app.js`, `/api/config` and deterministic investigation must succeed without configuring secrets.
3. For real cloud AI, create a Groq API key at https://console.groq.com/keys. The default Groq model is `qwen/qwen3.8-27b`. Check your free quota at https://console.groq.com/docs/rate-limits. OpenRouter remains an alternative (`openrouter/free`). No automatic paid-model fallback.
4. In Vercel Project Settings > Environment Variables add `REGRESSAI_PROVIDER=groq` and `GROQ_API_KEY` for the intended environment. For OpenRouter instead use `REGRESSAI_PROVIDER=openrouter` and `OPENROUTER_API_KEY`. Add the Upstash Redis integration (free tier) in Vercel Marketplace, connect it to the project, and ensure the integration sets `KV_REST_API_URL` and `KV_REST_API_TOKEN` (alternatively `UPSTASH_REDIS_REST_URL` and `UPSTASH_REDIS_REST_TOKEN`). Enable automatic exposure of Vercel system environment variables (`VERCEL` or `VERCEL_ENV`) so hosted mode fails closed when Redis is missing. Redeploy. Remove the obsolete `REGRESSAI_ACCESS_CODE` variable. Never share provider or Redis credentials. The public deterministic mode does not need secrets.
5. Open the published site, select OpenMinion agent, choose a focus and run. Export the actual JSON. Check status, SDK version, trace, verified checks, and real findings. A run with no executed checks is explicitly failed. Run another focus as a separate investigation. No automatic retry from the browser.

## Local preview with the cloud provider

With the server stopped:

```sh
export REGRESSAI_PROVIDER=groq
read -s 'GROQ_API_KEY?Groq API key: '; echo; export GROQ_API_KEY
python -m uvicorn app:app --host 127.0.0.1 --port 8000
```

The `read` command is for zsh (macOS default). For bash use `read -rs -p 'Groq API key: ' GROQ_API_KEY` followed by `export GROQ_API_KEY`.

## Design and operational limits

- Hosted mode never contacts a user-supplied target. The two URLs under `https://lab.regressai.invalid` denote an isolated FastAPI shop fixture; TestClient dispatches actual HTTP-style requests directly to its ASGI routes in the function process. No DNS or internet connection to that host occurs. Separate fixture instances and order namespaces protect runs from state bleed. To replay cURL locally, start the original launcher and replace the virtual host with `http://127.0.0.1:8001`; use a new shared X-Lab-Run header per multi-step replay.
- Hosted AI uses a real OpenMinion tool, `run_checks`. A forced tool route ensures an execution attempt; the model selects 1–4 catalog checks for a predefined goal. The engine executes and repeats failures. The four goals are separate bounded runs, not a single continuous autonomous workflow. Arbitrary external URLs, free-form prompts and arbitrary model identifiers are disabled in this edition. The full local investigation tools remain in the local edition. A public deployment should not enable the unrestricted local application.
- A private per-request worker receives a minimal environment, writes SDK config and ephemeral SQLite under `/tmp`, and uses one SDK turn (180 seconds), provider request timeout 35 seconds, one configured retry attempt, one selected batch, outer worker limit 235 seconds. It returns a complete report in the POST response; no task survives the request by design. SDK defaults/built-in tools must be reviewed on the real deployment; the process boundary is not an OS security sandbox. No unrestricted user prompt reaches the SDK. Public AI reserves a shared daily quota atomically in Redis before starting the worker; if Redis is missing or unavailable on Vercel, AI is disabled or returns 503. Free quota exhaustion produces failed runs, not fallback results.
- Hosted report history is browser-local, not synced. Exported evidence distinguishes ASGI transport from loopback TCP. The trace is shown after completion, not a live SSE feed. Do not close the page during a request if you want to retain its report.
- No model raw summary is published; only verified engine results and selected safe metadata. Provider and Redis API keys are not written to history. The owner remains responsible for model/provider quotas.

Groq free-plan token limits may throttle a multi-step SDK turn. A 429 is an explicit failed run; the current bounded worker does not guarantee completion under all quotas.

## Public AI rate limits

Defaults: 4 attempted AI runs per IP (IPv6 /64) per UTC day, 10 attempted AI runs across the entire deployment per UTC day, and 240 seconds between accepted AI runs from the same IP. Configure `REGRESSAI_IP_DAILY_LIMIT`, `REGRESSAI_GLOBAL_DAILY_LIMIT` and `REGRESSAI_IP_COOLDOWN_SECONDS` in the environment. Redis counters are reserved before the run, including failed provider attempts; rate-limited requests do not consume the daily budget. The browser sees HTTP 429 on exhaustion. Deterministic runs are unaffected. IP digests rather than literal IP addresses are used for counters. IP limits can affect shared networks and do not guarantee Groq token quotas. In local preview without Redis, counters live only in process memory; for quick repeated development tests set `REGRESSAI_IP_COOLDOWN_SECONDS=1`. Do not deploy the local launcher publicly. See https://upstash.com/docs/redis/howto/vercelintegration and https://vercel.com/docs/headers/request-headers.

## Known validation gap

Local tests and stub SDK adapter contract tests pass, but OpenMinion 0.1.25 cannot be installed in the archive authoring environment and no cloud credentials or Vercel deployment were available. Subprocess execution, runtime configuration, SDK bundle size, provider routing and live tools on Vercel need an actual deployment check. The user confirmed a successful local Groq/OpenMinion run of 4 selected checks in 45.6 seconds in v0.2.1. The updated Redis REST transport has only been tested with a stub; it still needs a live Vercel/Upstash test. Do not claim Vercel compatibility is proven until the cloud run completes. If Vercel fails to bundle the SDK, inspect Build Logs; if `Cloud SDK worker failed` occurs, reproduce with the local cloud preview and check SDK configuration/credentials before changing architecture.
