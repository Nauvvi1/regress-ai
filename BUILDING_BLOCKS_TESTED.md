# Building Blocks Tested

OpenMinion SDK 0.1.25, real Groq model `qwen/qwen3.8-27b`. Scope: the hosted-style RegressAI workflow, tested locally on 14 December 2026.

| SDK component | How it is used | Result |
|---|---|---|
| `Agent` and `Agent.run` | Model selects checks for a bounded investigation goal | 8/8 final application runs completed with actual checks |
| `@tool` | Registered `run_checks(selection: list[str])` with read-only scope for fictional isolated scenarios | 6 direct tool executions in final batch; [A07](evidence/research/final/reports/A07.json) |
| `forced_tools` | First SDK turn is directed to `run_checks` | Some turns returned without executing the tool; [S02](evidence/research/diagnostic/S02-sdk-array.json) |
| `output_type` | Typed Pydantic `CheckPlan` when the initial turn returns no checks | 2/2 observed recovery cases succeeded; [A01](evidence/research/final/reports/A01.json), [A05](evidence/research/final/reports/A05.json) |
| Model/provider configuration | Groq endpoint, hybrid tool strategy and bounded timeout | Real Groq calls; OpenRouter tested as a configuration only |
| Sessions and storage | Fresh private SDK sessions, temporary workspace and SQLite state | Used in the local cloud-worker path; live hosted behavior not tested |
| Diagnostics | Run IDs, tool calls, LLM calls, token counts, termination state | Recorded per turn; [A04](evidence/research/final/reports/A04.json) returned a brain error after verified tool execution |
| Shortlisting | Requested ON/OFF in isolated trials | ON 1/2, OFF 0/2 actual calls; effective internal setting not independently verified |

The application independently validates selected IDs, uniqueness and depth, executes HTTP checks, compares reference behavior and replays failures. A structured plan is not counted as an SDK tool invocation. The integration is in [`regressai/cloud_worker.py`](regressai/cloud_worker.py).

The same 31-test suite passed under both provider configurations. Relevant automated tests use mocks. See [test results](evidence/research/final/test_results.json) and [raw live reports](evidence/research/final/reports/).

Long-lived memory is disabled; skills, delegation, scheduling, Portal and Gemma4 were not evaluated. See [What We Learned](WHAT_WE_LEARNED.md) for reproducible failures and actionable feedback.
