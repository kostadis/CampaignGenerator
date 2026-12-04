# Validation Guide

Run from the repository root with the project test environment active. Use disposable campaign directories and synthetic variants from #216.

```sh
python -m pytest -q tests/test_registry_import.py tests/test_registry_mcp.py tests/test_ensemble_registry_endpoint.py
```

| Case | Expected result |
| --- | --- |
| An ensemble alias map groups Klarg/Clarg and Glasstaff/Glastaff | Check lists the excluded source. Its terms contribute zero grouping or presence findings. |
| A reviewed merge disagrees with the registry and a reviewed rejection has been merged | Both findings remain visible, with the same result through CLI, MCP, and ensemble status. |
| A stale generated identity projection coexists with the ensemble garble map | Project refreshes identity output. Compare the glossary and ensemble map byte for byte before and after. |
| A glossary-derived map occupies the identity destination | Project exits nonzero and explains the collision. Both projection targets retain their before-state. |
| The registry contains a legitimate nickname but omits the garble | Run the relevant existing consistency identity tests. The nickname stays valid and the garble remains eligible to be flagged. |

Run the frontend test for the ensemble registry panel and assert notices are visible both with and without actionable findings.


## Recorded verification

The unchanged base passed 80 tests across registry import, MCP, ensemble status and canonical consistency. The implementation passed 110 backend tests across those modules and the dossier-read guardrail. The ensemble component run passed 4 tests, and Vue type checking passed. The backend regressions use disposable campaign directories and a stubbed consistency renderer.

The projection guard detects a destination linked to a known transcription source and recognized glossary pairs in a legacy map. A map with no affirmative transcription evidence remains subject to the normal projection checks. The feature does not attempt to classify every historical map.
