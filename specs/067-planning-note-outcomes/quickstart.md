# Validation Quickstart: Planning Note Outcomes

## Run the focused checks

Use the project Python environment and a disposable fixture campaign. Tests should stub the model and exercise the real planning entry point. Run the suite after implementation.

```bash
python -m pytest -q tests/test_summary_native_planning.py tests/test_summary_native_authority*.py tests/test_planning_note_selector_routes.py
npm --prefix frontend run build
npm --prefix frontend run test:e2e -- summary-native-state.spec.ts
```

## Walk through a representative GM run

1. Use the [existing authority workflow](../../docs/cli/summary_native_authority.md) to approve an exact note selector and a scoped glob in a disposable campaign with checked notes for two or more included sessions. Keep the most recent scene attached to the caravan plot and stage an overlay using the [planning contract](contracts/planning-synthesis.md) that puts the Neverwinter commission first.
2. Include a third open plot with no order constraint, an `OPEN` question about the missing seal, and three future-prep notes dated before, on, and after the latest included session. Include a GM-only ordering or note in a file that also contains an authorized public anchor.
3. Run the following with the fixture's config, range, and existing local test backend setup.

   ```bash
   summary_native authority notes preview --config "$CAMPAIGN_CONFIG" --audience gm --json
   summary_native synth planning --config "$CAMPAIGN_CONFIG" --since "$SINCE" --until "$UNTIL" \
     --authority-selection "$REVIEWED_SELECTION_SHA256" --force
   ```

4. Verify in the run stream that only the older and same-session prep produce stale warnings and that the warning precedes the first model call. Repeat through the web planning view. Confirm the draft and run record agree on plot order, sources, note classifications, and the timing outcome.
5. Repeat with a gap after the latest actual session, with a missing or ambiguous date header, and with inconsistent authored chapter and calendar comparisons. Verify that the actual included chapter controls the first comparison and that ambiguous timing produces a review warning.
6. Add a reverse edge that makes a cycle, an instruction for a closed plot, and an unrelated valid pair. Verify that the run identifies the affected instructions, uses the fallback for those, and retains the valid pair. Repeat generation and compare the displayed order.
7. Exercise a player and a named-character run with the existing reviewed support coverage. Inspect prompts, artifacts, preview, and run output for the private note's text, record ID, provenance, and ordering effect. All must be absent. Verify that open items authorized for each audience still appear when model prose omits them.
8. Edit a selected note, change glob membership, and retire an order instruction in separate checks. Verify that each change makes the previous draft stale and the approved current inputs control regeneration.

Start a two-minute review with the GM draft and run warnings. The reviewer should be able to name the first plot, the unresolved seal question, and the two notes that require prep review using those outputs alone.
