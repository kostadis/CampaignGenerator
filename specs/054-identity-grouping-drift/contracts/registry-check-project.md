# Registry check and project contract

## Check

`registry check CAMPAIGN_DIR` and the corresponding MCP tool retain their current arguments. The report retains the existing grouping, fuzzy, presence, and provenance categories. A skipped-source section identifies an existing excluded alias map by campaign-relative path and reason. A skipped map contributes zero grouping or presence records. A missing optional map needs no notice. Existing statuses for actionable findings remain in effect.

Ensemble status adds `check.source_notices`, a list of objects with `path` and `reason` strings. Existing fields keep their meanings. The UI renders notices independently of the clean indicator, with clean wording scoped to the sources examined.

## Project

`registry project CAMPAIGN_DIR` and its corresponding MCP tool retain their current arguments. On success, the engine writes the registry-derived alias and inventory outputs with their existing representations. If the current alias destination has known transcription content or cannot be read or parsed as an existing projection, exit nonzero and name the path and reason. Leave both outputs and the glossary untouched on that refusal.
