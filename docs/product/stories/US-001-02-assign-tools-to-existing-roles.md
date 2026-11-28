---
id: US-001-02
epic: EPIC-001
title: Assign tools to existing roles
type: feature
status: In Progress
priority: Must
size: M
depends_on: [US-001-01]
---

# US-001-02: Assign tools to existing roles

**As a** user,
**I want** to assign available tools to existing application needs and roles,
**so that** the configured LLM can use only approved tools and translate their data into established workflow outputs.

## Context
Application roles and their required public outputs already exist. MCP providers may expose different input/output schemas; schemas are metadata for tool calling, not role-matching contracts. Users configure tools for those roles; they do not define new needs or roles.

## Acceptance criteria

### AC1: Assign a discovered tool to a fixed role (happy path)
- **Given** a library tool is present in the saved catalog
- **When** the user assigns that tool to the role
- **Then** the role shows the saved assignment and it is available to the role's configured LLM when the server is enabled

### AC2: Accept provider-specific schemas
- **Given** a library tool's schemas do not match a former role-specific schema shape
- **When** the user attempts to assign it to that role
- **Then** the assignment is accepted if the tool exists in the saved catalog; runtime tool-call arguments and results are mapped by the configured LLM

### AC3: Keep discovered and assigned tools distinct
- **Given** a tool is present in the library but is not assigned to a role
- **When** a workflow requests that role
- **Then** the unassigned tool is not invoked for that workflow

### AC4: Limit runtime tool scope to enabled assignments
- **Given** multiple tools are discovered, with some unassigned or on disabled servers
- **When** a workflow requests a role
- **Then** only explicitly assigned tools on enabled servers are provided to that role's LLM
- **And** an LLM request for an unassigned tool fails without executing it

### AC5: Limit assignments to existing application roles (edge case)
- **Given** the user attempts to create a custom need or role
- **When** the user tries to save it
- **Then** no custom need or role is created

### AC6: Request a one-time automatic role proposal (convenience)
- **Given** enabled MCP servers have discovered tool metadata and an existing OpenAI or Ollama provider is configured
- **When** the user manually requests automatic role configuration
- **Then** the configured LLM proposes choices only from that metadata, the backend validates each exact catalog reference, and choices are saved as role assignments
- **And** roles without a selected catalog entry are cleared and returned as unmatched
- **And** if discovery or the LLM request fails, previously saved assignments remain unchanged
- **And** if MCP settings change while matching is in progress, the request conflicts and preserves the newer settings
- **And** auto-configuration itself does not execute MCP tools and this operation is not run in the background

## Business rules
- BR1: Assignments are limited to the application's existing needs and fixed roles.
- BR2: MCP schemas are metadata for tool calling and do not determine role compatibility.
- BR3: LLM-assisted auto-configuration is a manual proposal operation; the backend remains responsible for exact catalog and role validation.

## Non-functional criteria
- 0 tools are invoked for a role solely because they appear in the library without an explicit assignment.
- 0 tools on disabled servers or outside the role assignment list are exposed to the role LLM.

## Constraints
- The app's public provider output shapes remain authoritative; provider-specific MCP schemas may differ.
- The product remains provider-neutral; EODHD is an example only.

## Out of scope
- Defining new application needs or roles.
- Provider-specific adapters or behavior.
- Background or recurring role auto-configuration.

## Open questions / assumptions
- Decision A1: The configured LLM chooses among all explicitly assigned tools for a role whose servers are enabled; assignment order is not primary/fallback priority.

## Traceability
- Epic: EPIC-001
- Architecture notes: [ADR 0014](../../adr/0014-remote-mcp-market-data-and-news.md); [architecture overview](../../architecture/overview.md)

## Change log
- 2026-11-07: Created and updated to record implemented one-time LLM-assisted role proposals.
