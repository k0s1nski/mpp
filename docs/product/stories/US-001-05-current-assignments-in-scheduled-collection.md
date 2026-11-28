---
id: US-001-05
epic: EPIC-001
title: Apply current tool assignments to scheduled collection
type: feature
status: In Progress
priority: Must
size: S
depends_on: [US-001-02, US-001-03]
---

# US-001-05: Apply current tool assignments to scheduled collection

**As an** operator,
**I want** scheduled collection to use the latest saved MCP tool assignments,
**so that** scheduled results reflect current provider configuration and removed tools are not used.

## Context
The scheduled collector already uses the application's MCP configuration. Changes to MCP and market-data provider settings affect scheduled collection.

## Acceptance criteria

### AC1: Use the latest saved assignments (happy path)
- **Given** a user saves a valid change to an MCP tool assignment
- **When** the next scheduled collection starts
- **Then** the collection uses the latest saved assignment for each affected role

### AC2: Do not use a removed server's tools (edge case)
- **Given** an MCP server is removed after an earlier scheduled collection
- **When** the next scheduled collection starts
- **Then** no tool supplied by that removed server is invoked

### AC3: Report an unavailable or failed primary without failover (error case)
- **Given** the latest saved assignment cannot be used or its primary tool errors
- **When** scheduled collection requests that role
- **Then** the scheduled operation reports the primary failure and eligible choices in its failure details/logs, and does not invoke any alternate

## Business rules
- BR1: Saved MCP tool assignments are authoritative for subsequent scheduled collection.
- BR2: Scheduled collection does not select an alternate without an explicit user/operator choice.

## Non-functional criteria
- 100% of scheduled collection runs started after a saved assignment change use the latest saved assignment.
- 0 scheduled invocations use tools supplied by a removed server.
- 100% of unusable-assignment or primary-tool failures are reported as failures; 0 silent alternate substitutions occur.

## Constraints
- Scheduled collection remains a supported application workflow.
- The current application and collector remain within the private/trusted deployment model.

## Out of scope
- Changes to the schedule, collection cadence, or collected data.
- An interactive alternate-selection workflow inside an unattended scheduled run.

## Open questions / assumptions
- None.

## Traceability
- Epic: EPIC-001
- Architecture notes: _(filled by architect: ADR / design doc links)_

## Change log
- 2026-11-07: Created.
- 2026-11-07: Recorded ordered role selection and scheduled failure-choice reporting.
