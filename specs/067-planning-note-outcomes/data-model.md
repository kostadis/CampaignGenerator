# Data Model: Planning Note Outcomes

## Reviewed Note Record

Keep the existing note ID, revision, lifecycle, classification, audience, effective interval, projections, source anchor, and content digest. Add optional fields.

| Field | Rule |
|-------|------|
| `plot_order.before` | Stable thread ID for the plot to place earlier |
| `plot_order.after` | Stable thread ID for the plot to place later |
| `planning_chapter` | Positive chapter number that can accompany a calendar-valued `planning_date` |
| `planning_date` | Existing authored string. Continue to accept chapter references such as `chapter-54` or `54` for comparison. Calendar comparisons require a real `YYYY-MM-DD` date. |

Only a planning `OVERLAY` note may carry `plot_order`. Reject missing pair members or a self-edge at authoring time. Check live endpoint eligibility during synthesis so a later close, removal, or ambiguity can produce a useful warning even when the original note was valid. An `OVERLAY` or `PREP` note still needs declared timing. Use a planning topic as the subject for standalone order records. Generic structured fact claims continue to use existing authority conflict handling.

Unset fields are omitted from canonical records. Populated fields are covered by the existing stage approval and metadata digests. Staging, applying, supersession, and retirement retain their current transitions. A selected, active, applicable record can contribute an order only after audience filtering, approval, and precedence resolution.

## Resolved Planning Inputs

| Item | Contents |
|------|----------|
| Applied order | Baseline and resulting eligible plot IDs, applied directional pairs and their reviewed record IDs |
| Ignored order | Invalid endpoints or conflicting edges with authorized record IDs, source anchors, and fallback reason |
| Labeled planning item | Effective classification, authorized note ID, exact reviewed anchor content, source and digest |
| Latest session reference | Highest actual included chapter and its verified corpus member. The explicit session date is present only if unambiguous and parseable. |
| Prep timing | Record ID and source, supplied date/chapter, compared session reference, and outcome of possible already played, future, or unable to check |

Compute these from the same reviewed input bytes used to check run freshness. Recheck the authority selection and source digests, the thread registry dependency, and the corpus/date dependency before publishing a draft if they may have moved during the model call. An older planning run lacking the new outcomes cannot stand in for a current run on selected planning authority. Require regeneration for that case while retaining normal compatibility for workspaces without selected planning notes.

Store diagnostics and ordering provenance in the existing planning run record. Audience scoping applies to snapshots, prompts, diagnostics, rendered sources, and resulting plot order. An authorized record in a mixed file may supply its own anchor without granting access to sibling text. Restricted records contain no hidden record identifiers, raw requested selector details that disclose them, or draft order derived from inaccessible pairs. GM prep diagnostics may use the verified full-summary date header. Restricted runs do not open a new date metadata path.
