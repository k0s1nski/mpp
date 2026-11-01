---
description: "Use when changing README, architecture documentation, ADRs, product documentation, or runtime/configuration guidance."
applyTo:
  - "README.md"
  - "docs/**/*.md"
---

# Documentation instructions

## Purpose

Ensure code and behavior documentation remain accurate, synchronized, and reviewable.

## Required behavior

- update docs in the same change as the implementation
- document user-visible behavior changes, config changes, and API changes
- keep architecture documentation current with actual implementation
- treat `docs/architecture/overview.md` as shared onboarding context for architecture, product, and implementation agents; update it when documented behavior or boundaries change
- distinguish features exposed through an API/UI or operational workflow from schema-only or currently unwired code
- create or update ADRs when decisions have meaningful long-term consequences

## Required checks

- README
- config examples and environment references
- architecture notes
- ADRs
- operational or deployment notes when relevant

## Never do

- ship undocumented behavior changes
- leave stale or contradictory architecture notes behind
- create low-value ADRs for trivial changes
