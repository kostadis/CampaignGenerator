# Quickstart and Validation

Follow the [CLI guide](../../docs/cli/story_migration.md) for runnable preview, prepare, rebuild and rehearsal commands. Use fresh disposable destinations. The [migration contract](contracts/story-migration.md) describes the corresponding input and output shapes.

```bash
python -m pytest tests/test_story_migration.py tests/test_story_migration_routes.py tests/test_hillsfar_prep_replay.py -q
```

1. Preview the same selected Ch. 62 sources twice and compare the reports. The source bytes stay intact. The review selection surfaces conflicting evidence, unknown approval and unsupported input.
2. Build each Ch. 62 candidate independently. Rebuild from the candidate after discarding the previous view. Compare the six heist uses, Mother's pending status and answer date, and exact embedded prose with #678. The accepted fixture shows one open prose review and zero firings.
3. Rehearse current-source and stale-source cases, interrupt the switch on both sides of publication, and restore the previous authority. Verify both retained generations.
4. Use **Setup → Story Migration** for equivalent command inputs and results. All decisions and reports live outside the browser.
