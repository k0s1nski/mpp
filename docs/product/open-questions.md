# Product Open Questions

The decisions below reflect role-scoped LLM tool selection: only explicitly
assigned tools on enabled servers are made available for a role request, and
discovered/unassigned tools are never invoked.

## Questions
- **Resolved Q1 — Assignment ordering:** Assignment lists are retained for compatibility and display order only; they do not represent primary/fallback choices. The configured LLM may choose among the role's assigned, enabled tools.
- **Resolved Q2 — Provider-specific schemas:** MCP input/output schemas are metadata for tool calling, not role-matching contracts. The LLM maps role requests and returned information into the application's existing provider outputs.
- **Q3 — Library display performance target:** Is p95 ≤ 2 seconds after discovery and excluding remote discovery an acceptable target? This is a proposed assumption, not an existing measured fact. **Owner:** Product Owner. **Validate by:** backlog review before implementation.

## Change log
- 2026-11-07: Created alongside the initial MCP tool-library backlog.
- 2026-11-07: Clarified role-scoped LLM tool invocation and removed primary/alternate behavior.
