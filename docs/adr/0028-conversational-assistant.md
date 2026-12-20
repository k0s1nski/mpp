# ADR 0028: Conversational assistant

- Status: accepted (owner, 2026-12-20: proposal validated with four decisions, below); phase 1 implemented
- Date: 2026-12-20
- Related: ADR 0013 (LLM providers), ADR 0014 and the read-only MCP server, ADR 0021 (roles, account scope),
  ADR 0023 (settings in the app), ADR 0027 (income, fees, allocation, monthly report)

## Context

The owner asked for a conversational agent in the app: ask questions and, later, carry out actions in
natural language. The app already computes every figure (positions, performance, spending, dividends,
fees, allocation, monthly report) in tested services, filtered per user by `account_scope`, and already
talks to one LLM provider (OpenAI, Mistral or Ollama) for French explanations guarded against invented
numbers.

## Problem

Answer free questions over the user's own data without letting the model invent figures, see accounts
the user may not read, leak bank labels to a cloud provider, or change data on its own.

## Decision

1. **Direct tool calling inside the API** (`services/assistant/`), not an MCP server. The model gets
   typed read tools through LangChain `bind_tools`, which works the same for the three providers. Each
   tool wraps a service or route function the screens already use and runs with the caller's
   `AccountScope`: a member's assistant sees exactly what that member's screens show. The existing
   stdio MCP server stays for Claude Desktop; it may later expose the same read tools (optional).
2. **Read tools** (`services/assistant/tools.py`): `comptes`, `portefeuille`, `valeur`, `performance`,
   `signaux`, `depenses_mois`, `mouvements`, `revenus`, `frais`, `bilan_mensuel`, `allocation`,
   `a_faire`, `actualites`. Arguments are Pydantic models; an unknown account or value, or an ambiguous
   one, comes back to the model as a French message so it can ask the user.
3. **Number guard**: every number of the answer must appear in the question, the earlier turns, today's
   date or a tool result of this turn (`services.explanations.allowed_numbers`). Otherwise the model is
   asked once to rewrite with the figures as given; a second failure discards the text for a fixed
   message plus links to the screens consulted (`outcome = fallback`).
4. **Bank labels and counterparties are never sent to the model** (owner decision): `mouvements` returns
   date, amount, kind, category and account only.
5. **One model per usage, same provider** (owner decision): `LLM_MODEL_ASSISTANT`,
   `LLM_MODEL_EXPLANATIONS`, `LLM_MODEL_NEWS` in Réglages › Intelligence artificielle; empty means the
   provider's model. `utils.llm.get_llm(usage)` picks it; Tester checks each model that is set.
6. **Conversations**: `assistant_conversation` and `assistant_message`, text encrypted (`EncryptedText`),
   per user (an admin cannot read others'). `tools` keeps tool names and screen links, never tool
   results. The `purge` stage deletes conversations idle for more than `ASSISTANT_RETENTION_DAYS`
   (default 30, 1 to 365, owner decision), set in Réglages › Assistant with `ASSISTANT_ENABLED`.
7. **API**: `GET /api/assistant/status`, `GET/POST /api/assistant/conversations`,
   `GET/DELETE /api/assistant/conversations/{id}`, `POST /api/assistant/conversations/{id}/messages`
   answering in server-sent events (`step` per tool, then `answer`). The answer is sent whole once it has
   passed the guard, so the text is never streamed word by word. Limits: 2,000 characters per question,
   30 questions per user per hour (429), 6 tool calls per question, 600 words per answer. Viewers may
   hold conversations (the tools only read).
8. **Actions come in phase 2** (list approved by the owner): add a transaction, file a movement, enter a
   fund NAV, set a holding's levels, set a grouping's target, run the collection. An action tool will only
   record an `assistant_action` (10 minutes) shown as a card; the user's click runs the same code as the
   REST route, with the rights checked again at that moment.

## Alternatives considered

- **An MCP server between the assistant and the data**: the stdio server has no user identity, so it would
  need its own authentication and scope, plus a second process, to reach what the API already enforces.
- **Model-written SQL**: no scope enforcement, no tested computation, no guard on the figures.
- **Streaming the text token by token**: incompatible with discarding a text whose figures fail the guard.

## Consequences

- Answers cite the same figures as the screens and link to them.
- A model that cannot call tools (some small Ollama models) gives the "unavailable" message; the owner
  can set a capable model for the assistant only.
- Sums or differences the services do not compute are refused by the guard; the prompt asks the model to
  point to the screen instead.

## Risks

- Prompt injection through news titles: tool text is labelled as data, and in phase 1 no tool writes; in
  phase 2 every write needs a human click.
- Data sent to a cloud provider: positions, amounts, categories and account names are sent; labels,
  counterparties, IBANs, secrets and settings never are. Ollama keeps everything local.
- Cost: bounded by the hourly limit and the tool-call cap.

## Migration or rollout plan

Revision `20261220_0012` creates the two tables. Phase 1 (this change): read tools, guard, conversations,
settings, page `#/assistant`. Phase 2: actions with confirmation. Phase 3: suggestions per screen and the
optional MCP reuse.

## Validation plan

`tests/test_assistant.py` (tools under scope, no labels, guard pass/retry/fallback, tool-call limit,
provider failure, API round trip, privacy, viewers, rate limit, disabled, purge, model per usage) and
`e2e/assistant.spec.ts`.

## Related code

`services/assistant/{tools,agent,store}.py`, `api/assistant.py`, `utils/llm.py`, `api/settings.py`,
`jobs/daily_collection.py` (`purge_conversations`), `app/frontend/src/pages/AssistantPage.tsx`.
