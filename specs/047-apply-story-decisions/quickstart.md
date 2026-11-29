# Quickstart and Validation

From CampaignGenerator, run the [A7 skill-facing replay](../../tests/fixtures/story_decisions/README.md):

```bash
python tests/fixtures/story_decisions/replay_a7.py
```

It imports the Ch. 62 before fixture and initializes a disposable authority. The adapter previews the recorded GM question, records the explicit verdict, applies it and rebuilds from the committed generation. It verifies the six declared uses, exact embedded approved passage and one open review. A separate process retries the same request and checks the original receipt and unchanged file tree. The [captured observations](../../tests/fixtures/story_decisions/replay-observations.json) describe the bounded measurement and how it differs from #678.

To exercise these operations independently, install the package and run `story_decision --help`. Use the same inputs under **Setup → Story Migration → Story decisions**. Paths in the UI are server filesystem paths. See the [operation contract](contracts/story-decisions.md). This workflow accepts a fresh disposable authority directory initialized from a verified #679 snapshot.

```bash
python -m pytest tests/test_story_decisions.py tests/test_story_decision_routes.py \
  tests/test_story_migration.py tests/test_story_migration_routes.py \
  tests/test_hillsfar_prep_replay.py -q
```

Tests check dated A4 answers without firing, reviewed outcome custody, competing writers, stale approvals, publication interruption, and restoration of an incomplete view without asking the GM again. Frontend checks verify the setup surface and its invocation path. This experiment uses recorded verdicts beside synthetic approved prose and reviewed-summary evidence. Full production rendering and skill rollout remain #681 and #682.
