# Preview story migration

Use this tool to inspect an explicitly selected slice of a legacy campaign, prepare a candidate, and check that the selected views can be rebuilt. The supported slice covers the Hillsfar Ch. 62 fixture's actor move and heist window, plus narrow typed legacy observations. The generated prep is a GM-only verification view.

## Run the Ch. 62 example

From a CampaignGenerator checkout with dependencies installed:

```bash
probe_dir=$(mktemp -d)
fixture=tests/fixtures/story_migration
python -m pipelines.story.cli preview \
  --campaign-dir "$fixture/accepted" \
  --selection "$fixture/selection-accepted.yaml" \
  --output "$probe_dir/preview"
python -m pipelines.story.cli prepare \
  --campaign-dir "$fixture/accepted" \
  --preview "$probe_dir/preview/preview.yaml" \
  --output "$probe_dir/candidate"
python -m pipelines.story.cli rebuild \
  --snapshot "$probe_dir/candidate" --output "$probe_dir/views"
python -m pipelines.story.cli rehearse \
  --snapshot "$probe_dir/candidate" --sandbox-dir "$probe_dir/rehearsal"
```

The installed `story_migration` command accepts the same arguments. The web UI offers the operations under **Setup → Story Migration**. Paths entered there refer to the server filesystem. Each operation requires a fresh output directory inside an existing parent. Preview and prepare outputs belong outside the selected source tree. `--json` returns a result suitable for another tool.

## Read and resolve the preview

`preview.yaml` records the selection, source digests, matches, proposed records and unresolved or unsupported inputs. Run the example with `selection-review.yaml` against `before` to see competing deadlines, unknown passage approval and an unsupported calendar sample. Resolve consequential ambiguity explicitly and make a fresh selection. If the preview flags a missing durable ID, pass a GM-approved identity disposition using `prepare --dispositions FILE`. Bind each decision to the preview, selected observation and exact source hash.

```yaml
preview_id: "<preview_id from preview.yaml>"
decisions:
  - observation_id: "<observation_id from preview.yaml>"
    source_sha256: "<source_sha256 from preview.yaml>"
    approval: "<recorded GM approval reference>"
    record_id: "<chosen stable ID>"
```

Approval for exact prose needs a reference to the recorded approval and a digest of the approved bytes. If an explicit ruling dependency has changed since the approved wording, the rebuilt output retains the embedded text and reports the open review.

## Inspect the rehearsal

`rehearsal/rehearsal.yaml` shows which generation readers resolve before and after the publication point. It records stale-source and stale-authority refusals, explicit recovery from an invalid selector, and restoration of the previous authority. Both generations remain in the rehearsal output. The exercise uses a frozen evidence copy and simulated interruption points around the real selector switch on a local filesystem.

The current command has no production activation operation. Future activation requires coordinating all readers and writers and retaining both the prior authority and new approved records. A reader using the new contract should report a missing or invalid selector as an actionable migration or recovery error. See the [rehearsal and recovery contract](../../specs/046-story-record-migration/migration.md).
