# HTTP and UI contract

The router builds argv and streams it (Principle VI). Defaults are resolved by the CLI, never spelled in the router (Principle XII).

## `GET /api/summary-native/run/note-review` (new, SSE)

**Query parameters:**

| Parameter | Name and validation taken from |
|---|---|
| `summaries_dir`, `since`, `until` | All runs |
| `audience` | `/run/extract` |
| `max_tokens`, `dump_only`, `force`, `model`, `backend`, `agy_effort`, `endpoints` (repeatable), `parallel`, `resume` | `/run/audit` (`server/routers/summary_native.py:1280`) |
| `adopt`, `allow_same_model`, `allow_unevaluated` | New booleans |

The route builds `summary_native note-review …` through `_base_cmd("note-review", …)`. It resolves the backend and model with `resolve_selection` against the `note_review` service, a new entry beside `extract` (`per_run_service`).

It returns 400 under the same conditions as `/run/audit`:

- `--endpoints` given with a backend other than `dgx`;
- `parallel` less than 1;
- `resume` combined with `force` or `dump_only`.

## `GET /api/summary-native/run/note-review-report` (new, SSE)

**Query parameters:** `summaries_dir`, `since`, `until` and `audience`. Builds `summary_native note-review-report …`.

## `GET /api/summary-native/run/note-review-eval` (new, SSE)

**Query parameters:** `cases` (`builtin`, or a path under the campaign root), `model`, `backend`, `agy_effort`, `endpoints`, `parallel`, `max_tokens` and `disputed` (a boolean, which writes the disputed file beside the report).

Builds `summary_native note-review-eval …`. The report goes to `docs/summary_native/note_review/eval/<stamp>-<backend>-<model-slug>.md`. `<model-slug>` replaces every character outside `[A-Za-z0-9._-]` with `-`. The final SSE event carries the report path.

## `POST /api/summary-native/note-review/rule` (new)

**Body:**

```text
{"rulings": [{"evidence_id": str, "ruling": "accept" | "reject", "note": str | null}], "audience": str}
```

Runs `summary_native note-review-rule --from <temp file>` and returns its exit status and output. No ruling logic lives in the router.

## `/status/{operation}`

The route accepts `note-review` in addition to `extract` and `audit` (`summary_native.py:1347`).

## Run status: new `note_review` block

The block sits beside `extract` and `audit` (`summary_native.py:1066`). It is read from `docs/summary_native/note_review/` (verdicts, eligibility), `<range>/state/note_review/` (runs, report) and the rulings source. No CLI, no model call.

```text
{
  "present": bool,
  "complete": bool,                 # zero notes without a current verdict under the adopted configuration
  "stale": bool, "stale_reason": str | null,
  "adopted": {"backend": str, "model": str | null} | null,
  "eligible": bool | null,          # the configured reviewer has a passing evaluation for the current prompt
  "counts": {"supported": int, "not_supported": int, "unclear": int, "not_judged": int, "no_verdict": int,
             "accepted": int, "rejected": int, "queue": int},
  "queue_by_kind": {"event": int, "concluded": int, "thread": int, "status_row": int, "world": int, "party": int},
  "view": {"as_written": int, "withheld": int, "held_status_rows": int, "held_threads": int, "awaiting_review": int},
  "report_file": str | null,
  "rulings_file": str | null,       # path of rulings.yaml when present
  "orphaned_rulings": int
}
```

## `frontend/src/views/grounding/SummaryNative.vue`

**A new "Review notes" step** between Extract and the synth steps shows:

- the counts, the adopted reviewer and an eligibility badge;
- a Run button streaming `/run/note-review`, with the same backend, model, endpoint and parallel controls as Extract, plus the three override checkboxes, each labelled with what it bypasses;
- a link to `report.md` and a "Rebuild report" button (`/run/note-review-report`);
- the GM queue: a table showing note, kind, citation, excerpt, reviewer verdict and reason, with **Accept the note** and **Reject the note** buttons (never "approve"), single or for selected rows, posting to `/note-review/rule`. It reloads the step's counts afterwards.

**The synth steps** show the `view` line and a stale badge when the draft's recorded `view_sha256` differs. Building is never blocked by review state (Q2, Q3).

**An "Evaluate reviewer" panel** offers built-in or campaign cases, backend, model, endpoints and the disputed toggle. It streams `/run/note-review-eval` and links the report.

## Unchanged

`/run/extract` (its block labels `kept` as "kept (located, not reviewed)") and `/run/audit`.
