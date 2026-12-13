# Building Blocks Tested — working draft

This note separates implemented integration from verified SDK behavior. Local forced-tool execution was captured; full cloud and autonomous execution remain unverified.

| Building block | Integration | Status |
|---|---|---|
| Agent execution | public Agent context manager and run timeout | Local forced-tool run completed; cloud pending |
| Custom tools | decorated contract probes, history, lab sequence verifier | Local probe_contract and standalone get_product verified; hosted batch pending |
| Sessions | unique session ID for every investigation | Unique local session IDs observed; continuity not tested |
| Model provider | SDK default/explicit model override | Ollama Qwen2.5 3B verified; Groq and OpenRouter pending |
| Permissions | application exact-target guard and external GET-only, lab mutations declared non-idempotent | App guards tested; SDK approval behavior pending |
| Diagnostics | observed HTTP and tool events, session/run IDs, optional usage | Local tool_verified, tool count and usage captured |
| Error handling | failed reports with partial evidence; no silent deterministic fallback | Local turn timeout, provider timeout and no-tool failure observed |
| Memory, delegation, scheduling | not used | Out of scope |

## Live research procedure

Run a tool-capable model against the built-in lab. Export the JSON and record SDK version, provider/model, tool call trace, observed result, and runtime session ID. Repeat with a fresh session; compare actual findings, request count, time, and false positives. Check malformed tool arguments, provider disconnect, timeout, and denied lab mutation. Record expected vs actual and sanitized evidence. Only file bugs that reproduce on the real SDK; isolate with the smallest possible example.
