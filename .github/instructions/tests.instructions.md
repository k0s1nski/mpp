---
description: "Use when adding, changing, or validating backend tests, API contracts, persistence behavior, provider integrations, or frontend builds."
applyTo: "app/backend/tests/**/*.py"
---

# Test instructions

## Scope

Applies to any Python or frontend validation that verifies the repository’s expected behavior.

## Rules

- Add or update tests for meaningful behavioral changes.
- Prefer failing regression tests for bugs.
- Run the relevant test scope before broad validation.
- Use real behavior rather than mock-only assertions.
- Avoid disabling failing tests without a documented reason.
- Exercise database behavior against isolated temporary databases and provider/LLM behavior with deterministic boundary stubs; tests must not require live credentials or external services.
- Cover API/WebSocket validation and safe error behavior when changing those contracts. Test migrations against both a fresh schema and relevant legacy schemas when persistence changes.

## Required validation

- pytest for Python behavior
- additional checks when the change affects UI, data ingestion, or dependency configuration

## Final gate

No completion claim is valid without fresh test output in the session.
