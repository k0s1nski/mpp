# ADR 0014: Use restricted remote MCP servers for market data and news

- **Status:** Superseded by ADR 0017
- **Date:** 2026-11-01
- **Updated:** 2026-11-07

## Context

The application used fixed Alpha Vantage and Marketaux integrations for stock
information and stock/industry news. A general-news search capability is also
needed. Provider selection must be managed through the existing Settings page,
with server credentials entered later and applied to collection at runtime,
including the scheduled collector.

The application has no login and is deliberately deployed only inside a
trusted/private environment. Remote endpoints can nevertheless receive
task-specific identifiers and search terms, so they must not receive holdings,
account data, or unrelated portfolio context.

Different providers expose different MCP argument and result schemas for
similar capabilities. Requiring each server to mirror application-specific
schemas prevents the application from using provider tools it could otherwise
map safely. The configured LLM can translate a bounded role request into
provider-specific calls and shape the returned data, but its tool access must
remain restricted to assignments explicitly enabled for that role. Discovered
metadata and tool results are untrusted and may be disclosed to the selected
LLM provider.

## Decision

- Use LangChain's built-in `langchain[mcp]` extra and `langchain.mcp.MCPAdapter`
  with FastMCP over remote Streamable HTTP only. Keep MCP SDK 2.x support.
- Persist a single MCP registry in the existing durable
  `application_settings` table. Encrypt the registry, including bearer tokens
  and API keys, with the existing Fernet settings key. Do not introduce data
  migrations or remove legacy provider configuration/history.
- Manage server add/edit/enable/disable/test/remove, tool discovery, and explicit
  role assignment from Settings. Adding a server performs a test and tool
  discovery; a failed test leaves the server saved with a failed status and no
  cached tools. A combined refresh repeats both operations, and a failed refresh
  clears the previous catalog so stale entries cannot be selected. Endpoint or
  credential edits clear test/discovery state and cached tools but preserve
  explicit role assignments. An enabled server is refreshed after an endpoint
  or credential edit and is disabled if the refresh fails; a disabled server
  remains disabled until its catalog can be refreshed and it is explicitly
  enabled. Roles are fixed: historical market prices, stock symbol search,
  stock news, industry news, and general-news search.
- Server enablement requires successful connection testing and tool discovery;
  role assignment is independent. The encrypted registry stores each validated
  tool's name, description, input schema, and output schema along with the
  last test/discovery outcome. Settings displays persisted check states and the
  saved tool catalog; credential values and schemas are not returned to the UI.
  Enabling repeats the live connection/tool-discovery check to reject stale status.
- Store each role's tools as an ordered list of `{server_id, tool}` references
  in the MCP registry. A list can span any configured servers. At runtime,
  expose only the explicitly assigned tools on enabled servers to that role's
  configured LLM; disabled assignments are ignored.
  Settings presents the fixed roles before server configuration and validates
  every selected tool against the saved catalog, without requiring the server
  to be reachable. MCP schemas remain metadata used for model tool calling;
  they are not checked against fixed role input/output contracts.
- Provide a manually invoked, one-time `POST /api/settings/mcp/auto-configure`
  convenience operation. It uses saved metadata from enabled configured
  servers (without rediscovering) and asks the already configured OpenAI or
  Ollama LLM provider to propose exact catalog choices for the fixed roles. The
  backend parses the proposal, confirms each choice is an exact saved server/tool
  pair, and saves ordered assignments. This does not execute MCP tools, create
  a background process, or send credentials to the LLM. Tool metadata is
  untrusted input.
- Treat discovery and LLM failures as failed operations: a failed server refresh
  clears its cached catalog; auto-configuration uses the currently saved catalog
  and does not replace saved assignments if the LLM request fails.
  Roles the LLM leaves unmatched, or whose proposal fails role validation, are
  cleared from the saved role assignments and listed in the response.
- Reject a stale auto-configuration result if the MCP registry changes while
  discovery and matching are in progress; do not overwrite the newer registry.
- For each market-data or news request, invoke the configured LLM with only the
  assigned tools for that role whose servers are enabled. The model chooses
  and calls tools; their responses are input to a bounded formatting call that
  returns the existing provider shape (for example, dated price rows). Reject
  model requests for tools outside that allowlist and fail visibly on LLM,
  tool, timeout, or formatting errors. Never execute discovered/unassigned
  tools or silently substitute another provider.
- Read legacy per-server `assignments: {role: tool}` registries as one-item
  role lists, preserving their order and content in memory. Persist the
  canonical ordered representation on the next settings mutation; do not
  discard assignments or require a data migration.
- Require configured server IDs to be unique because ordered role assignments
  reference servers by ID. The legacy per-server assignment field remains a
  compatibility projection and cannot represent a role's complete ordered
  cross-server tool list; the role-level assignment field is authoritative.
- Keep schemas as tool-calling metadata rather than role matching contracts.
  A tool may use provider-specific arguments and results; the LLM maps the
  application's bounded request to those arguments and converts returned data
  to the existing public provider shape. Validate and bound that final shape,
  but do not gate remote tool output against the former per-role MCP schemas.
  Never execute tools merely because they were discovered.
- Keep provider-specific adapters at the existing service boundaries so current
  collection and report persistence behavior is preserved. General-news search
  is a separate stateless API and does not persist results.
- Permit only public HTTPS endpoints on port 443, with no URL userinfo, query,
  or fragment. Disable proxies and redirects; verify TLS; bound timeouts, tool
  metadata, SSE events, response bytes, result counts, and field sizes.
