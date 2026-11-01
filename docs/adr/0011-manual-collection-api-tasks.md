# ADR 0011: Expose manual collection through an asynchronous task API

- Status: Accepted
- Date: 2026-10-31

## Context

The existing daily collection performs provider calls and report generation and
is run as a scheduled/one-shot process. A dashboard needs to trigger that work
without keeping an HTTP request open for its duration and needs to display
progress and failures.

## Problem

The API needs a way to accept all-stock or selected-stock collection requests
and expose queued, running, succeeded, and failed states without changing the
scheduled collector's existing entry point or data semantics.

## Decision

Expose `POST /api/collection/run` with an optional `stock_id` body and
`GET /api/collection/run/{task_id}` for polling. Execute work on a bounded
in-process thread pool and store status/result/error in a process-local task
registry. Reuse the daily collection pipeline for all-stock work. For a
selected stock, require that it is active and has at least one purchase lot
before enqueueing; otherwise return 422. Scope historical price ingestion and
summary generation to that stock; run existing date-wide news sync through its
existing database lease rather than creating a second news workflow.

Allow at most one manual task per process to be queued or running; reject
additional submissions with HTTP 409. On POST submission and GET polling,
prune completed task records older than one hour and trim excess completed
records to 100. Pruning is lazy: an expired task ID returns 404 once a POST or
GET triggers cleanup. A task that completes after a pruning pass can temporarily
put the completed-record count above 100. Return a generic failure message to
API clients and keep failure details in server logs rather than exposing
exception details in the task response.

The API currently has no authentication, consistent with the existing
application/API trust model and local-boundary deployment assumptions. Do not
expose it beyond a trusted boundary without adding authentication and rate
limits.

## Alternatives considered

- Keep the HTTP request open while providers run: rejected because external
  calls can exceed normal request timeouts.
- Add a durable task table or external queue: deferred because the current
  deployment has no worker/queue service and this dashboard action does not
  justify introducing migration and operational infrastructure.
- Use FastAPI response background tasks: rejected because polling status and
  concurrent queued work require state beyond the request's background
  callback.

## Consequences

- HTTP requests return promptly with a task ID, and the dashboard can poll a
  JSON status/result/error response.
- A selected-stock task can only be started for an active stock with purchase
  history; overlapping manual requests receive HTTP 409 until the active task
  finishes.
- Completed task records are process-local and pruned during POST submission or
  GET polling when older than one hour or when the completed-task count exceeds
  100. This cleanup is lazy; see the decision for its exact retention behavior.
- Failure responses are sanitized for clients. Operators must use server logs
  to diagnose failures.
- Collection work remains in the API process and can share existing provider,
  database, and summary code.
- A stock-specific request still invokes date-wide news sync because news
  synchronization and its lease are currently date-scoped; prices and summary
  generation are selected-stock scoped.
- Existing scheduled collection remains available through its unchanged
  command-line entry point.

## Risks

- Task state is volatile: process restart loses queued/running/completed tasks.
- Task state is local to one API process and cannot be reliably polled through
  a different worker/replica. Multi-worker deployment requires sticky routing
  or, preferably, a durable shared task store/queue.
- Work queued in the executor is not durable and may not finish during process
  shutdown. Provider calls and job execution need normal operational limits.
- The API is unauthenticated and assumes a trusted/local deployment boundary.
  Public or otherwise untrusted deployment requires authentication and
  rate-limiting controls.
