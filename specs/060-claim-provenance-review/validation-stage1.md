# Stage 1 validation (T024)

**Date**: 2026-12-11

**Code**: branch `060-claim-provenance-review` at `44cd935`, run with `PYTHONPATH=<worktree>`

**Data**: a scratch copy of `~/out-of-the-abyss/out-of-the-abyss/{docs,config}`. The live campaign was not touched: its `docs/authority.yaml` sha256 matched before and after.

| Quickstart step | Result |
|---|---|
| 1. Zero-call re-check (SC-001, FR-008) | `summary_native extract --since 2 --until 80 --dump-only --backend dgx --model qwen4-35b-a3b-basalt --max-tokens 16000`: "no model call", 7.9 s, exit 0. **Kept 3,985 of 4,747** (it was 7) and dropped 762. All 68 `checked.json` files carry `"check_revision": 4`; the manifest is `complete: true`, `check_revision: 4`. |
| 2. No quotation-mark-only drops (SC-002) | `python -m pipelines.summary_native.excerpt_misses --range docs/summary_native/ch002-080`: 6,132 support lines, 500 not at their cited target. **quote-only 0**, dash 1, emphasis 14, whitespace 1, case 45, wrong-offset 0, other-target 163, near-copy 268, absent 8. |
| 3. Wrong scene is named (FR-005) | 135 drop reasons in `drops.md` carry `; found at [ch …]`. The 163 other-target support lines are more than the 135 reasons because a note is dropped at its first failing line, so later lines of the same note produce no reason of their own. |
| 4. Stored excerpt is the source's text (FR-002) | `tests/test_summary_native_extract_gate.py -k stored_excerpt` passes. |
| 5. Nothing-kept tripwire (SC-003, FR-007) | Four `nothing_kept` tests in `test_summary_native_extract_gate.py` pass. No OOTA chunk keeps nothing. |
| 6. Retired rules gone (FR-003) | `claim_support.py` is deleted, and no `.py` file in `pipelines/` or `server/` mentions it. The only remaining mentions are the `source_test` ids in the evaluation data. |
| 7. Structural checks unchanged (FR-004) | The summary-native suite passes (numbers below). |
| 8. Old checked notes refused (FR-008) | Covered by the `check_revision` refusal tests in `test_summary_native_extract_gate.py`. |
| 9. Evaluation cases preserved (FR-009) | 243 cases: 229 `derived` and 14 `storm_giants`. `tests/test_note_review_eval_fixture.py` checks the counts per source test against `source_tests.json`. |

## Drop reasons after the re-check

| Count | Reason |
|---:|---|
| 454 | verbatim excerpt does not occur at the cited target |
| 170 | support attachment does not name a cited target |
| 62 | invalid-citation |
| 33 | ambiguous excerpt (exact) |
| 20 | malformed-row |
| 8 | quoted-span-not-found |
| 5 | ambiguous excerpt (after folding quotation marks) |
| 4 | malformed-level-row |
| 3 | invalid support attachment |
| 3 | the excerpt does not mention this NPC |

## Tests

- **Summary-native and evaluation suites:** `pytest tests/ -k "summary_native or note_review"`: 3,338 passed, 152 skipped, 2 xfailed (the Storm Giants stage-2 assertions), 0 failed. The baseline was 3,501 passed and 0 failed; the net change is the 211 deleted retired-rule tests plus 48 new ones.
- **Frontend:**
  - `npm test`: 84 of 84 pass.
  - `npm run build` passes.
  - Playwright `summary-native-state` and `summary-native-claims`: 30 of 30 pass.

## Known limits

- **Questionable derived labels.** These come from rules that judged only the excerpt. For example, a status row `Alive` is labelled SUPPORTED against "Mira was alive. Mira died previously." This is expected: such labels are settled by the disputed-label review (T055) before any reviewer is scored against them.
- **Cases recorded as zero.** Parameter sets that differed only in `offset` or in the `assertion` field produce one case, because the reviewer sees neither. Pure `@support`-grammar tests produce none. All of these are recorded with 0 in `source_tests.json`.
