---
id: US-001-01
epic: EPIC-001
title: Review tools supplied by configured servers
type: feature
status: In Progress
priority: Must
size: S
depends_on: []
---

# US-001-01: Review tools supplied by configured servers

**As a** user,
**I want** to review the tools provided by configured MCP servers,
**so that** I know which tools are available for the application's existing needs.

## Context
The tool library is a list of tools supplied by configured MCP servers. It is not a provider catalog and discovery alone does not authorize tool use.

## Acceptance criteria

### AC1: Show discovered tools (happy path)
- **Given** a configured MCP server has successfully returned its discovered tools
- **When** the user opens or refreshes the tool library
- **Then** every discovered tool is shown with its source server

### AC2: Distinguish an empty result from a failed discovery (error / edge case)
- **Given** a configured MCP server returns no tools, or its discovery fails
- **When** the user views the library
- **Then** the empty result and the discovery failure are distinguishable, and no unavailable tool is presented as usable

### AC3: Do not expose credentials or enable tools by discovery alone (edge case)
- **Given** a server has credential material or a newly discovered tool
- **When** the library displays that server and tool
- **Then** no credential value is displayed and the tool is not treated as assigned to an application role solely because it was discovered

### AC4: Persist test and discovery outcomes (happy / failure paths)
- **Given** a user adds a server or refreshes an existing server
- **When** the endpoint is tested
- **Then** a successful test stores validated tool names, descriptions, and schemas; a failure remains visible with no cached tools presented as usable
- **And** a failed add does not discard the server configuration

### AC5: Invalidate stale catalog on configuration changes (edge case)
- **Given** a saved server has a tested catalog and explicit role assignments
- **When** its endpoint or credentials change
- **Then** test/discovery state and cached tools are cleared, while existing role assignments remain unchanged
- **And** an enabled server is tested and rediscovered before remaining enabled, and is disabled if that check fails
- **And** a disabled server stays disabled until it is refreshed and explicitly enabled

### AC6: Use only the stored catalog for selection
- **Given** configured servers have persisted tool catalogs
- **When** the user opens assignment choices or automatically configures roles
- **Then** only stored tools are offered/considered; manual assignment validation and automatic role configuration do not contact MCP servers

## Business rules
- BR1: The library represents tools supplied by configured MCP servers; it does not add provider-specific functionality.
- BR2: EODHD is an example only and does not receive special treatment in the library.

## Non-functional criteria
- 100% of tools from successful discovery for configured servers are represented in the library.
- 0 credential values are displayed in tool-library content.
- Assumed performance target: p95 no greater than 2 seconds to display already-discovered entries, excluding remote discovery time (see Epic assumption A3).

## Constraints
- The current application is an unauthenticated private/trusted-network deployment.
- Existing MCP server configuration and discovery are managed in Settings.

## Out of scope
- Custom application needs, custom roles, or provider-specific catalog features.

## Open questions / assumptions
- Assumption A3: The p95 display target excludes remote discovery time. Owner: product-owner. Validate by: backlog review before implementation.

## Traceability
- Epic: EPIC-001
- Architecture notes: [ADR 0014](../../adr/0014-remote-mcp-market-data-and-news.md); [architecture overview](../../architecture/overview.md)

## Change log
- 2026-11-07: Created.
- 2026-11-07: Added persisted add/refresh testing and catalog selection behavior.
