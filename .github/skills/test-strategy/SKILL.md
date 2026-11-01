# Test Strategy

## Purpose

Ensure meaningful validation for the changed behavior.

## When to use

Use before coding, during implementation, and before final validation.

## Procedure

1. Identify the behavior to protect.
2. Add or update tests for the intended behavior.
3. Prefer the smallest relevant validation scope.
4. Run targeted tests before broader checks.
5. Verify that the fix does not regress nearby behavior.

## Expected output

- test coverage summary
- commands run
- pass/fail result
- remaining risk

## Failure conditions

- no test for a changed behavior
- tests are only mock assertions
- failing tests are ignored
