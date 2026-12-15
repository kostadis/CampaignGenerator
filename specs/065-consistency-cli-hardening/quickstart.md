# Quickstart Validation Guide: Consistency Check CLI Hardening

## Prerequisites

- Repo checkout on branch `065-consistency-cli-hardening`
- Python environment with dev dependencies (`/home/kostadis/.venv/bin/pytest`)

## 1. Automated Verification (Unit + Integration + Guardrails)

Run the consistency and guardrail test suites:

```bash
/home/kostadis/.venv/bin/pytest \
  tests/test_consistency_parser.py \
  tests/test_consistency_grouped.py \
  tests/test_consistency_canonical.py \
  tests/test_check_consistency_batch.py \
  tests/test_check_consistency_codex.py \
  tests/test_editor_pipeline.py \
  tests/test_cg_cli.py \
  tests/test_architecture_doc.py \
  -q
```

Expected: all tests pass with 0 failures.

## 2. Scenarios Verified

1. **Colon-inside-bold single-doc report (`**Location:**` / `**Issue:**`)**:
   - `check_consistency` and `sd_consistency` both report the exact finding count (`count_method == "field_marker"`) and print every issue summary line (never `"No issues found."`).
2. **Colon-inside-bold grouped report**:
   - `normalize_grouped_response` validates sections using `**Location:**`, `**Target text:**`, `**Issue:**`, `**Evidence:**`, `**Suggested fix:**` (and `**Affected documents:**` in `CROSS`) without raising `GroupedConsistencyProtocolError`, and returns exact `issue_count` and `issue_lines`.
3. **Alternative formats & unparsed guard**:
   - `### 1. Title` with 4 sub-bullets counts as 1 finding (not 4).
   - `**1. Wrong name**` / `1. **Wrong name**` counts accurately via `numbered_fallback`.
   - Non-empty unstructured critique returns `unparsed=True` and prints an explicit manual-review warning instead of `"No issues found."`.
   - Clean response (`"No consistency issues found."`, `"CLEAN"`) returns `issue_count=0`, `count_method="clean"`, `unparsed=False`.
4. **Loaded-context listing & deduplication**:
   - Run header prints every `[auto]` and `[context]` source with path and character count before the model call.
   - Repeated `--context` paths or paths duplicating default grounding docs are skipped once with a stderr note.
5. **Atomic `.sources.yaml` manifest (`--write-manifest`)**:
   - Writes `<report-stem>.sources.yaml` (or explicit path) atomically with exact `chars`, `sha256`, `resolved_path`, `issues_found`, `count_method`, and `adjudication: {status: pending, rulings: []}`.
   - On backend error or grouped protocol rejection, no manifest is created or overwritten.
6. **Structured `--json` output**:
   - `stdout` parses as a single valid JSON object matching `contracts/cli-and-manifest.md`; human headers/banners go to `stderr`.
7. **Web UI command builder (`server/routers/scene_editor.py`)**:
   - `_build_check_consistency_cmd` includes `--write-manifest`, pairing `consistency_report.sources.yaml` with `consistency_report.md` on every Session Doc Editor run.
