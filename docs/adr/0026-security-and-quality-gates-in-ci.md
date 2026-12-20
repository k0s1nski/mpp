# ADR 0026: Security and quality gates in CI/CD

- Status: proposed (owner asked 2026-12-19: "Add security checks in ci cd. I want at least
  trivy or equivalent. sonarqube for quality or something equivalent. This meant to be a
  financial application so be very agresive with security.")
- Date: 2026-12-19
- Related: ADR 0018 (Helm chart, GHCR images), ADR 0021 (authentication, column
  encryption), ADR 0023 (write-only secrets)

## Context

The application holds bank balances, transactions, IBANs, TOTP secrets, API keys and an
Enable Banking private key, and the repository is public. CI ran lint, tests, the API
contract check, builds and browser tests, but nothing looked for vulnerable dependencies,
leaked secrets, insecure code, insecure infrastructure files or insecure workflows, and the
published images were neither scanned nor signed. Actions were referenced by moving tags
(`@v4`), base images by moving tags (`python:3.11-slim`).

A first local run of the tools below found: a critical remote-code-execution advisory in
Vite 7.3.7, a critical TLS-spoofing advisory in anyio, high advisories in urllib3 and
soupsieve, untrusted Google News RSS parsed with the standard XML parser (entity
expansion), an end-of-life nginx 1.27 base image with critical OpenSSL and brotli
advisories, a frontend image with no explicit non-root user, and the `gosu` binary (old Go
runtime, one critical advisory) left in the backup image although it is never used. All are
fixed in the same change.

## Decision

Every check below **fails the run** on a finding. A finding is accepted only in a reviewed
file with its reason: `.trivyignore.yaml`, `.gitleaksignore`, or an inline
`# nosec <id>  # reason` for Bandit. No check is "report only" except the Code Scanning
uploads, which list every severity next to the gate.

| Area | Tool | Workflow | Gate |
|---|---|---|---|
| Dependencies, secrets, Dockerfile / Helm / Kubernetes misconfiguration | Trivy (`trivy.yaml`) | `security.yml` › Trivy repository | MEDIUM, HIGH, CRITICAL with a fix available |
| Built images (OS packages, libraries, secrets) | Trivy | `security.yml` › Trivy images (every PR); `images.yml` before any push | same; nothing is pushed when it fails |
| Secrets in the whole git history | Gitleaks (pinned, checksum verified) | `security.yml` › Gitleaks | any finding |
| Static analysis, Python and TypeScript, GitHub Actions | CodeQL, `security-and-quality` suite | `security.yml` › CodeQL | alerts in Code Scanning; enforced by the ruleset (below) |
| Python static analysis | Bandit (`make security-sast`) | `security.yml` › Bandit | every severity, medium confidence and above |
| Advisories in locked packages | pip-audit on `uv.lock` (runtime and dev), `npm audit --audit-level=low`, `npm audit signatures` | `security.yml` › Dependency advisories | any advisory; any package without a valid registry signature |
| New dependencies in a PR | GitHub dependency review | `security.yml` (PRs) | any advisory from low; AGPL and SSPL licences |
| Workflow security | zizmor (pedantic persona), actionlint | `security.yml` › Workflow security | any finding |
| Code quality | SonarQube Cloud (`sonar-project.properties`), backend coverage from `make coverage`, dashboard coverage from the browser tests (`E2E_COVERAGE=1`: `vite-plugin-istanbul` instruments `src/`, `e2e/coverage-report.ts` writes `lcov.info`; added 2026-12-20 when the gate counted the new React code as uncovered) | `quality.yml` | quality gate (`sonar.qualitygate.wait=true`); missing `SONAR_TOKEN` fails too |
| Repository practices | OpenSSF Scorecard | `scorecard.yml` | findings in Code Scanning |

Supply chain:

- Every action is pinned to a full commit SHA with its version in a comment; base images
  and the Playwright CI image are pinned by digest; Trivy, Gitleaks, actionlint, zizmor,
  Bandit and pip-audit are pinned by version (Gitleaks and actionlint also by SHA-256).
- Workflows start from `permissions: {}` and grant each job only what it needs, with a
  comment per write permission; checkouts do not keep the token (`persist-credentials:
  false`); matrix values reach shell commands through environment variables only.
- `images.yml` builds without a shared cache, scans, then pushes with an SBOM and SLSA
  provenance (`mode=max`), signs the digest with cosign (keyless, GitHub OIDC) and adds a
  GitHub build attestation. Verification commands are in the workflow header.
- Dependabot (`.github/dependabot.yml`) proposes weekly grouped updates for actions, uv,
  npm and base-image digests (7-day cooldown except security updates), keeping Python
  3.11, Node 22 and PostgreSQL 16 lines.
- The scheduled security run is daily, so a new advisory against unchanged code is caught.

Code changes made to pass the gates: Google News RSS parsed with `defusedxml` and capped at
2 MiB; `requires-python >= 3.11.5` so the lock holds a single, patched soupsieve; Vite
7.3.8, anyio 4.14.2, urllib3 2.8.1; nginx-unprivileged 1.31 with `apk upgrade` and an
explicit `USER 101`; Debian upgrades and no system pip/setuptools/wheel in the backend
image, and no uv binary or uv cache left in it (its Rust crates had advisories); `apk upgrade`, no `gosu`, and age 1.4.0 built from source with the current Go toolchain (the release binaries carried Go standard-library advisories) in the backup image; the standalone CronJob no longer
uses `:latest`.

## Alternatives considered

- **Self-hosted SonarQube Community**: needs a server, a database and upgrades for one
  repository, and its community edition has no pull-request analysis. SonarQube Cloud is
  free for public repositories.
- **Semgrep**: overlaps CodeQL and Bandit for this code base; its registry rules need
  network access at scan time. Can be added later.
- **Snyk / Mend**: account and quota limits; Trivy, pip-audit, npm audit and dependency
  review cover the same advisories.
- **Report-only first, gate later**: rejected by the owner's "very aggressive" request;
  the findings of the first run were fixed instead.

## Consequences

- A pull request cannot pass while it adds a known-vulnerable package, a secret, an
  insecure Dockerfile or workflow, or fails the Sonar quality gate.
- A new advisory against an existing dependency turns `main` red the next morning, before
  any feature work. This is intended; the fix is usually the Dependabot PR.
- Upstream images can lag behind Alpine/Debian fixes; the `apk/apt upgrade` steps cover
  most of it, otherwise the finding is fixed by a base-image bump or accepted in
  `.trivyignore.yaml` with a reason and an expiry (`expired_at`).

## Risks

- False positives can block merges; each acceptance must be reviewed in the PR that adds it.
- Third-party actions are trusted at their pinned SHA; zizmor's online audits check for
  impostor commits and known-vulnerable actions.
- PostgreSQL itself (Helm chart and Compose `postgres:16-alpine`) is not rebuilt by this
  repository, so its image is not gated; its `gosu` advisory is upstream.

## Migration or rollout plan

1. Merge the PR (all checks green except SonarQube until step 2).
2. Owner: on sonarcloud.io, sign in with GitHub, import `k0s1nski/mpp` into the
   `k0s1nski` organization (project key `k0s1nski_mpp`), turn off Automatic Analysis, create
   a token and save it as the repository secret `SONAR_TOKEN`.
3. Owner: in Settings › Code security, turn on the Dependency graph (dependency review
   needs it). In GitHub › Settings › Rules, require the checks of `CI`, `Security` and
   `Code quality` on `main`, and Code Scanning results with "Security alerts: High or
   higher" and "Alerts: Errors"; turn on secret scanning push protection and Dependabot
   security updates (Settings › Code security).

## Validation plan

All gates were run locally on this change: Trivy repository scan clean at MEDIUM and above,
Gitleaks clean over 97 commits with one reviewed fingerprint, Bandit clean at every
severity, pip-audit and npm audit clean, zizmor (pedantic) and actionlint clean, 362
backend tests pass. The image gates and CodeQL run for the first time in the PR.

## Related code

`.github/workflows/security.yml`, `quality.yml`, `scorecard.yml`, `images.yml`, `ci.yml`,
`.github/dependabot.yml`, `trivy.yaml`, `.trivyignore.yaml`, `.gitleaksignore`,
`sonar-project.properties`, `Makefile` (`coverage`, `security*`), `SECURITY.md`,
`docs/operations/security-ci.md`.
