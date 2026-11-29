# Data Model

All keys and references are scoped to one explicitly selected campaign.

| Entity | Fields and invariants |
| --- | --- |
| Selection | Campaign identity and explicit relative-path selectors. Each selector names the location or declared identifier. Reject empty selections, path escapes and overlaps that would classify an input twice. |
| Source observation | Relative path, exact locator, source revision or digest, selected bytes or retained excerpt, evidence kind, and import disposition. A locator identifies evidence. It is independent of durable record identity. |
| Story record | Campaign-scoped ID, kind, revision, source observations, and typed payload. Retain explicit authored IDs where unambiguous. Reuse an accepted source-to-record identity mapping. Require GM review before joining ambiguous legacy observations. |
| Typed payload | Evidence and played outcome, GM intent or ruling, move, clock, calendar span, knowledge claim, approved passage and review verdict. Date precision and attribution remain explicit. In a move, trigger, current status, dated prep answer, commitment, and firing evidence are separate fields. |
| Dependency | Source record ID and revision, referenced stable ID and relevant property, declaration provenance, resolution status. Prevent missing, incompatible or cross-campaign links from entering accepted state. |
| Passage | Stable ID, prose bytes in a separate Markdown file, digest, revision, approval reference, disclosure status, and explicit ruling links. Preserve line endings, whitespace and encoding. Unknown approval remains visible. |
| Diagnostic and review item | Stable key, affected record or observation, evidence alternatives, reason and disposition. A GM resolution binds to the preview and the affected source revisions. Deduplicate prose review by passage revision and changed dependency revision. |
| Generation | Immutable set of record files, passage files, identity map and verification manifest. Include format version, campaign ID, source fingerprints and content hashes, plus whether this is a disposable candidate. |
| Authority manifest | Active snapshot identifier, prior snapshot reference and format version. A reader resolves one complete snapshot once per operation. Preserve previous and candidate generations across a failed or reversed switch. |

## Identity and version rules

- Deterministic proposal identifiers may be keyed to unchanged source revision and selectors. A change in text or position alone cannot identify an existing record. An exact authored ID or an accepted persistent mapping carries identity across edits.
- Record revisions identify the specific content and approval bound to that version. Checks cover changes to values, exact prose, or dependencies. Source locators are retained for auditing even where they change between previews.
- An unresolved item is inspectable in preview. An affected record can become authoritative only with complete custody and the required explicit GM decision.

## Lifecycle

```text
explicit selection → read-only preview → resolved candidate → verified complete generation
                                                               ↓
                                                     disposable activation
                                                               ↓
                                              restore prior authority if needed
```

Preview leaves campaign sources and the active selector intact. Stage and verify the entire candidate before publication of the new selector. Rollback republishes the previous selector and keeps newly approved records recoverable. Rendered views and publication status are kept separate.
