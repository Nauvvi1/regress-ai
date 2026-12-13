# Validation status

Verified in the authoring environment on 2026-12-12:

- Python compile check and JavaScript syntax check.
- 13 pytest cases passed using a real loopback Uvicorn fixture (including clean release, all seven seeded regressions, custom sequence references, false hypothesis rejection, allowed target/path guards, authorization and cross-origin checks, history and four report exports).
- Deterministic evidence: 12 checks, 5 passed, 7 failed and reproduced, 45 recorded HTTP requests (plus the contract download), 8/8 discovered operations covered.

Not verified:

- OpenMinion 0.1.25 is not installed here and package installation failed due to network/DNS access. The SDK adapter follows the public 0.1.25 quickstart but real package compatibility, provider tool selection, permission approval behavior, session persistence, usage metadata, and true model execution are not confirmed.
- Chromium could not navigate to loopback due to environment administrator policy. Browser interaction and responsive visual layout have not been independently verified by an end-to-end browser test. The FastAPI route and assets were verified by automated tests; JS syntax passed.
- Docker image build and CI hosted runs have not been performed.

Before submission: install the pinned SDK on a local machine, configure a real provider, run the agent end-to-end, inspect the tool logs and approval behavior, test the actual browser interface, record the model evidence and demo video, and update the research notes. Never represent the included deterministic JSON as model-backed execution.
