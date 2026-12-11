# CLI contract

All commands are `summary_native` subcommands run from the campaign root. Exit codes are `synth.py`'s:

| Code | Meaning |
|---|---|
| 0 | ok |
| 1 | blocking validation |
| 2 | refused |
| 3 | incomplete |
| 4 | model failed |
| 5 | authority conflict |

## `extract` (behaviour changes, no new flags)

| Behaviour | Before | After |
|---|---|---|
| Kept when | Citations valid, quotes verbatim, rows well formed, and every claim matched its excerpt by the code comparison | Citations valid, quotes verbatim, rows well formed, at least one support line, and every excerpt located at its cited target (research R2, R3) |
| Excerpt match | Raw `str.find` | `notes.locate_excerpt`: exact, else after folding quotation marks and apostrophes. The stored excerpt is the summary's own slice. |
| Excerpt in a different target | `verbatim excerpt does not occur at the cited target` | The same, then `; found at [ch NNN / target]` |
| Ambiguous excerpt | `ambiguous excerpt; include its source offset` | `ambiguous excerpt (exact)` or `ambiguous excerpt (after folding quotation marks)`, each followed by `; include its source offset` |
| Fresh chunk with candidates and nothing kept | Checked; exit 0 | One retry with the R5 nudge, then a failed chunk: exit 3, and `drops.md` lists its top reasons and every candidate |
| Cached chunk with candidates and nothing kept | Reused | Never reused. `--dump-only` reports it and exits 3 with no call. A normal run re-extracts that chunk only. |
| Cached raw output from before this feature | Re-extracted only if its key changed | Re-checked under the new rules with **no model call**; `checked.json` is rewritten with `check_revision: 4` |
| stdout | `kept K, dropped D` | `kept K (located, not reviewed), dropped D` |

PR 1 prints nothing about `note-review`, which does not exist until PR 2.

**Zero-call re-check (migration):**

```bash
summary_native extract --since N --until M --dump-only
```

## Consumers of notes: `synth`, `annotate`, `thread-propose`, and the `delta` grounding readers

They read the **reviewed view** through `note_verdicts.load_reviewed` (R10, R11). Each prints one line after loading:

```text
notes: W as written · X withheld by review · S status rows and T thread notes held (Unknown / open) · A prose awaiting review · Q in the GM queue
```

followed, when S, T, A or Q is non-zero, by:

```text
review: summary_native note-review --since N --until M
```

**Refusals (exit 2):**

- the extraction is incomplete or a chunk's `check_revision` is not current (`run summary_native extract --since N --until M --dump-only`);
- verdicts or rulings are unreadable (R16), naming the file or the store's recovery command;
- `annotate` only: the draft was built from a different reviewed state (R14).

**Freshness.** A draft records `view_sha256`. Every place that reports a draft's notes freshness today also reports `review state changed since this draft: N notes changed treatment`.

## `note-review` (new)

```text
summary_native note-review --since N --until M
    [--audience TARGET]
    [--backend B] [--model M] [--endpoints URL ...] [--parallel N] [--max-tokens N]
    [--force] [--dump-only] [--resume [RUN_ID]]
    [--adopt] [--allow-same-model] [--allow-unevaluated]
    [--summaries-dir DIR] [--config PATH]
```

**Flags.**

- Backend, model, endpoint, parallel, max-tokens, force, dump-only, resume and audience use extract's definitions: the same spelling and meaning.
- Their **defaults** come from `grounding.yaml summary_native.note_review` and are declared once in `schema` (FR-020, R6).
- `--adopt`, `--allow-same-model` and `--allow-unevaluated` are new. Each is recorded in the run record when used.

**Refusals (exit 2):**

- The range's extraction is incomplete, or its `check_revision` is not current.
- The range has no located notes.
- The resolved backend and model equal the notes manifest's, without `--allow-same-model`.
- There is no passing evaluation for this configuration and the current review prompt, without `--allow-unevaluated`. The message names `note-review-eval`.
- Another review run holds the campaign verdict lock.
- For a restricted audience: the authority inputs `extract` requires are missing.

**Behaviour.**

1. Load the unreviewed notes (`notes.load_checked`).
2. If `adopted` is unset, set it to this configuration now (R15). If `--adopt`, switch to it now.
3. For each note, compute `evidence_id` and the verdict key. Reuse a stored verdict with that key, with no call, unless `--force`.
4. Judge the rest through the shared queue, ordered by cited target. An unreadable answer is retried once, then recorded `not_judged`.
5. Write the verdicts (locked, atomic), the run record and `<range>/state/note_review/report.md`.
6. If this configuration is not adopted and the run left zero `not_judged`, adopt it (`completed-range`).
7. Print counts by verdict and kind, the queue size by kind (SC-011), and where to rule.

**Exit codes.**

| Code | When |
|---|---|
| 0 | No note is `not_judged` |
| 3 | Some notes are `not_judged`: listed, queued for the GM, and continued by `--resume` |
| 4 | The backend failed before any verdict |

`--dump-only` writes the prompts and the run record, makes no call and changes nothing else.

## `note-review-report` (new)

```text
summary_native note-review-report --since N --until M [--audience TARGET]
```

Regenerates `report.md` from the verdict store and the current rulings. No call. Exit 0, or 2 if the state is unreadable (R16).

## `note-review-eval` (new)

```text
summary_native note-review-eval [--cases builtin|FILE]
    [--backend B] [--model M] [--endpoints URL ...] [--parallel N] [--max-tokens N]
    [--record FILE | --replay FILE] [--out FILE]
    [--disputed FILE]
```

- Judges each case with the same system prompt and prompt assembly as `note-review`. The default for `--cases` is `builtin`, the package data file.
- **Report**, to `--out` or stdout:
  - each case: expected, given and `label_source`;
  - totals per category and per `label_source`;
  - the bar (cases with `in_bar: true`, R12): met or not met.
- **Recording.** `--record` saves the raw answers by case id. `--replay` scores them with no call.
- **`--disputed FILE`** writes the `derived` cases where this run disagreed with the derived label (decision 2). Two such files, one from a Spark model and one from Claude, are merged into the GM's review page.
- **Eligibility.** Run from a campaign root, it appends a pass record to `docs/summary_native/note_review/eval_passes.json` (R15). `--replay` writes none.
- **Exit codes:** 0 when the bar is met, 1 when it is not, 4 on backend failure.

## `note-review-rule` (new)

```text
summary_native note-review-rule --evidence-id ID (--accept | --reject) [--note TEXT] [--audience TARGET]
summary_native note-review-rule --from FILE      # a batch of {evidence_id, ruling, note}
```

Writes `rulings.yaml` under a lock, atomically. It refuses an `evidence_id` that is not in the current queue unless `--force` is given. `--force` allows ruling on a supported note, which is how the GM overrules a SUPPORTED verdict. A batch is all or nothing. Exit 0 or 2.

The shared review store (`summary_native review …`) is not used for note rulings (research R8).
