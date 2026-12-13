# What We Learned — working draft

## Verified application observations

- Separating model selection from deterministic validation prevents a prose answer from being counted as a passing test.
- Reference comparison and isolated retries distinguish a reproducible regression from an unsupported hypothesis.
- The seven intentionally seeded fixture defects were detected by the deterministic harness. This establishes the assertion baseline, not the model's recall.
- Tool-driven multi-step tests require stable response references and bounded request budgets. The custom sequence DSL is a small, auditable interface for this purpose.

## SDK feedback to investigate (not confirmed bugs)

- Is there a straightforward public way to restrict an embedded agent to application-owned tools only, without modifying an operator's global profile?
- Can structured tool-call validation errors expose enough context to let the model repair malformed arguments without leaking data?
- Are tool-level latency, approval outcomes, and token usage accessible as stable typed public data for application dashboards?
- How reliably does the runtime terminate a timed-out turn and release temporary tools and session resources?

These are research questions and suggested evaluation points, not discovered SDK defects. Replace or supplement this draft with concrete observed findings after local SDK testing.
