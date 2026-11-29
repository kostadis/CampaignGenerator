# Quickstart and Validation

The [fixture README](../../tests/fixtures/hillsfar_prep_replay/README.md) documents the selected cases, source pins, reset and baseline steps. The [baseline report](../../tests/fixtures/hillsfar_prep_replay/baseline.md) records the bounded walkthrough and its measurements.

1. From CampaignGenerator, install the project's test dependencies and run `python -m pytest tests/test_hillsfar_prep_replay.py -q`. The tests use repository fixtures and temporary copies. They require no live model service.
2. Inspect the fixture's pinned evidence and annotated starting state. Reset twice. Check that the selected records, decisions and expected observations agree after each reset.
3. Walk the existing skill workflow for the selected cases in a disposable copy. Apply the recorded answers and log observations using the [comparison contract](contracts/replay-observations.md). Verify Mother's question is answered once for the prep date, with the move pending and zero firings.
4. Replay the heist-window decision. Verify the window closes on entry to the Undying Temple, inspect the affected uses, and compare exact approved text bytes before and after. A review item identifies any dependent wording that requires a separate ruling.
5. Validate the three synthetic cases from their respective initial states. Confirm none is included as a historical result.
6. Inspect the baseline report and confirm source campaign files were untouched. When the new path exists, use the same initial state, decision sequence, and measurement contract for the paired run.
