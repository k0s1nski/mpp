---
id: US-001-04
epic: EPIC-001
title: Choose an alternate explicitly after a primary error (superseded)
type: feature
status: Superseded
priority: Must
size: M
depends_on: [US-001-01, US-001-02]
---

# US-001-04: Choose an alternate explicitly after a primary error

> Superseded by the role-scoped LLM tool-selection behavior in US-001-02 and
> ADR 0014. Ordered assignments no longer define primary/fallback tools; the
> LLM sees all explicitly assigned tools on enabled servers for that role.

**As a** user or operator,
**I want** to see eligible alternate tools after the primary tool errors and explicitly promote one in Settings,
**so that** recovery is deliberate and no provider is silently substituted.

## Context
The first or primary tool used for a role may error. The application must present a choice when eligible alternatives exist; discovery or assignment must not cause automatic failover.

## Acceptance criteria

### AC1: Present alternates after a primary error (happy path)
- **Given** a request has a primary tool and at least one other enabled tool compatible with the same role
- **When** the primary tool errors
- **Then** the error is surfaced with the eligible alternate choices and a control to open the ordered role settings before any alternate is invoked

### AC2: Invoke only the explicitly selected alternate
- **Given** the primary tool errored and eligible alternate choices are displayed
- **When** the user/operator moves one alternate to the first position in Settings and saves
- **Then** that tool is primary for subsequent calls/retries, and no other alternate is invoked automatically

### AC3: Do not silently fail over when no alternate is available (edge case)
- **Given** the primary tool errors and no eligible alternate is available
- **When** the request fails
- **Then** the failure is surfaced and no alternate tool is invoked

### AC4: Do not fail over during unattended execution
- **Given** a scheduled operation has no user/operator available to make an explicit selection
- **When** its primary tool errors
- **Then** the operation reports failure and no alternate tool is invoked automatically

## Business rules
- BR1: A primary-tool error does not itself authorize use of another tool.
- BR2: An alternate is used only after an explicit user/operator choice.
- BR3: An alternate must be compatible with the same existing application role.

## Non-functional criteria
- 100% of primary-tool errors with eligible alternates expose a choice before any alternate call.
- 0 alternate calls occur before an explicit user/operator choice.
- 100% of primary-tool errors without eligible alternates are surfaced without failover.

## Constraints
- The product is provider-neutral.
- Existing application roles and compatibility contracts remain in force.
- The application remains within its unauthenticated private/trusted-network deployment boundary.

## Out of scope
- Automatic retry or failover to any unselected tool.
- Automatic retry of the failed operation after saving a new primary.
- A new interaction for selecting tools during an unattended scheduled operation.

## Open questions / assumptions
- Assumption A1: Eligible alternatives are available tools compatible with the same role. Owner: product-owner. Validate by: architecture refinement.
- Decision A2: Explicit selection is a saved role-order change and applies to subsequent calls/retries, not an immediate retry.
- Decision Q2: Scheduled failure errors/logs include available choices; the operator promotes one in Settings before another scheduled/manual attempt.

## Traceability
- Epic: EPIC-001
- Architecture notes: _(filled by architect: ADR / design doc links)_

## Change log
- 2026-11-07: Created.
- 2026-11-07: Added dashboard navigation to the role selection after a primary tool failure.
- 2026-11-07: Updated acceptance criteria to reflect the ordered Settings promotion behavior.
