# 0001: Record architecture decisions for this repository

- Status: accepted
- Date: 2026-10-04

## Context

This repository is evolving from a simple CRUD-oriented trading app into a more explicit system with canonical stock identity, market-data provenance, news ingestion, and AI-assisted analysis/report workflows. The project also includes a browser dashboard and a Python backend, which increase the risk of architecture drift without governance.

## Problem

Without recorded decisions, the team may lose clarity around:

- stock identity semantics
- provider metadata and source provenance
- report-generation responsibilities
- frontend UX vs UI ownership
- long-term deployment and infrastructure strategy
- documentation synchronization requirements

## Decision

We will keep an explicit ADR process for architecture-significant decisions. All important decisions that affect interfaces, persistence, external provider integration, or deployment assumptions will be documented in this directory. This includes the searchable stock selector pattern, which introduces a market search API contract for the frontend and a public `/api/stocks/search` endpoint that must be documented and reviewed alongside the app’s existing CRUD behavior.

## Alternatives considered

1. Skip ADRs and rely on repo memory only.
   - Rejected because the system is growing and decisions are becoming nontrivial.
2. Use ad hoc comments in code.
   - Rejected because they are harder to review and less durable than a formal ADR.
3. Add a large, centralized governance system immediately.
   - Rejected as unnecessarily heavy for the current small-team workflow; the repo will use a minimal but disciplined ADR structure.

## Consequences

Positive:

- better technical continuity across work
- easier review of architecture-sensitive changes
- clearer documentation of tradeoffs
- improved maintainability for data model and frontend decisions

Negative:

- requires discipline to keep ADRs current
- adds process overhead for small changes

## Risks

- ADR drift if implementation changes without updating the record
- overuse of ADRs for low-impact decisions
- uneven adoption if team members do not follow the review policy

## Migration or rollout plan

- use the ADR template for new decisions
- create ADRs only for architecture-significant changes
- update ADRs when a decision changes in practice
- require documentation sync with any code change that affects the documented decision

## Validation plan

The repository’s architecture and documentation review workflow will check whether any architecture-impacting change includes an ADR or an explicit reason it was skipped.

## Related code

- `app/backend/src/models/stocks.py`
- `app/backend/src/agents.py`
- `app/backend/src/config.py`
- `app/backend/src/main.py`

## Related issues or pull requests

Not applicable at creation time.
