# Security policy

mpp (Trading Back) holds personal financial data: bank balances and movements, IBANs,
authentication secrets and provider keys. Please report vulnerabilities privately.

## Reporting a vulnerability

Use GitHub's private vulnerability reporting: **Security › Report a vulnerability** on
this repository. Do not open a public issue or pull request for a vulnerability.

Include the affected version or commit, steps to reproduce and the impact you expect.
You will get an answer within 7 days.

## Supported versions

Only the latest `main` and the images published from it are supported.

## How the code is checked

Every pull request and a daily run go through dependency, secret, static-analysis,
container, workflow and quality gates; see [ADR 0026](docs/adr/0026-security-and-quality-gates-in-ci.md)
and [docs/operations/security-ci.md](docs/operations/security-ci.md). Published images
are signed with Sigstore cosign and carry an SBOM and SLSA provenance.
