# Validation Quickstart: Attribute Sheets by Export ID

Use a disposable campaign with two mapped characters, an unmapped character, and existing sheets with readable archive levels. Use a stub conversion backend that records calls and can return a deliberately wrong character name or fail a selected conversion.

Run after implementation.

```bash
python -m pytest -q tests/test_party_config.py tests/test_party_config_service.py \
  tests/test_sheet_naming.py tests/test_dnd_sheet.py tests/test_setup_routes.py
npm --prefix frontend test
npm --prefix frontend run build
npm --prefix frontend run test:e2e -- dnd-sheet.spec.ts setup-command-reference.spec.ts
```

1. Enter two different IDs for characters played by the same player through the existing party roster editor. Reload and inspect the roster on disk. Attempt a duplicate assignment and verify the error identifies which entries conflict.
2. Use the [CLI contract](contracts/sheet-import.md) to convert a mapped export. Repeat with a different downloader prefix in another clean fixture. Make the stub return the other character's name. Check the intended file, roster-owned title and player, and the archive of the displaced sheet.
3. Submit a mixed batch containing a mapped export, a renamed PDF, an unknown ID and two paths for another mapped ID. Check that all preflight results precede the first conversion, only the independent valid file reaches the stub and changes its sheet, and the run reports partial failure. Repeat with an unusable roster and verify that client construction is skipped and no fallback file appears.
4. Introduce a duplicate ID in a disposable hand-edited roster and run a mixed batch. Verify only files for the ambiguous ID are refused. Separately make the stub fail and verify the affected existing sheet and archive remain intact while eligible unrelated work can finish.
5. Repeat the valid and refused roster imports through Setup. Verify the CLI and web report the same destinations and reasons. At 1280×720 and 1024×600, review shared styles and use keyboard and pointer scrolling to reach the filename guidance, refusal output, and the next action. Include a long pathname and keep a panel open during the check.
