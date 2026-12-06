# ADR 0016: Run the manual stock update workflow as an asynchronous task

- Status: Superseded by ADR 0017
- Date: 2026-11-28

## Context

`POST /api/run-agent` and `POST /run-agent` ran `update_stocks_workflow()`
inside the request. The workflow synchronizes news and fetches a price per
stock under provider rate limits, which can take minutes. Both routes returned
HTTP 200 with `{"status", "message", "data"}` and put raw exception text in
error responses. Neither route had an origin check, and because they take no
body they are CORS "simple requests" that any page in the operator's browser
could trigger.

## Problem

Long synchronous requests time out, concurrent runs could overlap, error
responses leaked internal details, and cross-site requests could consume
provider and LLM quota.

## Decision

- `POST /api/run-agent` queues the workflow on a single-worker, process-local
  executor and returns HTTP 202 with `{"task_id", "status": "queued"}`.
- A submission while a run is queued or running returns HTTP 409.
- `GET /api/run-agent/{task_id}` returns `task_id`, `status`
  (`queued`/`running`/`succeeded`/`failed`) and a sanitized `error` naming the
  task ID for log lookup. Unknown or expired IDs return 404. No result payload
  is returned.
- Completed records are pruned lazily after one hour and beyond 100 records,
  mirroring ADR 0011.
- Both POST routes require an `Origin` listed in `TRUSTED_SETTINGS_ORIGINS`
  (`require_same_origin`, as for settings). This is defense in depth, not
  authentication.
- `POST /run-agent` is kept as a **deprecated** alias with the same new
  contract.

The same review also applied the origin check to the `/api/ws` WebSocket
handshake (closed with code 1008 otherwise), since browsers do not apply CORS
to WebSockets.

## Alternatives considered

- **Keep it synchronous:** request timeouts and no concurrency guard.
- **Fold it into `/api/collection/run`:** that is a different pipeline
  (historical prices and summaries).
- **Durable job queue:** not justified at current scale.
- **Remove `/run-agent`:** rejected for now; the path is kept but deprecated.

## Consequences

- **Breaking change:** clients that expected HTTP 200 with
  `status`/`message`/`data` must poll the task endpoint instead. No in-repo
  frontend caller exists.
- Callers without a trusted `Origin` header (e.g. plain `curl`) receive 403
  from the POST routes; send an allowed `Origin` header to script them.
- `succeeded` reflects the news-sync result; per-stock price failures are only
  logged. A database with no stocks reports `failed`.
- Task state is lost on restart and not shared across processes.
- The run-agent and manual-collection queues are separate, so the two can
  overlap; news sync stays guarded by its database lease, price fetches are not.

## Risks

- Overlapping run-agent and collection runs can contend for provider rate
  limits.
- The API remains unauthenticated and must stay on a trusted network.

## Migration or rollout plan

Update any script calling either run-agent path to send a trusted `Origin`
header, accept 202, and poll `GET /api/run-agent/{task_id}`. Remove the
deprecated `/run-agent` alias in a later release.

## Validation plan

`tests/test_agent_runs.py` covers queueing, the legacy alias, 409 for queued
and running tasks, sanitized failures, failed submissions, pruning, 404, and
origin rejection. `tests/test_websocket_handler.py` covers the WebSocket
origin check.

## Related code

- `app/backend/src/api/agent_runs.py`
- `app/backend/src/api/settings.py` (`require_same_origin`)
- `app/backend/src/api/websocket_handler.py`
- `app/backend/src/services/price_sync.py`
