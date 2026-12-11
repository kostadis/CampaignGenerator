# Validation guide

Runnable checks that prove each user story. Interfaces are in [contracts/cli.md](contracts/cli.md) and [contracts/http.md](contracts/http.md); states are in [data-model.md](data-model.md); decisions are in [research.md](research.md).

## Prerequisites

- The branch is installed into the server's venv: `uv pip install -e . --python "$VIRTUAL_ENV/bin/python"`.
- `SCRATCH` is any empty working directory outside the repo.
- Out of the Abyss at `~/out-of-the-abyss/out-of-the-abyss`, with the cached `docs/summary_native/ch002-080/state/notes/` from the 2026-12-11 run: 68 chunks, `qwen4-35b-a3b-basalt`, kept 7.
- **Stage 1** is validated on a copy:

  ```bash
  cp -a ~/out-of-the-abyss/out-of-the-abyss "$SCRATCH/oota"
  cd "$SCRATCH/oota"
  ```

- **Stage 2** runs on the same copy. Rulings live in `docs/summary_native/note_review/rulings.yaml` (research R8), so nothing ties them to the campaign's location.

## US1: extraction keeps located notes (stage 1)

1. **Zero-call re-check (SC-001, FR-008).**

   ```bash
   summary_native extract --since 2 --until 80 --dump-only
   ```

   Expect:
   - "no model call";
   - kept at least 3,600 (it was 7);
   - every `state/notes/*.checked.json` has `"check_revision": 4`;
   - exit 0, because no OOTA chunk keeps nothing (verified in review).

2. **No quote-mark-only drops (SC-002).**

   ```bash
   python -m pipelines.summary_native.excerpt_misses --range docs/summary_native/ch002-080
   ```

   This is a small diagnostic shipped with PR 1. It classifies every excerpt drop as quote-only, case, emphasis, whitespace, other target, near-copy or absent. Expect `quote-only: 0`, and roughly 45 case, 14 emphasis and 165 other target.

3. **Wrong scene is named (FR-005).** Every "other target" miss from step 2 has `found at [ch` in its `drops.md` reason, and the named scene contains the excerpt.

4. **Stored excerpt is the source's text (FR-002).** `pytest tests/test_summary_native_extract_gate.py -k stored_excerpt`: a curly-quoted summary with a straight-quoted excerpt stores the curly text and its offset.

5. **Nothing-kept tripwire (SC-003, FR-007).** `pytest tests/test_summary_native_extract_gate.py -k nothing_kept` covers four cases:

   | Case | Expected |
   |---|---|
   | Fresh chunk with candidates and no valid support | One retry carrying the R5 nudge, then exit 3; `drops.md` lists the chunk's reasons and every candidate; no `checked.json` |
   | All-`(none)` chunk | Exit 0 |
   | Cached nothing-kept chunk under `--dump-only` | Exit 3 and zero calls |
   | The same chunk in a normal run | Exactly one call, for that chunk |

6. **Retired rules are gone (FR-003).** `pipelines/summary_native/claim_support.py` does not exist, and `grep -rn "claim_support" pipelines/ tests/*.py` finds nothing outside the eval generator's docstring.

7. **Structural checks unchanged (FR-004).** `pytest tests/test_summary_native_notes.py tests/test_summary_native_extract*.py tests/test_summary_native_routes.py` passes. `TestClaimSupport` and `test_extract_launcher_exposes_cli_support_drops` are rewritten for the new reasons.

8. **Old checked notes refused (FR-008).** Remove `check_revision` from one `checked.json`, then run `summary_native synth world_state --since 2 --until 80`. It exits 2, naming `extract … --dump-only`.

9. **Evaluation cases preserved (FR-009).**
   - `pipelines/summary_native/data/note_review_eval.json` has one case per collected parameter set of the four sources (R12), plus the hand-transcribed non-parametrized tests, plus 14 Storm Giants rows, counted once.
   - Every case carries `label_source` and `source_test`.
   - `pytest tests/test_note_review_eval_fixture.py` checks the counts against a committed manifest of source test ids.

## US4: measure the reviewer (stage 2)

