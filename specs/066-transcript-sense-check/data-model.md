# Data Model — Transcript sense check

| Record | Fields and invariants |
| --- | --- |
| **Source snapshot** | Session-relative raw transcript and correction record names, raw byte SHA-256, correction record byte SHA-256 or an explicit absent state, and the digest of the effective cue projection. Include the cleaned output identity when present. The parser supplies unique cue indexes and timing. |
| **Scan scope** | Explicit session, first and last eligible cue indexes or an empty range, number of eligible cues, boundary origin and value, and vocabulary/config fingerprints. An explicit boundary wins over a session declaration. Every candidate and its neighboring context must be inside this scope. |
| **Candidate and finding** | Stable candidate ID scoped to the run, cue index, timing, full effective cue text, and supporting signals. A finding also includes evidence excerpts, optional audio timestamp reference, a reason, and zero or more proposed replacements. Group findings by cue. A replacement is a half-open character span and exact before/after text. Check spans against the captured cue and prohibit overlaps or speaker-prefix edits. |
| **Run report** | Schema version, source snapshot, scope, run identity, ranked candidate IDs, findings, and counts of eligible, preselected, assessed, deferred, and presented cues. Report a complete, incomplete, or failed run and the reason and affected IDs for deferred work. The report fingerprint binds decisions. |
| **Saved decisions** | Report fingerprint and one decision per reviewed cue. A decision accepts an identified suggestion, supplies explicit replacement spans, keeps the source, or defers. The GM approval identity and time are recorded with each approval. Only accept and replace can create a correction. |
| **Correction ledger** | Existing version 1 `TranscriptCorrectionRecord`. One entry per cue, with the exact archived `was` and composed full-cue `now`. Reuse an existing verified entry's ID and custody when an independent approved change composes with it. |

## State Transitions

1. Local scan produces ranked candidates. A successful assessment publishes a report. A failed or capped run records incomplete coverage and any evaluated findings.
2. The GM records decisions against the report fingerprint. A missing decision remains unresolved. A keep or defer decision stays in review evidence.
3. Recording approved decisions reopens the raw transcript and current record under the cooperating writer guard. It validates report identity, exact effective cue text, and approval spans. All proposed ledger entries must resolve in the existing correction validator before any write.
4. A current record is updated atomically. Replaying the same approved changes against that result is a no-op when the source and resulting entries match. An unrelated record mutation or a conflicting edit yields a stale result and requires review of the affected work.
5. The existing regenerate step writes the materialized cleaned VTT from the authoritative ledger. A failed regeneration can be retried using the saved record.

For a cue with earlier recorded edits, compare archived and effective text to identify changed spans. Reject overlaps, changed speaker labels, or unresolved prior approvals. Leave unrelated record entries intact. Include the earlier note plus the sense review reference when composing approved independent edits.
