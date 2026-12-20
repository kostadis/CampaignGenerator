# Validation

The feature was tested with disposable campaigns, synthetic PDFs and a stub conversion backend. The Setup route test invokes the real CLI with that stub and streams its results. Browser tests use local API fixtures. No campaign data or live model endpoint was used.

## Commands and results

| Check | Result |
|---|---|
| `python -m pytest -q tests/test_party_config.py tests/test_party_config_service.py tests/test_sheet_naming.py tests/test_dnd_sheet.py tests/test_setup_routes.py` | 137 passed before changes and 181 passed after implementation. The new early-refusal test first reproduced client creation for a renamed export. |
| `npm --prefix frontend test` | 94 passed. |
| `npm --prefix frontend run build` | Passed. |
| `npm --prefix frontend run test:e2e -- --workers=4` | 113 passed. After final Setup styling and fixture changes, the two viewport cases and command-reference case were rerun and all three passed. |
| `python -m pytest -q` | The run terminated before completion. A fail-fast rerun stopped at the backend surface inventory assertion. The branch base and feature both have 32 registrars against the test's expectation of 31. Both include the same extra `session_doc/sd_sense_check.py` entry. |

## Acceptance

- Roster saves canonicalized numeric IDs, preserved other roster settings, and reloaded or cleared the optional mapping. Duplicate create, update, and replace-all submissions named both owners and preserved the saved roster.
- The mixed batch constructed one model client and converted one of five inputs. The changed downloader prefix and a model response naming another character still produced the roster-owned title, player and destination. The displaced sheet landed at its recorded level. A separate batch showed two distinct sheets for characters sharing one player.
- Renamed or malformed filenames, unknown or ambiguous IDs, competing inputs, unreadable sources and unusable rosters made zero conversion calls for the refused inputs. Entirely refused runs created no client. In a mixed run, independent files still saved and the CLI exited nonzero.
- A failed conversion, malformed rendered sheet, failed installation or changed roster mapping preserved the affected live sheet and archive. Independent conversions still completed.
- Setup preserved original case, spaces and selection order in paths passed to the CLI. The route relayed a successful save, a filename refusal and a missing-mapping refusal from the same run.
- At 1280×720 and 1024×600, reviewed browser screenshots and used the pointer to reach the import guidance with the command reference open. Tab moved to the conversion action and output. The long path wrapped, the filename and mapping diagnostics stayed reachable, and the final exit status remained visible.
