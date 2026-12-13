# Building Blocks Tested — working draft

This note separates implemented integration from verified SDK behavior. No SDK result is claimed until a real provider run is captured.

| Building block | Integration | Status |
|---|---|---|
| Agent execution | public Agent context manager and run timeout | Pending live SDK test |
| Custom tools | decorated contract probes, history, lab sequence verifier | Application logic tested; SDK binding pending |
| Sessions | unique session ID for every investigation | SDK persistence pending |
| Model provider | SDK default/explicit model override | Pending provider setup |
| Permissions | application exact-target guard and external GET-only, lab mutations declared non-idempotent | App guards tested; SDK approval behavior pending |
| Diagnostics | observed HTTP and tool events, session/run IDs, optional usage | App events verified; SDK metadata pending |
| Error handling | failed reports with partial evidence; no silent deterministic fallback | App failure path implemented; provider error test pending |
| Memory, delegation, scheduling | not used | Out of scope |

## Live research procedure

Run a tool-capable model against the built-in lab. Export the JSON and record SDK version, provider/model, tool call trace, observed result, and runtime session ID. Repeat with a fresh session; compare actual findings, request count, time, and false positives. Check malformed tool arguments, provider disconnect, timeout, and denied lab mutation. Record expected vs actual and sanitized evidence. Only file bugs that reproduce on the real SDK; isolate with the smallest possible example.
