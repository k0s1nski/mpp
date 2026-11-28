---
id: EPIC-001
title: Manage the provider-neutral MCP tool library
status: In Progress
priority: Must
owner: product-owner
---

# EPIC-001: Manage the provider-neutral MCP tool library

## Objective
Give users and operators a clear, provider-neutral library of tools exposed by configured MCP servers, let them assign tools to the application's existing needs and roles, and let the configured LLM select only from tools assigned and enabled for each role.

## Business value
Users can manage market-data and other supported application capabilities through tools supplied by their chosen MCP servers, without product requirements being tied to a particular provider. The configured LLM maps role requests and provider-specific tool schemas into current application outputs. Success is measured by complete/current tool listings, explicit tool scope, visible failures, and use of current settings by scheduled collection.

## Actors
- User: reviews discovered tools and assigns tools to existing application roles.
- Operator: manages configured MCP servers and their enabled state.
- Scheduled collector: uses the current configured role assignments and reports LLM/tool failures.

## Scope
**In scope**
- A tool library representing tools provided by configured MCP servers.
- Removal of a server's tools from the library and from subsequent availability when that server is removed.
- Assignment of discovered library tools to existing application needs and fixed roles, without schema compatibility gates.
- Fixed roles precede ordered lists; each list may reference tools from any configured server.
- At runtime, only assigned tools on enabled servers are exposed to the configured LLM for that role.
- The LLM chooses/calls tools and formats results into the existing provider output; unassigned tools are never invoked.
- Application of saved MCP tool configuration to subsequent scheduled collection.

**Out of scope**
- Custom application needs or roles.
- Provider-specific product behavior or EODHD-specific requirements; EODHD is an example only.
- Automatic failover, retries across unselected alternates, or silent substitution.
- A new authentication model or expansion beyond the existing private/trusted deployment boundary.
- Changes to scheduled collection's business purpose or unrelated application workflows.

## Success metrics
| Metric | Baseline | Target |
|---|---|---|
| Discovered tools represented in the library | Not separately measured | 100% of tools from successful discovery for configured servers are represented with their source server |
| Tools from a removed server still available | Not separately measured | 0 |
| Calls to tools outside an enabled role assignment | Not separately measured | 0 |
| LLM or assigned-tool failures | Not separately measured | 100% surfaced without silent substitution |
| Scheduled collection using stale saved tool configuration | Not separately measured | 0; each subsequent scheduled run uses the latest saved configuration |

## Constraints (given, not designed)
- The product is provider-neutral; EODHD is only an example of a possible MCP provider.
- MCP server configuration, tool discovery, and role assignment already exist in Settings.
- Application needs and roles are fixed; custom needs and roles are not part of this release. Public provider outputs remain fixed; MCP schemas are tool-calling metadata.
- The current deployment is unauthenticated and must remain within its private/trusted-network boundary.
- MCP and market-data provider configuration changes affect scheduled collection.

## Non-functional requirements
| Category | Requirement (measurable) |
|---|---|
| Performance | Assumed target: p95 no greater than 2 seconds to display already-discovered library entries, excluding remote discovery time. |
| Security | Zero tool credential values are displayed as part of the tool library or role-assignment choices; zero tools are invoked solely because they were discovered. |
| Availability | 100% of LLM, MCP, timeout, and application-output errors are surfaced; no unassigned tool is invoked. |
| Observability | Errors are visible without exposing credential values or remote error payloads. |
| Deployability | 100% of scheduled collection runs started after a saved configuration change use the latest saved assignments. |

## Assumptions
- Decision A1: The LLM can choose among all explicitly assigned tools for a role whose servers are enabled; list order does not designate a primary or fallback.
- A3: The p95 2-second target applies only after tool discovery has completed and excludes remote MCP response time. Owner: product-owner. Validate by: backlog review before implementation.

## Risks & dependencies
- R1: Remote MCP servers may be unavailable or return errors, preventing discovery or role execution; errors must remain visible and must not trigger unselected tools.
- R2: Tool metadata and results are untrusted; the LLM is limited to role assignments, and final application output is bounded and validated.
- R3: The unauthenticated deployment boundary remains a material operational constraint; deployment outside a private/trusted network is not supported by this scope.
- Dependency: Existing Settings behavior for MCP server configuration and tool discovery, and the configured LLM provider.
- Dependency: Existing scheduled collection must read the latest saved MCP tool configuration.

## Stories
| ID | Title | Type | Priority | Size |
|---|---|---|---|---|
| US-001-01 | Review tools supplied by configured servers | feature | Must | S |
| US-001-02 | Assign tools to existing roles | feature | Must | M |
| US-001-03 | Remove a server and its tools from availability | feature | Must | S |
| US-001-04 | Choose an alternate explicitly after a primary error (superseded) | feature | Must | M |
| US-001-05 | Apply current tool assignments to scheduled collection | feature | Must | S |

## Open questions
- The proposed p95 ≤ 2 seconds tool-list display target has not been measured.

## Change log
- 2026-11-07: Created from user-confirmed MCP tool-library requirements.
- 2026-11-07: Clarified role-scoped LLM tool selection; explicit primary/alternate promotion is superseded.
