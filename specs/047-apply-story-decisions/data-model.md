# Data Model

| Entity | Fields and invariants |
| --- | --- |
| Proposal | Campaign ID, operation ID, operation kind, explicit target IDs, proposed values, question and choices, source declaration. Canonicalize the structured request for a fingerprint. Keep free text exact where approval depends on it. |
| Preview | Proposal fingerprint, observed authority revision, relevant record and evidence revisions, declared affected IDs and their dependency closure, exact before/after and provenance, preview digest. Freeze and recalculate the digest before use. |
| GM verdict | Preview digest, operation ID, selected choice, explicit status, actor or review-source reference, and date. Decline has no story change. Unanswered and Discuss stay in review. |
| Reviewed evidence | Campaign and session identity, review evidence reference, immutable summary revision or content digest, scene or chapter locator, and claimed source span. ADVANCE evidence is a separate kind. Only reviewed evidence can support a played outcome. |
| Move prep answer | Dated consequence with an approved verdict reference. Pending status, trigger, commitment and firing evidence remain separate. Query the answer by the requested prep date. |
| Apply receipt | Campaign and operation ID, application fingerprint binding preview and exact approved verdict, parent authority, affected record revisions, committed successor reference, and result. One receipt per applied operation. Carry forward receipts into later generations. |
| Prose review | Deterministic identity tied to approved passage revision and changed dependency revisions. Current established approval and exact text stay visible. Replacement approval is independent. |
| View status | Source authority revision, derived output revision or completeness marker, and availability. Readers can detect staleness without treating the view as authority. |

## Lifecycle

```text
proposal → frozen preview → explicit GM verdict → transaction → receipt
                   ↓                  ↓                         ↓
             stale preview      open or declined         committed views

approved receipt + identical retry → original receipt
```

Use an operation revision identifier allocated independently of the final manifest hash, or equivalent indirection resolved by the store, so the receipt can refer to its generation without circular hashing. An operation ID is stable for transport retries and scoped to the campaign. The same ID with different approved contents is a conflict.
