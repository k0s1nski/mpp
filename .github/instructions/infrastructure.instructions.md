---
description: "Use when changing Docker, deployment manifests, GitHub Actions, environment examples, build commands, or operational configuration."
applyTo:
  - "app/backend/Dockerfile"
  - "app/frontend/Dockerfile"
  - "app/frontend/nginx.conf"
  - "compose.yaml"
  - "deploy/**"
  - ".github/workflows/**"
  - "Makefile"
  - "app/backend/alembic.ini"
  - ".env.example"
---

# Infrastructure instructions

## Scope

Applies to future Docker, GitHub Actions, environment config, and deployment preparation work.

## Requirements

- keep CI/CD GitHub-only unless there is explicit approval for another platform
- prefer explicit and reviewable workflow files over opaque automation
- document operational and rollback assumptions
- keep security-sensitive values out of repository files
- validate Docker build and workflow assumptions with minimal, targeted checks

## ADR requirement

Any significant deployment or infrastructure direction change must have an ADR and architecture note entry.
