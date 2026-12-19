# Copilot repository instructions

## Purpose

This repository is a FastAPI-based trading backend that also includes a browser dashboard, stock/news ingestion, AI-assisted analysis, and a data model that is evolving toward canonical stock identity, market-data provenance, and reproducible reporting.

The repository must be treated as a working prototype with real production-oriented concerns, including external API integration, database integrity, LLM usage, and incremental product evolution.

## Operating principles

- Use explicit, reviewable changes rather than broad rewrites.
- Prefer small, testable, incremental steps.
- Keep architecture and documentation aligned with implementation.
- Never change public behavior without updating the relevant documentation.
- Treat documentation and ADR updates as mandatory for meaningful changes.
- Keep changes safe by default and require escalation for destructive or production-affecting operations.
- Distinguish verified facts from assumptions and open risks.

## Repository reality

This repository currently includes:

- Python backend code and project configuration under `app/backend/`
- React/Vite frontend code and project configuration under `app/frontend/`
- Root-level Compose orchestration, Makefile, and repository documentation
- FastAPI application entry points and WebSocket support
- SQLAlchemy models and SQLite-backed persistence
- stock-market price and news ingestion flows
- LangChain / OpenAI / Mistral / Ollama integration
- a React/Vite frontend under `app/frontend/`, served through the local Nginx Compose service
- pytest-based automated tests
- GitHub Copilot instructions, specialist agents, and workflow customizations under `.github/`
- an ADR system under `docs/adr/`
- a maintained architecture and feature overview at `docs/architecture/overview.md`

## Required workflows

### Feature work

- Inspect the relevant modules before editing.
- Identify the affected domain model, API surface, docs, and tests.
- Add or update tests before or with the implementation.
- Keep the change scoped and incremental.
- Update docs and ADRs when the change introduces meaningful architecture or behavior changes.

### Bug fixing

- Reproduce the issue first.
- Identify the root cause rather than patching symptoms.
- Add a regression test whenever practical.
- Keep the fix minimal and explicit.
- Validate the relevant test scope after the fix.

### Refactoring

- Define the refactoring boundary and keep it narrow.
- Preserve current behavior unless the task intentionally changes it.
- Add or improve tests that capture current behavior.
- Update architecture documentation if the boundaries or responsibilities change.

### Dependency updates

- Check compatibility and security impact.
- Prefer targeted, low-risk dependency changes.
- Validate lint, tests, and build behavior after the upgrade.
- Document breaking changes and migration considerations.

### Security review

- Never hardcode secrets.
- Review external API calls, prompt-injection risk, logs, and user input handling.
- Treat LLM or external data ingestion as a security-sensitive boundary.
- Avoid silent suppression of security concerns.

## Documentation and ADR policy

All meaningful implementation work must include:

- required documentation updates
- architecture review of impact
- ADR creation or explicit justification for why an ADR is not needed

The repo must maintain:

- architecture overview documentation
- ADRs for meaningful design decisions
- documentation for user-visible behavior changes
- environment and configuration documentation updates when necessary

### Shared architecture context

- Use `docs/architecture/overview.md` as the shared, implementation-oriented context for architecture, product, and coding agents.
- Before a meaningful change, consult the relevant overview sections and verify them against source and tests.
- In the same change, update the overview when code changes affect available features, module responsibilities, data flow, persistence, interfaces, provider integrations, configuration, or operational behavior.
- Keep the update scoped to verified changes. If no architecture or feature context changed, do not add documentation churn.
- Use the `Architecture Context Maintainer` agent for repository-wide refreshes or when a change spans enough modules that a focused documentation pass is helpful.

## Required commands

Use the repo’s existing Python tooling and project conventions.

Common validation commands:

- `make test`
- `make sync`
- `make build` (requires Node.js/npm and uv)

For the app:

- `make run`
- `docker compose up --build` for the local frontend/backend/PostgreSQL stack

If Docker or GitHub Actions are introduced later, use GitHub-hosted CI and Docker-based local validation only when explicitly needed.

## Repository conventions

- Prefer SQLAlchemy models and session-based patterns already used in `app/backend/src/models` and `app/backend/src/database`.
- Keep API and WebSocket flows consistent with the existing FastAPI patterns.
- Preserve compatibility with existing stock/news/value use cases where possible.
- Maintain explicit market-data provenance, source, and identity semantics as the system evolves.
- Keep domain logic coherent and avoid mixing unrelated concerns into one module.

## Definition of done

A change is not complete until:

- the scope matches the approved task
- tests are added or updated as needed
- relevant validation runs successfully
- docs are updated if behavior or configuration changed
- architecture impact is reviewed
- ADR is created or explicitly waived
- no secrets or sensitive data are added
- final summary clearly identifies assumptions and remaining risk

## Escalation policy

Stop and request clarification when:

- requirements are ambiguous or conflicting
- a destructive or data-loss operation is implied
- the change would alter public API contracts without clear agreement
- a dependency update has uncertain compatibility impact
- a production deployment or infrastructure change is implied
- the change would require a broad rewrite without a clear scope
- security or data exposure concerns remain unresolved

## Copilot agent policy

Use a modular workflow of specialist agents instead of one oversized agent. The repository’s agent set should include:

- Apply `.github/instructions/coding-rules.instructions.md` to all code changes, in addition to the applicable scoped instructions below.
- workflow orchestration
- repository analysis
- feature implementation
- bug diagnosis
- architecture review
- testing and quality validation
- security and dependency review
- documentation and ADR governance
- distinct UX review, UI implementation, and visual design specialization for frontend work
- infrastructure guidance for Docker/GitHub-hosted CI future work
- GitHub branch synchronization and pull-request operations, with explicit user authorization and safe branch handling

This is a Python-first repository, but frontend work is present and must be treated as a separate discipline from UX review.
