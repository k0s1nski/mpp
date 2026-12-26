# ADR 0018: Self-contained Helm chart for Kubernetes deployment

- Title: Self-contained Helm chart for Kubernetes deployment
- Status: accepted
- Date: 2026-12-06

## Context

The only Kubernetes artifact was a collector CronJob with a placeholder image and an
externally managed Secret. PostgreSQL, the API and the frontend had to be provisioned by
hand. The owner wants one `helm install` to bring up every component on their cluster,
with optional TLS through a cert-manager ClusterIssuer.

## Problem

Make Kubernetes a complete, repeatable deployment target without changing application code
or the Compose workflow.

## Decision

- Add `deploy/helm`, a chart with no chart dependencies. It deploys a
  single-instance PostgreSQL StatefulSet (official `postgres` image), the backend
  Deployment, the nginx frontend Deployment, the daily collector CronJob, an optional
  Ollama Deployment, and an optional Ingress.
- Alembic migrations keep running at backend startup (ADR 0015). The backend uses the
  `Recreate` strategy and an init container that waits for PostgreSQL.
- The chart generates the PostgreSQL password and the Fernet settings key on first
  install, reuses them on upgrade with `lookup`, and keeps the Secret on uninstall.
  An existing Secret can be supplied instead.
- Containers run as a non-root user with a read-only root filesystem. Kubernetes mounts
  the secrets readable by that user, so the chart bypasses the Compose entrypoint that
  needs root to copy secrets.
- Chart workloads disable automatic service-account token mounts because they do not call
  the Kubernetes API. This avoids unnecessary credentials and projected-token mount
  failures with read-only root filesystems.
- The frontend nginx configuration comes from a ConfigMap so the upstream is the
  release's backend Service.
- TLS is off by default; `ingress.tls.enabled` adds the `cert-manager.io/cluster-issuer`
  annotation with a configurable issuer name.
- A GitHub Actions workflow publishes backend and frontend images to GHCR, and CI lints
  and renders the chart.

## Alternatives considered

- Bitnami PostgreSQL subchart: rejected; extra dependency and image-licensing changes for
  a single-user app.
- Running migrations in a Helm hook Job: deferred; startup migrations already exist and a
  hook would duplicate them.

## Consequences

- One command deploys the whole stack; the chart is the only Kubernetes
  deployment. Since 2026-12-26 it sits directly in `deploy/helm/` (chart name and resource
  names unchanged) and the standalone collector manifest in `deploy/kubernetes/` is gone:
  use `collector.enabled`.
- Bundled PostgreSQL is single-instance; encrypted nightly backups are an opt-in CronJob
  since the aggregation work (`docs/operations/backup.md`).

## Risks

- Changing `secrets.postgresPassword` after the first install does not change the
  database password.
- GHCR images from a private repository need an image pull secret.

## Migration or rollout plan

Merge, let the image workflow publish `latest`, then `helm install`. Compose is unchanged.

## Validation plan

`helm lint`/`helm template` in CI. The backend, frontend and collector images were run
locally with the chart's user, read-only root filesystem, secret mounts and rendered nginx
configuration against the chart's PostgreSQL settings.

## Related code

`deploy/helm/`, `.github/workflows/images.yml`, `.github/workflows/ci.yml`.

## Related issues or pull requests

None yet.
