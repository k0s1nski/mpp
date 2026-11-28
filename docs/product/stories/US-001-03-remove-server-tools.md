---
id: US-001-03
epic: EPIC-001
title: Remove a server and its tools from availability
type: feature
status: In Progress
priority: Must
size: S
depends_on: [US-001-01, US-001-02]
---

# US-001-03: Remove a server and its tools from availability

**As an** operator,
**I want** removing an MCP server to remove its tools from the library and role choices,
**so that** removed server tools are no longer available to application workflows.

## Context
Tools in the library are supplied by configured MCP servers. Removing a server removes its tools from the product's available tool set.

## Acceptance criteria

### AC1: Remove a server's tools (happy path)
- **Given** a configured server has one or more discovered tools
- **When** the operator removes that server
- **Then** none of that server's tools remains in the library or available for a new role assignment

### AC2: Remove tools that were assigned (error / edge case)
- **Given** one or more of the server's tools were assigned to application roles
- **When** the operator removes the server
- **Then** those tools are no longer treated as valid assignments or invoked for subsequent requests

### AC3: Preserve other servers' tools (edge case)
- **Given** another configured server supplies tools
- **When** the operator removes one server
- **Then** tools supplied by the other server remain available and their assignments are unchanged

## Business rules
- BR1: Removing an MCP server removes the tools it supplies from the available tool library.
- BR2: A tool from a removed server must not be used by a subsequent application workflow.

## Non-functional criteria
- 100% of a removed server's tools disappear from the library and role-assignment choices.
- 0 subsequent tool invocations target a removed server through its removed tools.

## Constraints
- Server removal is within the existing MCP server management capability in Settings.
- Configuration changes affect scheduled collection as well as application workflows.

## Out of scope
- Deleting or rewriting historical market-data records.
- Removing unrelated server configuration or assignments.

## Open questions / assumptions
- None.

## Traceability
- Epic: EPIC-001
- Architecture notes: _(filled by architect: ADR / design doc links)_

## Change log
- 2026-11-07: Created.
