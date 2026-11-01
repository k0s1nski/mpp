# Repository Discovery

## Purpose

Map the actual project architecture before implementing or reviewing a task.

## When to use

Use before feature work, bug fixes, refactors, or dependency changes.

## Required inputs

- user request
- repository state
- relevant config and docs

## Procedure

1. Identify the actual tech stack and runtime.
2. Inspect backend, frontend, database, tests, config, and docs.
3. Map affected modules and services.
4. Check whether docs or ADRs already exist.
5. Identify dependencies and likely change impact.

## Expected output

- architecture summary
- affected file list
- relevant risks and assumptions
- validation plan

## Validation checklist

- repo structure understood
- no unsupported assumptions
- impacted modules identified
- docs/ADR need assessed
