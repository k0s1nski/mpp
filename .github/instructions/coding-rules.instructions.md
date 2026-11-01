---
description: "Repository-wide coding rules for all Copilot agents."
applyTo: "**"
---

# Coding rules for agents

These rules apply to code changes across the repository. Follow the more specific
backend, frontend, documentation, infrastructure, and test instructions as well.

## Before changing code

- Read the affected implementation, its callers, relevant tests, and applicable
  documentation before editing.
- Confirm the requested behavior and preserve existing contracts unless the user
  explicitly approves a change.
- Treat source and tests as evidence of implemented behavior. Keep assumptions,
  desired behavior, and verified behavior distinct.
- Keep the change scoped. Do not bundle unrelated cleanup or speculative
  features.

## Implementation

- Follow the repository's existing patterns and naming. Prefer a small,
  explicit solution over new abstractions or dependencies.
- Validate inputs at trust boundaries, including HTTP requests, provider data,
  and LLM-generated content. Do not expose credentials or sensitive values in
  code, logs, tests, or documentation.
- Handle failures explicitly. Do not hide errors behind broad exception
  handling, silent defaults, or success-shaped fallback results.
- Preserve type safety. Use appropriate types, checks, and existing helpers;
  avoid unnecessary casts and duplicated domain logic.
- Keep interfaces and persistence changes deliberate. For database changes,
  follow the existing SQLAlchemy/Alembic patterns and preserve data unless a
  migration explicitly and safely says otherwise.
- For browser changes, preserve keyboard access, responsive behavior, and
  loading, empty, error, and stale-data states.

## Tests and validation

- Add or update tests for meaningful behavior changes. For bug fixes, capture
  the regression when practical.
- Test observable behavior and relevant boundary cases, not implementation
  details alone.
- Run the smallest relevant existing test or quality command, then broaden
  validation when the change or targeted results warrant it.
- Report the exact commands and results. Do not claim a check passed if it was
  skipped, failed, or not run.

## Documentation and decisions

- Update directly related user, configuration, operational, and architecture
  documentation when behavior or setup changes.
- Keep `docs/architecture/overview.md` aligned with verified code and tests.
- Record architecture-significant decisions in `docs/adr/`; for a narrow change
  that does not warrant an ADR, state why in the handoff or summary.
- Keep product requirements and roadmap choices in `docs/product/`. Do not
  present an implementation assumption as an approved product decision.

## Completion

- Review the complete change for scope, compatibility, security, and accidental
  edits before reporting completion.
- State affected files, tests and checks, documentation and ADR status,
  assumptions, and remaining risks.
