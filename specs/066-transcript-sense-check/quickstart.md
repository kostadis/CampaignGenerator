# Quickstart — Validate the transcript sense check

Use a disposable session directory with a raw VTT and a pre-review correction record, if the session has one. The reference fixture carries the Chapter 52 cue IDs and original garbles. It excludes the later records that corrected the three target cues. Reference audio is optional for automated validation.

## 1. Scan the reference session

```bash
cg sd_sense_check scan --dir "$SENSE_SESSION" --skip-before "$SENSE_PLAY_START_SECONDS"
```

Open the report path printed by the command. Confirm cues 880, 892, and 946 are offered with the expected wording from the spec. Check that model assessment covers at most 100 candidates and GM review shows at most 40 cues. Verify the report uses original cue numbers and names any deferred candidate scope. Run again without a declared boundary to verify that the report starts at the first cue.

## 2. Verify a GM decision and regenerate

Prepare a decision file using the report fingerprint and the format in [the contract and data model](contracts/cli-and-editor.md). Approve one suggestion, enter and approve a different correction for another cue, and leave a third unresolved.

```bash
cg sd_sense_check record --dir "$SENSE_SESSION" --report "$SENSE_REPORT" --decisions "$SENSE_DECISIONS" --dry-run
cg sd_sense_check record --dir "$SENSE_SESSION" --report "$SENSE_REPORT" --decisions "$SENSE_DECISIONS"
cg sd_corrections apply --dir "$SENSE_SESSION"
cg sd_corrections check --dir "$SENSE_SESSION"
```

Compare the raw and regenerated VTT. Exactly the approved cue wording changes relative to the prior cleaned projection. Speaker labels, cue timings, and source transcript bytes are preserved. Repeat the record operation to verify idempotency, then change a source cue on a disposable copy and confirm a stale decision writes nothing.

## 3. Verify controls and editor parity

Run the ordinary-speech and disfluency controls, an empty-candidate input, an invalid source, and a simulated model failure. Confirm complete and incomplete runs are distinguishable and that the empty candidate set invokes no model. Repeat Scan, Record dry-run, and Regenerate from the editor and compare their subprocess inputs and on-disk results with the CLI runs.

## Candidate regression inputs

The sanitized inputs are `tests/fixtures/transcript_sense/reference.vtt` and `ordinary_speech.vtt`. Run the candidate-stage check with `python -m pytest -q tests/test_transcript_sense_candidates.py`.

For an authorized local replay of the original recording, use the raw `GMT20260414-005918_Recording.transcript.vtt` under `out-of-the-abyss/summaries/2026-04-14-chapter_52-the-ember-grapple`. Copy the raw VTT to a temporary session and start with no correction record or cleaned transcript so later approved corrections cannot supply discovery evidence. Use the original campaign glossary and entity registry for optional vocabulary. With those inputs, the candidate stage yielded six cues before assessment and ranked all three expected alternatives in the top five. Keep the private recording in its campaign workspace.

## Verification results

The private Spark replay used the original transcript and the historical correction record from before the three sense repairs. The campaign boundary started at cue 437, 2,147.030 seconds into the recording.

| Source | Eligible cues | Assessed | Presented | Deferred |
| --- | ---: | ---: | ---: | ---: |
| Raw transcript with full scope | 1,008 | 6 | 4 | 0 |
| Pre-enhancement projection with play boundary | 572 | 6 | 4 | 0 |

Both reports offer `feat`, `Dex`, and `damage hack` for cues 880, 892, and 946. Cue 684, another possible `decks` → `Dex` mishearing, is also offered for review. These runs wrote review reports only.

The synthetic controls produced zero proposed corrections. The affected Python suite passed 325 tests. The frontend suite passed 93 tests, and the Vue type check passed. A wheel installed into a temporary directory exposed `cg sd_sense_check` outside the checkout.
