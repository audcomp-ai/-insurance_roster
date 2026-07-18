# Agents

One folder per agent. Build order (from the spec): **Marcus → dashboard → Wilfred
routing → Iris → the rest.** Marcus alone is the demo — don't build seven agents
before you've sold one.

`_shared/` (added in Phase 1) will hold the reusable output-contract validator, the
PII masker, and the `agent_runs` logging client, so every agent reuses one
implementation. Every agent: JSON-only output, `requires_human_review` on every
schema, `null` for absent (never a guess), every asserted value cited.

Empty in Phase 0 by design.
