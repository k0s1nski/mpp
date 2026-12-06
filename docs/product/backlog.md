# Product Backlog

> **Superseded (2026-11-29):** EPIC-001 (MCP tool library and role assignment) was dropped by [ADR 0017](../adr/0017-direct-yahoo-data-and-deterministic-signals.md); the app no longer consumes MCP servers. Current scope: `docs/superpowers/specs/2026-11-29-portfolio-decision-support-design.md`.

## Understanding
Trading Back's configured MCP servers expose tools that users assign to the application's fixed roles. Settings presents those roles first and stores provider-neutral tool references from any configured server. For each request, the configured LLM receives only that role's assigned tools on enabled servers, chooses/calls tools, and formats the result for the existing application output.

- **Actors:** Users assign tools; operators manage configured servers; scheduled collection consumes the latest saved assignments.
- **In scope:** MCP server test/discovery and saved catalogs, tool library, fixed-role assignments, server-removal behavior, bounded LLM tool selection and scheduled-collection consistency.
- **Out of scope:** Custom needs or roles, provider-specific functionality (including EODHD-specific behavior), automatic failover, and changes to unrelated workflows.
- **Constraints:** Existing Settings server configuration/discovery; fixed application outputs; unauthenticated private/trusted deployment; MCP/provider settings affect scheduled collection.
- **Decision:** Assignment order has no primary/fallback meaning. Only explicitly assigned tools on enabled servers are exposed to the role LLM. Discovered or unassigned tools are never invoked.
- **Catalog behavior:** Adding a server tests and discovers tools; refresh repeats both operations. Failed checks clear cached tools and remain visible. Endpoint/credential changes invalidate catalog state without changing saved role assignments; enabled servers must pass a fresh check before remaining enabled. Manual choices and automatic setup use only persisted catalog metadata, so role assignments can be saved while a server is unavailable.
- **Assumptions:** Provider-specific schemas are tool-calling metadata, not role-matching contracts; the application output shape is normalized by the LLM and checked at the service boundary. See epic/story details.
- **Open questions:** Validate the assumed p95 display target. Existing private-network, unauthenticated deployment constraints remain.

## Release plan
| Release | Goal | Epics |
|---|---|---|
| MVP | Provide a provider-neutral MCP tool library, role-scoped LLM tool assignment, and consistent scheduled use | EPIC-001 |

## Priority order
| Rank | Epic | Priority | Stories | Status |
|---|---|---|---|---|
| 1 | [EPIC-001: Manage the provider-neutral MCP tool library](epics/EPIC-001-mcp-tool-library.md) | Must | 5 | Superseded |

## Traceability matrix
| Epic | Story | Type | Priority | Size | Depends on | Status |
|---|---|---|---|---|---|---|
| EPIC-001 | [US-001-01: Review tools supplied by configured servers](stories/US-001-01-review-configured-server-tools.md) | feature | Must | S | — | In Progress |
| EPIC-001 | [US-001-02: Assign tools to existing roles](stories/US-001-02-assign-tools-to-existing-roles.md) | feature | Must | M | US-001-01 | In Progress |
| EPIC-001 | [US-001-03: Remove a server and its tools from availability](stories/US-001-03-remove-server-tools.md) | feature | Must | S | US-001-01, US-001-02 | In Progress |
| EPIC-001 | [US-001-04: Choose an alternate explicitly after a primary error](stories/US-001-04-explicit-alternate-selection.md) | feature | Must | M | US-001-01, US-001-02 | Superseded |
| EPIC-001 | [US-001-05: Apply current tool assignments to scheduled collection](stories/US-001-05-current-assignments-in-scheduled-collection.md) | feature | Must | S | US-001-02, US-001-03 | In Progress |

## Cross-cutting NFRs
- **Performance:** Assumed p95 ≤ 2 seconds to display already-discovered library entries, excluding remote discovery time; validate before implementation.
- **Security:** No credential values displayed in library/assignment choices; discovering a tool does not authorize its invocation.
- **Availability and observability:** LLM, MCP, timeout, and invalid application-output failures are surfaced; no unassigned/disabled tool is invoked.
- **Scheduled operation:** Every scheduled run started after a saved change uses the latest saved assignments; removed server tools are never invoked.
- **Deployment boundary:** Remains unauthenticated and private/trusted; no expansion to public/untrusted access.

## Open questions
- See [open questions](open-questions.md).

## Change log
- 2026-11-07: Created the initial MVP backlog.
- 2026-11-07: Recorded the ordered cross-server role assignment and explicit Settings promotion behavior implemented for EPIC-001.
- 2026-11-07: Added persisted server test/discovery status and cached-catalog behavior to US-001-01.
- 2026-11-29: EPIC-001 superseded by ADR 0017.