- Keep configured endpoint URLs query-free. When an API key is configured,
  append it as the `apikey` query parameter only to outbound MCP requests; this
  supports EODHD without storing or returning the key as part of the endpoint.
- Resolve DNS on save, test, discovery, and each MCP session. Before each new
  TCP connection, resolve again, reject the complete answer set if any address
  is not globally routable, then connect directly to a vetted numeric address
  while retaining the original hostname for TLS SNI and certificate checking.
- Keep the dashboard's existing same-origin mutation checks and trusted/private
  deployment model. Do not add authentication in this change.
- Send only the input required by the selected role: a symbol, an industry,
  explicit news search terms, and bounded dates/limits. Never send holdings,
  account data, balances, or unrelated context.
- Read the same durable configuration database and encryption key in the
  scheduled collector. Registry edits apply immediately to both processes on
  their next request/job.

## Consequences

- Operators must configure an MCP server and explicitly assign tools before
  provider-backed collection can run. No provider tokens are
  bundled or required at install time.
- The registry/API contract now exposes ordered cross-server role assignments.
  Existing saved single-tool registries remain readable; a write upgrades
  their representation while retaining all role/tool references. Older
  clients that submit the legacy per-server assignment field continue to
  replace the selected role with that single tool.
- Each configured role request now depends on the configured LLM provider as
  well as its assigned MCP service. The LLM receives the role request, assigned
  tool schemas/descriptions, and tool results; with OpenAI this request data may
  leave the deployment, while an Ollama deployment sends it to the configured
  endpoint. Credentials are not sent to the LLM. Operators should assign only
  tools they trust and account for the configured LLM endpoint's data policy.
- Legacy registries with assignments on multiple servers are upgraded in
  server-list order because the old format had no cross-server ordering.
  Assignment order is retained for compatibility and stable display, not for
  primary/fallback behavior.
- API keys sent as query parameters are visible to the remote provider and may
  be recorded by its request infrastructure; they are encrypted at rest and
  never returned by the settings API.
- Auto-configuration sends names and descriptions for all enabled catalog
  tools to the configured LLM provider; it does not send schemas or credentials.
  Metadata is untrusted and may contain misleading instructions. The model
  proposes choices only; the backend verifies each exact catalog reference.
  This is a manual operation, not background automation.
- Runtime tool calls and responses are bounded. The model sees only the
  explicitly assigned tools for the current role, but can still choose an
  inappropriate one within that allowlist or misformat data; output-shape,
  size, URL, and date checks remain at the application boundary.
- The outbound network layer contains a small, deliberately pinned adapter to
  `httpcore2`'s async network-backend interface so DNS validation and address
  pinning cannot be separated by a second resolver call.
- LangChain 1.4's built-in `langchain[mcp]` extra uses FastMCP 4, which supports
  MCP SDK 2.x and accepts a prebuilt Streamable HTTP transport with an injectable
  HTTPX client factory. The application uses `MCPAdapter` and its documented
  underlying FastMCP client for discovery and restricted remote calls. Role-
  scoped tool schemas are bound to the configured chat model, but execution
  remains an explicit backend dispatch through assigned server/tool references.
- Keep the security-sensitive transport factory and role output shaping at the
  service boundary. The LangChain MCP API is currently beta, so pin its
  minimum version and run protocol/tool-scope tests on upgrades. The older
  standalone `langchain-mcp-adapters` 0.3.x line targets MCP SDK 1.x and is not
  used; the built-in integration avoids that SDK downgrade while providing
  FastMCP protocol/session handling.
- Existing Alpha Vantage/Marketaux data and settings remain in place. New
  execution writes provider identity `mcp`; existing records are not rewritten.
- Follow-up (2026-11-28): the direct Alpha Vantage (`utils/stockService.py`)
  and Marketaux (`utils/marketaux.py`) clients, their HTTP retry helper and
  its retry/pacing settings, and an unused crawler were removed because no
  workflow called them. Historical data and provider credential settings are
  kept.
- Amendment (2026-11-28): symbol search and price history no longer go through
  the LLM when the primary assigned tool fits: a tool that takes the role's
  input directly (`query`/`limit`, or `symbol`/`ticker`) and returns rows of
  objects is called with those arguments only, and the rows are mapped in code
  with the same bounds as the LLM path (bounded text, valid symbols, finite
  non-negative prices, integer volume, row cap). Reason: with a local model each
  LLM step took 15–30 s, autocomplete timed out, and long price histories were
  not rewritten as valid JSON. EODHD-style rows (`Code` + `Exchange`) are
  returned as `CODE.EXCHANGE` (e.g. `AIR.PA`) with exchange and currency, and
  primary listings first. Anything that does not fit falls back to the
  LLM-mediated path; news roles still use it. The direct path uses only the
  primary assignment and never lets an LLM choose a tool.
- General-news results are not persisted.
- Since there is no login, the web application and Settings API must remain
  behind the trusted/private network boundary. Origin validation is defense in
  depth, not authentication.
- The auto-configuration mutation uses the same-origin safeguard but adds no
  authentication or authorization; the API remains private/trusted-network-only.

## Validation and rollout

Unit and API tests use deterministic MCP protocol and LLM mocks and public-DNS
resolver mocks; tests do not contact actual MCP servers or use live LLM
credentials. Operators add an endpoint and review the automatically saved
test/discovery result; use refresh to retry or update the catalog, then enable
the server and explicitly assign trusted tools to roles. Keep the existing
settings encryption key stable and shared with scheduled collection.
