# Trading Back Helm chart

One `helm install` deploys the whole Trading Back (MPP) stack:

| Component | Kind | Notes |
| --- | --- | --- |
| PostgreSQL 16 | StatefulSet + Service + PVC | Bundled by default, or point to an external database |
| Backend (FastAPI) | Deployment + Service | Alembic migrations run at startup; waits for PostgreSQL |
| Frontend (nginx + React) | Deployment + Service + ConfigMap | Proxies `/api` to the backend |
| Daily collector | API built-in scheduler (ADR 0025); optional CronJob | Collection at 18:45 Paris, banks at 07:00 and 13:00, catch-up after downtime |
| Ollama | Deployment + Service + PVC | Optional local LLM, off by default |
| Ingress | Ingress | Optional, with optional cert-manager TLS |
| Mobile gateway (nginx) | Deployment + Service (LoadBalancer) + ConfigMap + Secret | Optional, for the Android app |
| Secrets | Secret | PostgreSQL password and Fernet settings key generated for you |

Requirements: Kubernetes 1.27+, Helm 3, a default StorageClass (or set
`postgresql.persistence.storageClass`). For TLS: an ingress controller, cert-manager and a
ClusterIssuer.

## 1. Images

The `Publish images` GitHub workflow builds both images on every push to `main` (tag
`latest` and `sha-<commit>`) and on `v*` tags (tag `X.Y.Z`), and pushes them to:

- `ghcr.io/k0s1nski/mpp/backend`
- `ghcr.io/k0s1nski/mpp/frontend`

The repository is private, so the packages are private too. Give the cluster a pull secret
(a GitHub personal access token with `read:packages`):

```sh
kubectl create namespace mpp
kubectl -n mpp create secret docker-registry ghcr-pull \
  --docker-server=ghcr.io --docker-username=k0s1nski --docker-password=<token>
```

To build them yourself instead:

```sh
docker build -f app/backend/Dockerfile  -t <registry>/mpp-backend:<tag>  .
docker build -f app/frontend/Dockerfile -t <registry>/mpp-frontend:<tag> .
```

## 2. Install

Minimal install, reached through `kubectl port-forward`:

```sh
helm upgrade --install mpp deploy/helm -n mpp --create-namespace \
  --set 'imagePullSecrets[0].name=ghcr-pull' \
  --set secrets.openaiApiKey=sk-...            # optional, only for LLM summaries

kubectl -n mpp port-forward svc/mpp-trading-back-frontend 8080:80
# open http://localhost:8080
```

With an ingress on your own host:

```sh
helm upgrade --install mpp deploy/helm -n mpp --create-namespace \
  --set 'imagePullSecrets[0].name=ghcr-pull' \
  --set ingress.enabled=true \
  --set ingress.className=nginx \
  --set ingress.host=mpp.example.com
```

### Optional HTTPS with a cert-manager ClusterIssuer

Turn on TLS and name your ClusterIssuer. The chart adds the
`cert-manager.io/cluster-issuer` annotation and a `tls` block; cert-manager then issues the
certificate into the `<release>-trading-back-tls` Secret (or `ingress.tls.secretName`).

```sh
helm upgrade --install mpp deploy/helm -n mpp \
  --reset-then-reuse-values \
  --set ingress.tls.enabled=true \
  --set ingress.tls.clusterIssuer=letsencrypt-prod
```

```sh
kubectl -n mpp get certificate      # READY=True once issued
```

The browser origin used by the Settings page (`TRUSTED_SETTINGS_ORIGINS`) follows the
ingress host and scheme automatically, so switching to HTTPS needs no other change.

For an internal name such as `mpp.home.lan`, create your own authority first
([internal-https.md](../../docs/operations/internal-https.md)) and use
`ingress.tls.clusterIssuer=internal-authority`. Its certificate, to install on your devices, is
then at `/autorite.crt`.

A values file is easier to keep than `--set` flags:

```yaml
# my-values.yaml
imagePullSecrets:
  - name: ghcr-pull
image:
  backend:
    tag: sha-1a2b3c4      # pin a build instead of latest
  frontend:
    tag: sha-1a2b3c4
ingress:
  enabled: true
  className: nginx
  host: mpp.example.com
  tls:
    enabled: true
    clusterIssuer: letsencrypt-prod
secrets:
  openaiApiKey: sk-...
```

```sh
helm upgrade --install mpp deploy/helm -n mpp -f my-values.yaml
```

## 3. Values

