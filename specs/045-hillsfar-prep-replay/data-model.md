# Data Model

| Record | Required fields | Validation |
| --- | --- | --- |
| Replay case | Case ID, historical or synthetic designation, explicit input selection, initial state, ordered decisions, expected results, source references | ID is unique. A reset creates a fresh copy from the same baseline. |
| Source reference | Repository or fixture, revision, relative path, locator, evidence category, approval status | Historical claims resolve to pinned sources. Any consequential unresolved claim stays visible and cannot establish an expected historical result. |
| GM decision | Decision ID, date, subject, exact wording or explicitly documented accepted choice, dependencies, recorded source | A historical decision stays tied to its source. In simulation, synthetic verdicts are labeled. An answer can be recorded while the move stays pending. |
| Expected observation | Case, subject, value, timing, provenance and comparison rule | A positive observation is verifiable independently of related fields. A firing requires its own authorizing source. |
| Passage | Stable fixture identity, exact approved bytes, approval reference, dependent ruling, expected review status | A ruling change may affect status. Approved text comparison includes whitespace and line breaks until an explicit replacement is supplied. |
| Workflow run | Workflow label and revision, case and reset ID, count method, observations, metrics and limitations | Compare only aligned case boundaries. Unavailable measurements and deviations are explicit. |

## State transitions

- Mother's question changes from unanswered to answered on the cited prep date. Her move remains pending and the contingent effect is recorded as GM intent.
- The heist-window ruling changes from retreat to entry into the Undying Temple. The fixture traces declared structured uses. Approved dependent prose keeps its bytes and becomes a review item.
- The three synthetic cases each have their own reset state. Travel can make a trigger due. Commitment can authorize a later event. Offscreen firing is recorded only under the applicable explicit authorization or reviewed outcome.
