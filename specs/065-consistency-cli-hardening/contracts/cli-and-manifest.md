# CLI, Manifest, and Web UI Interface Contracts

## 1. `check_consistency` CLI Flags

Existing flags remain unchanged (`documents`, `--config`, `--context`, `--model`, `--backend`, `--batch`, `--output`, `--verbose`, backend effort/reasoning flags). Two additive flags are introduced:

| Flag | Syntax | Default | Behavior |
|---|---|---|---|
| `--write-manifest` | `--write-manifest [PATH]` (`nargs="?"`, `const=""`, `default=None`) | `None` (off) | When provided with no path, writes the provenance manifest to `<report-stem>.sources.yaml` (if `--output` is given) or `<first-doc-stem>.consistency_sources.yaml` (otherwise). When provided with `PATH`, writes to `PATH`. Always written atomically and only after a successful run; if an existing manifest at the target path contains human-authored adjudication rulings (non-empty `rulings` or non-`"pending"` status), preserves it verbatim as `<base>.prior-<YYYYMMDDTHHMMSSZ>.sources.yaml` before replacing it and emits a warning. |
| `--json` | `--json` (`action="store_true"`) | `False` | Routes human-readable header/summary/report output to `sys.stderr` and prints a single JSON object to `sys.stdout`. |

## 2. Loaded-Context Run Header (Human Output)

Printed immediately after the `Context : N document(s), ... shared chars` line (to `stdout` normally, or `stderr` when `--json` is set) **before** the model call begins:

```text
Context  : 4 document(s), 71,786 shared chars
Sources  :
  - [auto] entity_registry: docs/entity_registry.yaml (9,120 chars)
  - [auto] campaign_state: docs/campaign_state.md (21,044 chars)
  - [auto] world_state: docs/world_state.md (33,210 chars)
  - [context] party.md: docs/party.md (8,412 chars)
```

Deduplication rule:
- If `--context` repeats a path already included (either `docs/entity_registry.yaml`, a configured default grounding doc, or an earlier `--context` entry), the duplicate is skipped with a single `Note: skipping duplicate --context ...` line on `stderr` and does not inflate `N` or appear twice in `Sources`.

## 3. Finding Summary Banner

Replaces `report.count("**Location**")` in both `check_consistency.py` and `sd_consistency.py`:

- **Structured findings (`issue_count > 0`):**
  - If `count_method == "field_marker"`: `Found {issue_count} potential issue(s):` followed by each matched `issue_line`.
  - If `count_method` is a fallback (`heading_fallback`, `numbered_fallback`, `bullet_fallback`): `Found {issue_count} potential issue(s) (parsed via {count_method}):` followed by each matched `issue_line`.
- **Unparsed non-clean report (`unparsed is True`):**
  - Prints: `Warning: report body is non-empty but no structured finding markers were matched — review the report manually.` (NEVER prints `No issues found.`).
- **Clean report (`count_method == "clean"`):**
  - Prints: `No issues found.`

## 4. Structured `--json` Output Schema (`stdout`)

```json
{
  "schema_version": 1,
  "timestamp": "2026-12-15T07:40:00+00:00",
  "campaign": "phandalin",
  "campaign_root": "/abs/path/to/campaign",
  "documents_checked": [
    {
      "path": "summaries/007/session-summary.md",
      "resolved_path": "/abs/path/to/campaign/summaries/007/session-summary.md",
      "chars": 18420,
      "sha256": "<64-hex>"
    }
  ],
  "grouped": false,
  "report": "summaries/007/consistency_report.md",
  "report_resolved_path": "/abs/path/to/campaign/summaries/007/consistency_report.md",
  "manifest_path": "/abs/path/to/campaign/summaries/007/consistency_report.sources.yaml",
  "config": "config/config.yaml",
  "config_resolved_path": "/abs/path/to/campaign/config/config.yaml",
  "backend": "claude-code",
  "model": "claude-opus-4-8",
  "issues_found": 5,
  "count_method": "field_marker",
  "unparsed": false,
  "issue_lines": [
    "- **Issue:** Wrong NPC name"
  ],
  "sources": {
    "auto_loaded": [
      {
        "label": "entity_registry",
        "path": "docs/entity_registry.yaml",
        "resolved_path": "/abs/path/to/campaign/docs/entity_registry.yaml",
        "chars": 9120,
        "sha256": "<64-hex>"
      }
    ],
    "context": [
      {
        "label": "party.md",
        "path": "docs/party.md",
        "resolved_path": "/abs/path/to/campaign/docs/party.md",
        "chars": 8412,
        "sha256": "<64-hex>"
      }
    ]
  },
  "warnings": []
}
```

`report`, `report_resolved_path`, and `manifest_path` are `null` when `--output` / `--write-manifest` were not requested. Key names (`config`, `config_resolved_path`, `report`, `report_resolved_path`) match the YAML manifest schema identically. `warnings` records `check_consistency`-level run warnings (`unparsed` report body, skipped duplicate `--context` files, skipped PC pronoun review, archived prior manifest with human rulings); backend-level stderr notices (such as `claude-code` `stop_reason=max_tokens` banners) remain on `stderr` without corrupting `stdout` JSON.

## 5. Web UI Integration Contract (`server/routers/scene_editor.py`)

- `_build_check_consistency_cmd(request, cfg)` appends `"--write-manifest"` to the spawned `check_consistency` argv.
- Effect: every Web UI Session Doc Editor consistency check writes `<narration_dir>/consistency_report.sources.yaml` beside `<narration_dir>/consistency_report.md`, and its SSE stream automatically surfaces the explicit `Sources :` listing and colon-resilient finding count without changing any HTTP route paths or Vue payloads.
- **Constitution Principle XI Exemption (recorded):** `--json` is explicitly ruled a CLI/skill-automation-only output format (the Web UI consumes the live SSE stream and saved markdown/manifest artifacts directly).
