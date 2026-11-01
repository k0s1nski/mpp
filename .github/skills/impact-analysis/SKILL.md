# Impact Analysis

## Purpose

Assess what a change may affect before implementation.

## When to use

Use before implementing any substantial feature, refactor, or model change.

## Procedure

1. Identify entry points and public contracts.
2. Trace dependencies and affected modules.
3. Identify tests and docs impacted by the change.
4. Evaluate architecture and ADR impact.
5. Ensure the scope is explicit and incremental.

## Expected output

- impacted files
- risk areas
- shallow vs deep dependencies
- test plan
- documentation needs

## Failure conditions

- assumptions replace evidence
- scope is not explicit
- public API impact is ignored
