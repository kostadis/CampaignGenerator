# Data model

All state is files on disk.

- **Per-range state** lives under `<campaign>/docs/summary_native/chNNN-MMM/state/`. A restricted audience uses `state/audiences/<slug>/` (`freshness.audience_state_dir`, `freshness.py:426-429`).
- **Campaign-wide review state** lives under `<campaign>/docs/summary_native/note_review/`, or `…/note_review/audiences/<slug>/` for a restricted audience. It is kept there because verdicts and rulings outlive ranges (research R7).

## Candidate note (unchanged)

One bullet or row from the model's raw output (`notes/chunkNN.NNN-NNN.out.md`), with its citations and indented `@support` lines. The grammar is unchanged (R1, R3).

## SupportRef (same shape, stricter contents)

| Field | Type | Notes |
|---|---|---|
| `assertion` | str | Kept for the output grammar. Never compared. |
| `chapter` | int | Must be a cited chapter. |
| `target` | str | Must be a cited target, unique in the chunk. |
| `excerpt` | str | **The summary's own text** at the located span (R2), even when the model's copy differed only in quotation marks. |
| `offset` | int | Where the located span starts in the target text. Always stored. |

## Located note (`notes.Note`, unchanged shape)

A candidate that passed every provenance and structural check. Its `note_id` is unchanged: sha1 of first chapter, kind and text (`notes.py:353`).

## CheckedChunk (`*.checked.json`)

| Field | Change |
|---|---|
| `support_revision` | Unchanged value (3); documented as the output grammar (R1). |
| `check_revision` | **New.** `4`. Absent on legacy and pre-feature files. |

- **Validation.** `notes.load_checked` refuses a chunk whose `check_revision` is not `notes.CHECK_REVISION`, unless `support_revision` is also absent (a legacy chunk). The refusal names `summary_native extract --dump-only`.
- **Failure state.** `nothing_kept()` returns a problem when the chunk has one or more candidates and no kept notes (R5). A failed chunk has no `checked.json`; its candidates are listed in `drops.md`.

## Notes manifest (`notes/manifest.json`)

Each chunk entry gains `check_revision`. The top-level `check_revision` is set only when every chunk was checked under the current rules.

## Drop (unchanged shape)

- The "not found at the cited target" reason may end `; found at [ch NNN / target]` (R4).
- New reasons: `ambiguous excerpt (exact)` and `ambiguous excerpt (after folding quotation marks)`. They replace today's single ambiguity message.
- The retired meaning reasons no longer occur.

## Evidence identity (new, derived)

`evidence_id` = sha256 over the canonical JSON of:

```text
{
  "note_id":     str,
  "text":        str,
  "kind":        str,
  "tag":         str | null,
  "status":      str | null,
  "location":    str | null,
  "disposition": str | null,
  "support": [{"chapter": int, "target": str, "offset": int, "excerpt": str}, ...],   # sorted
  "shown":   [{"citation": "[ch NNN / target]", "sha256": <sha256 of the exact target text shown>}, ...]   # sorted
}
```

"Shown" text is `notes.target_text(chapter, target)` for the GM, and the authorized evidence slice for a restricted audience (R7).

## Verdict store (new): `note_review[/audiences/<slug>]/verdicts.json`

```text
{
  "kind": "note_review_verdicts",
  "schema": 1,
  "audience": "gm" | <audience>,
  "adopted": {
    "backend": str, "model": str | null, "max_tokens": int, "system_sha256": str,
    "since": ISO-8601, "how": "first-run" | "completed-range" | "explicit"
  } | null,
  "adoption_history": [ {"adopted": {...}, "at": ISO-8601, "how": str} ],
  "verdicts": {
    "<verdict_key>": {
      "evidence_id": str,
      "note_id": str,
      "kind": str,
      "verdict": "SUPPORTED" | "NOT SUPPORTED" | "UNCLEAR",
      "reason": str,
      "backend": str, "model": str | null, "max_tokens": int, "system_sha256": str,
      "range": "chNNN-MMM",
      "run_id": str,
      "judged_at": ISO-8601
    }
  }
}
```

- **Verdict key.** sha256 of `(evidence_id, backend, model, max_tokens, system_sha256)` (R7).
- **Current verdict** for a note: the entry whose key equals the one computed from the note's `evidence_id` and the **adopted** configuration. With no such entry, the note has no verdict.
- **History.** Entries for superseded evidence or other configurations stay. Nothing deletes them; `--force` writes a fresh entry under the same key.
- **Writes** go through `atomic_write_text` under a file lock. Two concurrent review runs for the same campaign and audience are refused.

## Adoption (FR-024, R15)

| Event | Effect on `adopted` |
|---|---|
| First `note-review` run for the campaign and audience | Set to this run's configuration at start (`how: first-run`) |
| A run with a different configuration completes a range with zero not judged | Switched to it (`completed-range`) |
| `note-review --adopt` | Switched at start (`explicit`) |

## Eligibility record (FR-025, R15): `note_review/eval_passes.json`

```text
{"kind": "note_review_eval_passes", "schema": 1,
 "passes": [{"backend": str, "model": str | null, "max_tokens": int, "system_sha256": str,
             "cases_sha256": str, "bar_met": bool, "report": str, "at": ISO-8601}]}
```

