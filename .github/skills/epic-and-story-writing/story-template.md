---
id: US-NNN-MM
epic: EPIC-NNN
title: <Short title>
type: feature            # feature | nfr | spike | tech-enabler
status: Draft            # Draft | Ready | In Architecture | In Progress | Done | Deprecated
priority: Must           # Must | Should | Could | Won't
size: S                  # XS | S | M | L (L must be split)
depends_on: []           # e.g. [US-NNN-01]
---

# US-NNN-MM: <Title>

**As a** <actor>,
**I want** <capability>,
**so that** <benefit>.

## Context
<Optional: business rules, background, links to docs.>

## Acceptance criteria

### AC1: <name> (happy path)
- **Given** <precondition>
- **When** <action>
- **Then** <observable result>

### AC2: <name> (error / edge case)
- **Given** ...
- **When** ...
- **Then** ...

## Business rules
- BR1: ...

## Non-functional criteria
- <Measurable NFR specific to this story, or reference to an NFR story>

## Constraints
- <Mandated tech/compliance, if any>

## Out of scope
- ...

## Open questions / assumptions
- ...

## Traceability
- Epic: EPIC-NNN
- Architecture notes: _(filled by architect: ADR / design doc links)_

## Change log
- YYYY-MM-DD: Created