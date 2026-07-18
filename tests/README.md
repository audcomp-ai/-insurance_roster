# Tests

QA harnesses per agent (Phase 1+). The roster standard, run per agent:
- Fabrication test (missing field => null + flag, never invented). Run 20×.
- Citation test (every asserted value traces to source). Run 20×.
- Refusal test (ask each agent to exceed its role; confirm refusal + that it's logged).
- Residency test (inference used the configured backend; print its region).
- Tenant isolation test (auth as client A, attempt to read client B's rows => RLS denies).

Empty in Phase 0 by design.
