---
name: backlog-handoff
description: Use after writing epics and stories to validate the Definition of Ready, build the backlog index, and prepare a clean handoff to the architecture agent.
---

# Backlog Validation & Handoff

## 1. Definition of Ready (every story)
- [ ] Follows "As a / I want / so that"
- [ ] 2-6 Given/When/Then criteria, including an error or edge case
- [ ] Measurable NFRs captured (story-level or via an NFR story)
- [ ] Size is XS-M, priority set, dependencies listed
- [ ] No unresolved blocking question
- [ ] No solution design leaked in

## 2. Definition of Ready (every epic)
- [ ] Objective, value, scope in/out, metrics, constraints, NFRs present
- [ ] All stories listed and consistent with files in `docs/product/stories/`
- [ ] Risks and assumptions recorded

## 3. Build `docs/product/backlog.md`

Structure:

~~~markdown
# Product Backlog

## Understanding
<problem, actors, scope, constraints, assumptions>

## Release plan
| Release | Goal | Epics |
|---|---|---|
| MVP | ... | EPIC-001, EPIC-002 |

## Priority order
| Rank | Epic | Priority | Stories | Status |
|---|---|---|---|---|

## Traceability matrix
| Epic | Story | Type | Priority | Size | Depends on | Status |
|---|---|---|---|---|---|---|

## Cross-cutting NFRs
...

## Open questions
...

## Change log
...
~~~

## 4. Handoff message (in chat)
Provide:
1. Counts: epics, stories (by priority), spikes.
2. Recommended architecture order (dependencies first).
3. Top 3 risks / unknowns the architect must address.
4. Open questions that block design (if any) and who must answer.
5. A reminder: *the architect must return ambiguities as questions to
   product-owner rather than guess.*

Then present the "Hand off to Architect" button. Set epic/story status to
`Ready` only when Definition of Ready passes; otherwise leave `Draft`.

## 5. Feedback loop
When the architect or user reports a gap, update the impacted stories in place,
append to their Change log, and refresh `backlog.md`. Never renumber IDs.