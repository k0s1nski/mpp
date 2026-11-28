# ADR 0013: Limit supported LLM providers to OpenAI and Ollama

- Title: Limit supported LLM providers to OpenAI and Ollama
- Status: accepted
- Date: 2026-11-01

## Context

Azure OpenAI configuration and runtime support were not needed for the current
product scope. Maintaining separate endpoint, deployment, API-version, and key
settings added UI, environment, Compose, persistence, and provider-factory
surface area.

## Decision

- Support only the standard OpenAI and Ollama providers for LLM-backed
  summaries and other configured LLM workflows.
- Remove Azure OpenAI environment variables, settings API definitions,
  validation rules, Compose wiring, and provider-factory implementation.
- Ignore an unsupported `LLM_PROVIDER` environment value and use the existing
  `USE_OLLAMA` compatibility selector to choose a supported default.

## Consequences

- Existing Azure OpenAI credentials and endpoint configuration are deleted
  from the settings database during the next backend startup. Configure a
  supported OpenAI or Ollama provider instead.
- Existing daily-summary records retain their historical provider metadata.
- `USE_OLLAMA` is an environment-only fallback used to derive the default
  `LLM_PROVIDER`. It is not a runtime setting: any persisted `USE_OLLAMA`
  value is deleted on backend startup together with the Azure OpenAI keys,
  and `LLM_PROVIDER` alone selects the active provider at runtime.
- ADR 0006 remains the decision for summary generation and persistence, while
  this ADR supersedes its Azure OpenAI provider choice.

## Alternatives considered

- Keep Azure fields but hide them from the Settings page: rejected because
  unused provider configuration would remain in runtime and deployment
  surfaces.
- Retain Azure support without presenting configuration: rejected because it
  would leave undocumented and difficult-to-operate behavior.