A configuration is **eligible** when a record exists with its backend, model, `max_tokens` and the current `system_sha256`, and `bar_met: true`.

## Not-judged record

A note whose call failed or whose answer was unreadable twice (R9) is listed in the run record under `not_judged`, with the error. It has no verdict entry, and it is placed in the GM queue.

## Review run record: `<range>/state[/audiences/<slug>]/note_review/runs/<stamp>/record.json`

The same shape as `audit`'s. It holds:

- **Inputs:** range, audience, backend, model, endpoints, `max_tokens`, system digest, and the extraction model it was compared against (FR-020).
- **Overrides used:** `allow_same_model`, `allow_unevaluated`, `adopt`.
- **Per-note status:** `judged`, `cached`, `not_judged` or `skipped`, with seconds and endpoint.
- **Counts.**

Per-note `note.<evidence_id[:16]>.user.md` and `.out.md` are kept for inspection.

## GM ruling (new): `note_review[/audiences/<slug>]/rulings.yaml`

GM-authored, and written by `note-review-rule` (R8). It may also be edited by hand.

```yaml
kind: note_review_rulings
schema: 1
audience: gm                      # or the restricted audience
rulings:
  <evidence_id>:
    ruling: accept | reject
    at: ISO-8601
    note: str | null              # optional, the GM's words
    text: str                     # the note as written, for the human eye; never compared
    citations: ["[ch NNN / target]", ...]   # for the human eye; never compared
```

| Rule | Detail |
|---|---|
| Binding | `evidence_id` only. Not the reviewer, its configuration or its reason (FR-015). |
| Applies | Only while the note's current `evidence_id` matches. A corrected summary scene or an edited note gives a new `evidence_id`, and the note returns to the queue. |
| Re-ruling | Replaces the entry. Git holds the history. |
| Orphans | An entry whose `evidence_id` is no longer produced by any range is reported in `note-review-report` as orphaned. It is never deleted by a tool. |
| Writes | `atomic_write_text` under the same lock as `verdicts.json`. No authority-ledger write. |

## GM queue

Every note in the selected range that has, under the adopted configuration, a current `NOT SUPPORTED` or `UNCLEAR` verdict, or that was `not_judged` in the latest run, and has no current ruling. It appears in `report.md` and in the rulings surface.

## Treatment (the reviewed view, R11)

| Treatment | Applies to | In the view |
|---|---|---|
| `as_written` | Any kind: supported, accepted, or (prose and open thread notes only) no verdict | Unchanged |
| `withheld` | Prose notes not supported, unclear or rejected | Absent |
| `held` | Status rows and thread notes: no verdict (status rows and closure tags only), not supported, unclear or rejected | Present at its position. Status row: `Unknown`, `—`, `—`, neutral text. Thread note: tag `ADVANCED`, neutral text. |

```text
note ──ruling? ── accepted ─────────────────────────────▶ as_written
         │        rejected ─────────────────────────────▶ prose: withheld · status-bearing: held
         └─ none ── verdict? ── SUPPORTED ──────────────▶ as_written
                                NOT SUPPORTED / UNCLEAR ▶ prose: withheld · status-bearing: held
                                none ── prose / [OPENED] / [ADVANCED] ▶ as_written (awaiting review)
                                        status row / [RESOLVED] / [ABANDONED] ▶ held
```

## Reviewed (returned by `note_verdicts.load_reviewed`)

```text
Reviewed(
  manifest:  dict,                   # the notes manifest, unchanged
  results:   list[CheckedChunk],     # the reviewed view
  counts: {as_written, withheld, held_status_rows, held_threads, awaiting_review,
           not_supported, unclear, not_judged, accepted, rejected},
  adopted:   dict | null,
  view_sha256: str,                  # R14
)
```

## View digest (R14)

`view_sha256` = sha256 over the sorted `(note_id, evidence_id, treatment)` triples of the range, plus `adopted`. It is recorded by synth (run record and draft input manifest), annotate, `thread_propose`, managed grounding and promotion. `freshness.check_review_fresh` compares it.

## Evaluation case: `pipelines/summary_native/data/note_review_eval.json`

```text
[{"id": str,
  "category": "actor" | "qualifier" | "count" | "quote_boundary" | "vital_state" | "closure" | "status_row" | "paraphrase" | "storm_giants" | ...,
  "label_source": "derived" | "storm_giants" | "gm" | "gm_ruled",
  "source_test": str | null,
  "in_bar": bool,
  "note": {"kind": str, "text": str, "tag": str | null, "status": str | null, "location": str | null, "disposition": str | null},
  "targets": [{"citation": "[ch NNN / target]", "text": str}],
  "excerpts": [str],
  "aliases": {str: str},
  "expected": "SUPPORTED" | "NOT SUPPORTED",
  "derived_expected": "SUPPORTED" | "NOT SUPPORTED" | null}]
```

- `UNCLEAR` counts as correct for an expected `NOT SUPPORTED` and wrong for an expected `SUPPORTED`.
- A `gm_ruled` case keeps its original `derived_expected` for the record.
