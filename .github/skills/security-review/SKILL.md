# Security Review

## Purpose

Review the security surface of a change before it is accepted.

## When to use

Use for dependency changes, external integrations, prompt handling, environment config, and data exposure concerns.

## Procedure

1. Review the changed attack surface.
2. Check user input validation, secrets, and API boundaries.
3. Evaluate prompt injection or untrusted-content risks.
4. Review logs and error handling for leakage.
5. Recommend remediation or escalation.

## Expected output

- security findings with severity
- recommended mitigations
- open risks and assumptions
- documentation notes if relevant