10. **Disputed labels (the GM's decision 2).**

    ```bash
    summary_native note-review-eval --backend dgx --model <spark-model> --endpoints http://spark:8001/v1 \
        --record "$SCRATCH/eval-spark.json" --disputed "$SCRATCH/disputed-spark.json" --out "$SCRATCH/eval-spark.md"
    summary_native note-review-eval --backend claude-code --model sonnet \
        --record "$SCRATCH/eval-claude.json" --disputed "$SCRATCH/disputed-claude.json" --out "$SCRATCH/eval-claude.md"
    ```

    Merge the two disputed files into a review page. The GM rules on each case, and the answers are written back as `gm_ruled` labels. Then re-score both recordings with `--replay` to get the final numbers.

11. **The bar and eligibility (SC-004, FR-025).** Rerun the evaluation for the configuration to adopt, from the campaign root. Its report states "bar met", and `docs/summary_native/note_review/eval_passes.json` gains a record. `pytest tests/test_note_review_eval.py` replays the committed recording with no call and gets identical output twice.

## US2: the reviewer judges each note (stage 2)

12. **Guards.** `pytest tests/test_note_review.py -k "same_model or unevaluated"` checks two refusals:
    - with the reviewer configured to the extraction model, `note-review` exits 2, and passes with `--allow-same-model`, which the run record notes;
    - an unevaluated configuration exits 2 unless `--allow-unevaluated` is given.

13. **Review the range (SC-011).**

    ```bash
    summary_native note-review --since 2 --until 79 --backend <eligible backend> --model <eligible model> --endpoints …
    ```

    Expect:
    - `docs/summary_native/note_review/verdicts.json` with `adopted` set at the start of the run;
    - `state/note_review/report.md`;
    - the printed queue size by kind.

14. **Range extension (SC-009).**

    ```bash
    summary_native extract --since 2 --until 80 …
    summary_native note-review --since 2 --until 80 …
    ```

    The run record shows `cached` for every note whose `evidence_id` existed in ch002–079, and calls only for the rest. Every ruling made after step 13 still applies.

15. **Cached re-run (SC-006).** Re-run step 14's review: zero calls.

16. **Rulings bound to evidence only (FR-015).**
    - Rule on two queued notes, one accept and one reject.
    - Re-run with `--force`; the reviewer may word its reasons differently. Both rulings still apply.
    - Change the review prompt by one word, re-evaluate, and adopt the new configuration with `--adopt`. Both rulings still apply.
    - Edit the cited summary sentence of one ruled note and re-extract. That note's ruling no longer applies, and it is back in the queue.

17. **Not-judged reaches the GM (R9).** `pytest tests/test_note_review.py -k not_judged`: a fake backend returning garbage twice for one note leaves it `not_judged`, exit 3, in the queue, and ruleable.

18. **Accounted for once (SC-007).** `pytest tests/test_note_review_accounting.py`: on a fixture range, candidates equal kept plus dropped (including the candidates of failed chunks), and every kept note is in exactly one treatment.

19. **Storm Giants end to end.** `pytest tests/test_summary_native_claim_support_replay.py`, rewritten for stage 2:
    - extraction keeps all 14 notes;
    - a recorded reviewer marks the 7 bad ones `NOT SUPPORTED`;
    - the `campaign_state` draft contains the 7 good claims and none of the 7 bad ones, by text and by prompt capture.

## US3: status-bearing notes (stage 2)

20. **Held, not excluded (SC-008, FR-017).** `pytest tests/test_note_review_view.py` builds the NPC status section, the thread sections and every synth prompt from a fixture with each case below:

    | Case | Expected |
    |---|---|
    | Status row `SUPPORTED` | Rendered as written |
    | Status row `NOT SUPPORTED`, or rejected, after an older `Dead` row | `Unknown`, and the older `Dead` is **not** current; "later, status not stated" hint present |
    | Status row with no verdict | `Unknown`, held |
    | Thread: older `[RESOLVED]` `SUPPORTED`, later `[ADVANCED]` `NOT SUPPORTED` | Thread **open** |
    | `[RESOLVED]` with no verdict | Thread open |
    | Status row `NOT SUPPORTED`, then GM-accepted | Rendered as written |
    | Event `NOT SUPPORTED` | Absent from every prompt |
    | Event with no verdict | Present (Q3) |

    For every held note, its original text appears in no captured prompt and no reference file.

21. **Prompts no longer say "verified" (FR-006).** `grep -rn "VERIFIED NOTES" pipelines/summary_native/prompts/state.*.md pipelines/summary_native/synth.py` finds nothing.

22. **Stale after ruling (SC-010, FR-023).**
    - Build `world_state` and `campaign_state` drafts.
    - Rule on one queued status row.
    - The synth status reports both drafts stale with `review state changed`, and `annotate` refuses the stale draft.

23. **Unreadable state refuses (FR-026).** Corrupt `verdicts.json`: `synth` exits 2, naming it. Delete it: `synth` runs and every status row is held.

24. **Text never changed (FR-018).** After steps 13–23, every `checked.json` note text and excerpt is byte-identical to before step 13.

## UI parity (FR-021)

25. Start the server and open Grounding → Summary-native for OOTA ch002–080.
    - The "Review notes" step shows the counts, adopted reviewer, eligibility and queue by kind.
    - Run streams `/run/note-review`; "Rebuild report" streams `/run/note-review-report`.
    - Ruling one queued note with **Accept the note** writes `rulings.yaml`, and the step's counts change. `docs/authority.yaml` is byte-identical before and after.
    - The synth step shows a stale badge after the ruling.
    - "Evaluate reviewer" runs with built-in cases and links the report.

    Covered by `frontend/e2e/summary-native-note-review.spec.ts` and `tests/test_summary_native_routes.py`.

## Static guards

26. `pytest tests/test_summary_native_no_llm.py`: `note_verdicts` is guarded; `note_review` is not.

27. An AST test fails if `synth`, `annotate`, `thread_propose` or `delta.managed_grounding` calls `notes.load_checked` directly instead of `note_verdicts.load_reviewed`.
