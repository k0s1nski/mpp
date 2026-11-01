---
name: requirements-elicitation
description: Use when a user describes a need, feature, product or change and you must understand it, find gaps, and clarify before writing epics or stories.
---

# Requirements Elicitation

## Goal
Reach enough shared understanding to write stories the architect can act on
without guessing.

## Steps

1. **Restate** the need in your own words (problem, users, desired outcome).
2. **Scan the repo** for existing docs, features, constraints that overlap.
3. **Identify gaps** using the checklist below.
4. **Ask** at most 5 questions per round, most impactful first. Offer
   sensible default options so the user can answer "A" or "default".
5. **Record** answers; anything unanswered becomes an Assumption with an owner
   and a "validate by" note.

## Gap checklist

| Area | Questions to consider |
|---|---|
| Actors | Who uses it? Roles, permissions, volumes? |
| Goals | What outcome defines success? Which metric moves? |
| Scope | What is explicitly OUT of scope for this release? |
| Flows | Main flow, alternative flows, error flows? |
| Data | What data is created/read/updated/deleted? Sensitivity? Retention? |
| Integrations | External systems, APIs, identity provider, existing services? |
| Constraints | Mandated stack, hosting, budget, deadline, compliance? |
| NFRs | Latency, throughput, availability, security, observability, accessibility? |
| Operations | Deployment, monitoring, support, rollback expectations? |
| Risks | Unknowns, dependencies, things that could invalidate the plan? |

## Prioritization
Use MoSCoW (Must / Should / Could / Won't this time). Must-haves form the
smallest coherent release (MVP). Justify each Must in one sentence of value.

## Output of this skill
A short "Understanding" block (in chat or at the top of `backlog.md`):
- Problem & objective
- Actors
- In scope / Out of scope
- Constraints
- Assumptions
- Open questions