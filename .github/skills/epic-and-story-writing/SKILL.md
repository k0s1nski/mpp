---
name: epic-and-story-writing
description: Use to write epics and INVEST-compliant user stories with Given/When/Then acceptance criteria, NFRs and traceability, using the provided templates.
---

# Epic & User Story Writing

Use `epic-template.md` and `story-template.md` in this folder. Copy their
structure exactly into `docs/product/epics/` and `docs/product/stories/`.

## Epic rules
- One epic = one business outcome deliverable in several stories (typically 3-10).
- Must contain: objective, business value, actors, scope in/out, success
  metrics, constraints, NFRs, risks, dependencies, story list.
- Name: `EPIC-NNN-<kebab-slug>.md`.

## Story rules (INVEST)
- **I**ndependent, **N**egotiable, **V**aluable, **E**stimable, **S**mall, **T**estable.
- Format: *As a <actor>, I want <capability>, so that <benefit>.*
- 2 to 6 acceptance criteria, each Given/When/Then, each independently testable.
- Include at least one error/edge-case criterion per story.
- Name: `US-NNN-MM-<kebab-slug>.md`.
- Estimate with T-shirt size (XS/S/M/L). Anything L must be split.
- No implementation details (no table names, endpoints, libraries). If the
  user mandates one, put it under **Constraints**.

## Non-functional requirements
Make them measurable: "p95 search latency < 800 ms at 50 concurrent users",
not "fast". Where a NFR spans many stories, create an NFR story under the
epic (type: `nfr`) and reference it from affected stories.

## Story types
`feature`, `nfr`, `spike` (time-boxed research; output is a decision or
answer), `tech-enabler` (only if the business need requires it, e.g.
"environments exist so that the team can deploy").

## Splitting heuristics
By workflow step, by actor, by data variation, by happy path vs. edge case,
by CRUD operation, by interface, by NFR level (basic first, harden later).

## Quality gate before saving
- [ ] Actor, capability and benefit are all present
- [ ] Criteria are testable without interpretation
- [ ] No solution design leaked in
- [ ] Linked to an epic; epic file lists the story
- [ ] Priority and size set