| Key | Default | Description |
| --- | --- | --- |
| `imagePullSecrets` | `[]` | Pull secrets for the app images |
| `image.backend.repository` / `.tag` | `ghcr.io/k0s1nski/mpp/backend` / chart `appVersion` (`latest`) | Backend image (also used by the collector) |
| `image.frontend.repository` / `.tag` | `ghcr.io/k0s1nski/mpp/frontend` / `latest` | Frontend image |
| `image.*.pullPolicy` | `Always` | Use `IfNotPresent` when you pin a tag |
| `config.llmProvider` | `openai` | `openai`, `mistral` or `ollama` |
| `config.openaiModel` | `gpt-4o-mini` | OpenAI model |
| `config.mistralModel` | `mistral-small-latest` | Mistral model |
| `config.ollamaBaseUrl` | `""` | Empty uses the bundled Ollama when `ollama.enabled` |
| `config.ollamaModel` | `llama3.2` | Ollama model |
| `config.summaryPriceHistoryDays` | `14` | Summary context (7-30) |
| `config.summaryNewsArticlesPerScope` | `5` | Summary context (5-10) |
| `config.extraTrustedOrigins` | `[]` | Extra origins allowed to save settings |
| `config.extraEnv` | `[]` | Extra env vars for backend and collector |
| `secrets.existingSecret` | `""` | Use your own Secret (keys `postgres-password`, `settings-encryption-key`, `openai-api-key`, `mistral-api-key`) |
| `secrets.postgresPassword` | generated | Only used on first install of the bundled database |
| `secrets.settingsEncryptionKey` | generated | Fernet key that encrypts saved credentials |
| `secrets.openaiApiKey` | `""` | OpenAI API key |
| `secrets.mistralApiKey` | `""` | Mistral API key |
| `backend.replicaCount` | `1` | Keep at 1: task state is in memory |
| `backend.resources`, `frontend.resources`, `collector.resources` | see `values.yaml` | Requests/limits |
| `backend.scheduler.enabled` | `true` | The API runs the collection and bank syncs itself |
| `backend.scheduler.collectionTime` / `.bankSyncTimes` / `.timeZone` | `18:45` / `07:00,13:00` / `Europe/Paris` | When |
| `collector.enabled` | `false` | Also deploy the CronJob (a run counts for the scheduler's slot) |
| `collector.schedule` / `collector.timeZone` | `0 2 * * *` / `Etc/UTC` | When it runs |
| `collector.suspend` | `false` | Pause collection |
| `postgresql.enabled` | `true` | Bundled database; `false` uses `externalDatabase.*` |
| `postgresql.persistence.size` / `.storageClass` | `5Gi` / default | Database volume |
| `externalDatabase.host` / `.port` / `.database` / `.username` | `""` / `5432` / `trading` / `trading` | External PostgreSQL |
| `ollama.enabled` | `false` | Deploy Ollama in the cluster |
| `ollama.models` | `[llama3.2]` | Models pulled when Ollama starts |
| `ollama.persistence.size` | `20Gi` | Model cache volume |
| `ingress.enabled` | `false` | Create an Ingress |
| `ingress.className` | `""` | Ingress class (`nginx`, `traefik`...) |
| `ingress.host` | `mpp.example.com` | Public host name |
| `ingress.annotations` | `{}` | Extra annotations |
| `ingress.tls.enabled` | `false` | HTTPS through cert-manager |
| `ingress.tls.clusterIssuer` | `letsencrypt-prod` | ClusterIssuer name |
| `ingress.tls.secretName` | `<release>-trading-back-tls` | Certificate Secret |
| `mobile.enabled` | `false` | Gateway for the Android app, with its own load-balancer address (ADR 0031, `docs/operations/android.md`) |
| `mobile.consoleHost`, `mobile.homeNetworks`, `mobile.urls` | empty | Internal name, home networks and addresses given to the app; required when enabled |
| `mobile.edgeAddresses` | `[]` | Your internet proxy; empty means no outside listener |
| `mobile.tls.enabled` / `.clusterIssuer` | `true` / `internal-authority` | HTTPS on the internal address (ADR 0032, needs cert-manager) |
| `mobile.service.loadBalancerIP` / `.annotations` | empty | Address asked from the load balancer |
| `podSecurityContext`, `containerSecurityContext` | non-root 10001, read-only root fs | App container security |

Each component also accepts `nodeSelector`, `tolerations` and `affinity`.

When upgrading with `secrets.existingSecret`, add the `mistral-api-key` key to
that Secret before upgrading the chart; it may contain an empty value when
Mistral is not used.

## 4. Operations

- **Run a collection now:** **Actualiser les données** in the app, or with `collector.enabled=true`:
  `kubectl -n mpp create job --from=cronjob/mpp-trading-back-collector manual-$(date +%s)`
- **Logs:** `kubectl -n mpp logs deploy/mpp-trading-back-backend`
- **Upgrade:** back up the database, then
  `helm upgrade mpp deploy/helm -n mpp --reset-then-reuse-values --wait --timeout 10m`
  (Helm 3.14+). It takes the chart's new image tags and keeps your own values; plain
  `--reuse-values` keeps the old images, so the version would not change. The
  backend uses the `Recreate` strategy, so a new version migrates the schema alone.
- **Rollback:** `helm rollback mpp -n mpp`. Alembic does not downgrade the schema on
  rollback; take a backup before upgrading across migrations.
- **Backup:** set `backup.enabled=true` and `backup.ageRecipients[0]=age1...` (your age
  public key): a CronJob writes an encrypted dump each night to a PVC kept on uninstall (or
  `backup.persistence.existingClaim`). Copy it off the cluster. Restore steps, the drill and
  the list of keys to keep are in `docs/operations/backup.md`.
- **Uninstall:** `helm uninstall mpp -n mpp`. The database PVC, the Ollama PVC and the
  generated Secret are kept on purpose, so a reinstall finds the same data and keys.
  Delete them by hand to start from scratch:
  `kubectl -n mpp delete pvc -l app.kubernetes.io/instance=mpp` and
  `kubectl -n mpp delete secret mpp-trading-back-secrets`.

## Not deployed

The read-only MCP server (`python -m mcp_server.server`) talks over stdio to Claude Desktop
on your own machine, so it is not a cluster service. Run it locally against the cluster
database through `kubectl port-forward svc/mpp-trading-back-postgresql 5432` if needed.

## Security notes

Chart workloads disable automatic service-account token mounts because none of them needs
to call the Kubernetes API. This also avoids a projected-token mount path requiring writes
to containers that use a read-only root filesystem.

Every page and API call needs a login with a TOTP code (ADR 0021). Until the first account
exists, the **Premier lancement** screen is open to whoever reaches the app: create it
before exposing the ingress outside your network, then follow
[docs/operations/external-access.md](../../docs/operations/external-access.md).
