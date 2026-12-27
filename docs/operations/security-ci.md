# Security and quality checks

Decision and reasons: [ADR 0026](../adr/0026-security-and-quality-gates-in-ci.md).

## What runs where

| Workflow | When | Jobs |
|---|---|---|
| `ci.yml` | PRs, pushes to `main` | lint, tests with coverage, API contract, builds, browser tests, Helm |
| `security.yml` | PRs, pushes to `main`, daily 04:17 UTC, by hand | Gitleaks, Trivy repository, Trivy images (backend, frontend, backup), CodeQL (Python, TypeScript, Actions, Kotlin), Bandit, pip-audit + npm audit + npm signatures, zizmor + actionlint, dependency review (PRs) |
| `quality.yml` | PRs, pushes to `main` | SonarQube Cloud with backend coverage (pytest) and dashboard coverage (browser tests instrumented with Istanbul, `E2E_COVERAGE=1`), quality gate enforced (80 % on new code) |
| `scorecard.yml` | pushes to `main`, weekly | OpenSSF Scorecard |
| `images.yml` | pushes to `main`, tags | build, Trivy gate, push with SBOM and provenance, cosign signature, build attestation |
| `android.yml` | changes to the app or to its server side | lint, tests, virtual phones (Android 12 and 16) against the real gateway; on `main`, APK signed and attested ([android.md](android.md)) |

Results of Trivy, CodeQL and Scorecard are in **Security › Code scanning**.

## Run the checks locally

```sh
make coverage          # tests + app/backend/coverage.xml
E2E_COVERAGE=1 make frontend-e2e E2E_ARGS="--project=desktop"  # browser tests + app/frontend/coverage/lcov.info
make security-sast     # Bandit, every severity
make security-deps     # pip-audit on uv.lock, npm audit
make security-secrets  # Gitleaks over the git history (needs gitleaks installed)
trivy fs .             # reads trivy.yaml: dependencies, secrets, IaC
docker build -f app/backend/Dockerfile -t mpp-backend:scan . && trivy image mpp-backend:scan
uvx zizmor --persona=pedantic .github/workflows
```

## When a check fails

1. **Fix first**: upgrade the package (`uv lock --project app/backend --upgrade-package X`,
   `npm install --prefix app/frontend X@version`), bump the base-image digest, or change
   the code. Dependabot usually has the PR ready.
2. **Accept only with a reason**, in the same PR, reviewed like code:
   - Trivy: `.trivyignore.yaml` (`id`, `paths`, `statement`, and `expired_at` for a
     vulnerability waiting for an upstream fix).
   - Gitleaks: add the fingerprint printed by the scan to `.gitleaksignore` with a comment.
   - Bandit: `# nosec B123  # reason` on the line.
   - SonarQube Cloud: mark the issue or hotspot in the Sonar UI with a comment.
3. Never commit a real secret, even to remove it later: rotate it instead, since the
   history is public.

## One-time set-up (repository owner)

- **SonarQube Cloud**: sign in on https://sonarcloud.io with GitHub, import
  `k0s1nski/mpp` into the `k0s1nski` organization (project key `k0s1nski_mpp`), turn off
  Administration › Analysis Method › Automatic Analysis, generate a token and add it as the
  repository secret `SONAR_TOKEN`. Until then `Code quality` fails on purpose.
- **Settings › Code security**: Dependency graph (the dependency review job fails with
  `Forbidden` until it is on), private vulnerability reporting, Dependabot alerts and
  security updates, secret scanning and push protection on.
- **Settings › Rules › Rulesets** for `main`: require a pull request, the status checks
  of `CI`, `Security` and `Code quality`, Code Scanning results (security alerts High or
  higher, alerts Errors), block force pushes.

## Verify a published image

```sh
cosign verify ghcr.io/k0s1nski/mpp/backend:<tag> \
  --certificate-identity-regexp '^https://github.com/k0s1nski/mpp/.github/workflows/images.yml@' \
  --certificate-oidc-issuer https://token.actions.githubusercontent.com
gh attestation verify oci://ghcr.io/k0s1nski/mpp/backend:<tag> --repo k0s1nski/mpp
```

## Android dependencies

Gradle refuses any file whose checksum is not in `app/android/gradle/verification-metadata.xml`,
and Trivy reads the exact versions of `app/android/app/gradle.lockfile`. After a version change,
Dependabot's included, run `make android-lock` on the branch, read the difference and commit it. It checks files, not their
descriptions (`verification-seed.xml` says why).

Kotlin waits for CodeQL, which reads the code while it compiles and stops on a version it does not know:
`.github/dependabot.yml` leaves out Kotlin 2.5 until CodeQL supports it.

## Playwright

`@playwright/test` and its Docker image go together: when Dependabot updates the package, put the same version
and its digest (`docker buildx imagetools inspect mcr.microsoft.com/playwright:v<version>-noble`) in `ci.yml`
and `quality.yml`, and the version in the `Makefile`. Otherwise every browser test fails at start.
