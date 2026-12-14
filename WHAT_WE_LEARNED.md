# What We Learned

## 1. SDK completion does not prove tool execution

**Environment:** OpenMinion 0.1.25, Groq `qwen/qwen3.8-27b`, hybrid tool strategy, temperature 0.1, configured maximum output 512 tokens, provider timeout 35 s, fresh sessions.

**Reproduce:** with the dependencies installed and Groq configured in `.env`, run the isolated diagnostic from the repository root:

```bash
python evidence/research/diagnostic/diagnostic.py
```

It registers a Python tool that records actual invocations, sets `forced_tools`, and asks the agent to execute the tool. Repeat the matched trials for the same selection task:

```bash
python evidence/research/matched/diagnostic.py
python evidence/research/shortlisting/diagnostic.py
```

Run sequentially to avoid provider quota collisions.

**Expected:** a verified tool invocation or an explicit indication that the requested invocation was not performed. Whether `forced_tools` promises execution or merely limits tool availability needs maintainer clarification.

**Actual:** [S02](evidence/research/diagnostic/S02-sdk-array.json) and several other isolated trials returned:

```json
{
  "run_state": "completed",
  "brain_status": "waiting_user",
  "tool_calls_count": "0",
  "tool_loop_termination_reason": "model_final"
}
```

No Python invocation occurred. Conversely, [A04](evidence/research/final/reports/A04.json) recorded `brain_status=error` after four independently verified checks. The raw reports contain SDK run IDs and returned metadata.

### Hypotheses tested

| Experiment | Observation | Evidence |
|---|---|---|
| Direct Groq array function choice | Valid array arguments generated | [P01](evidence/research/diagnostic/P01-direct-provider-array.json) |
| Matched list vs CSV-string arguments | 1/2 verified calls for each encoding | [Four trials](evidence/research/matched/) |
| Requested shortlisting ON vs OFF | ON 1/2, OFF 0/2 verified calls | [Four trials](evidence/research/shortlisting/) |

Neither changing argument encoding nor disabling shortlisting established a reliable fix. These are small exploratory trials; the cause could involve model behavior, policy or SDK orchestration. We do not claim a confirmed root cause.

**Feedback:** clarify `forced_tools` semantics, return a machine-readable unsatisfied-tool outcome when applicable, and expose the relevant policy/termination diagnostics.

## 2. Typed output provides an alternative to repeated tool calls

We added an application postcondition: a report requires actual QA checks, not just an SDK success status. If no checks ran and time remains, one new SDK turn requests a typed `CheckPlan`. The application validates catalog IDs and depth and executes the plan itself.

Both observed no-tool cases in the final batch recovered: [A01](evidence/research/final/reports/A01.json) executed two checks, and [A05](evidence/research/final/reports/A05.json) executed four. The other six runs used the registered SDK tool directly.

The earlier series completed 1/3 attempted runs; five of eight planned cases were skipped after a provider 429. The final series completed 8/8. Both recovery logic and request pacing changed, so this is not a controlled estimate of improvement. [Earlier results](evidence/research/baseline/summary.csv) · [Final results](evidence/research/final/summary.csv).

**Feedback:** document typed-output recovery, explicit tool postconditions and bounded retries in a short-lived/serverless agent example.

## 3. Agent overhead and provider quotas matter

The direct provider control formed a function call in 0.528 s using 363 reported tokens. A separate SDK scalar trial executed a tool in 27.96 s with four LLM calls and 10,233 tokens. These are different tasks, not a fair overhead ratio. The eight final application runs used 80,960 reported tokens and 32 LLM calls, with a median end-to-end time of 36.9 s. [Diagnostic summary](evidence/research/diagnostic/summary.json) · [Final metrics](evidence/research/final/summary.csv).

An earlier provider 429 stopped collection. The final collector waits 90 seconds after each cloud run; this does not guarantee future free-tier capacity. SDK-reported usage may omit unsuccessful or aborted calls.

**Feedback:** offer a documented low-overhead programmatic agent profile, explicit call/token budgets, quota diagnostics and usage accounting for failed turns.

## 4. Contract validity is not business correctness

[Baseline A01](evidence/research/baseline/reports/A01.json) passed a contract probe even though the unknown-coupon response changed from 404 to 200. Both responses matched documented schemas. The dedicated business scenario in [A05](evidence/research/final/reports/A05.json) detected that regression.

This is a RegressAI limitation rather than an SDK defect. The AI selects from a predefined catalog; it did not select the stock-limit check in the final series. The deterministic suite remains the full seeded-catalog control. Future work: improve scenario descriptions, report differential response semantics separately from schema validity, and test independent fixtures with unseen mutations.
