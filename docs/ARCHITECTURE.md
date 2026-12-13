# Architecture

```mermaid
flowchart TD
  UI[Local browser workspace] --> API[FastAPI run controller]
  API --> E[Evidence engine]
  API --> SDK[OpenMinion Agent]
  SDK --> T[Decorated custom tools]
  T --> E
  E --> HTTP[Bounded HTTP client]
  HTTP --> A[Reference API]
  HTTP --> B[Target API]
  E --> V[Independent schema and business assertions]
  V --> R[Replay and classification]
  R --> DB[SQLite reports]
  DB --> UI
```

The Agent controls investigation selection, not truth. The SDK is imported lazily and uses the public `Agent`, `tool`, `run` and isolated `session_id` contracts. Deterministic mode is an explicit alternate route, not a fallback. Model-created sequences use only bounded HTTP operations and literal/previous-response references; there is no eval or shell execution in the application's tools.

A check runs in a fresh namespace against the target, then against the reference if configured; failures repeat with a separate target namespace. Classification: new regression if target fails twice and reference passes. A custom model hypothesis is not a confirmed finding unless reference passes. Existing/unbaselined named checks are reported separately. HTTP responses are independently checked using JSON Schema; the project supports local refs and a limited nullable conversion, not the entire OpenAPI dialect. A custom sequence can compare response status or values from prior steps, not arbitrary code. SDK progress is surfaced as application tool events. Provider failures or timeouts cause an explicit failed report, including partial evidence if available.

Limits: one active run, 100 HTTP calls (including spec), 8-second HTTP timeout, 900-second default local SDK turn timeout, 1 MB response limit. Local fixture state is ephemeral. External writes, query parameters, full auth workflows, automatic OpenAPI YAML loading, arbitrary schemas with recursive refs, and performance significance testing are not implemented. Reference comparison uses the target contract for both releases and business invariants for the fixture; it is not an exhaustive spec diff. The local app is not hardened for multi-user exposure. SDK built-in permissions depend on the operator's separately configured profile.

## Hosted edition (v0.2.2)

```mermaid
flowchart TD
  Browser -->|POST run| Vercel[FastAPI function]
  Vercel -->|deterministic| Lab[Isolated ASGI lab + verifier]
  Vercel -->|AI quota check| Redis[Upstash shared counters]
  Redis -->|allowed| Worker[Private bounded worker /tmp]
  Worker --> SDK[OpenMinion 0.1.25]
  SDK --> LLM[Groq or OpenRouter free model]
  SDK -->|model-selected batch| Lab2[Private ASGI lab + verifier]
  Lab --> Report[Complete report response]
  Lab2 --> Report
  Report --> Browser
  Browser --> Storage[Browser local storage]
```

No persistent report storage, task queue or polling is used; only rate-limit counters are shared in Redis. Each batch builds its own lab and SDK state. The browser stores and exports complete reports. Four independent investigation focuses replace a long-running single session; the hosted engine does not preserve model continuity across requests. The local agent remains available for more advanced free-form scenarios. See [VERCEL.md](VERCEL.md).
