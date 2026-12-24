# Grounding bundle review and promotion

Promotion publishes a reviewed summary-native range as one managed generation.
It includes all four documents, the canon timeline, the full nested reference
tree, retained dependency records, a manifest, and an accountable receipt.

First complete [grounding bundle migration](grounding_bundle_migration.md).

## Review and sign-off workflow

`--config` names `config/config.yaml`, as on every `summary_native` command (run from the
campaign root and it can be omitted); `grounding.yaml` is read from beside it, and
`summary_native.out_root` resolves against the campaign root.

Create (or refresh) a v2 grounding-bundle sign-off review for an explicit range:

```bash
summary_native review document create promotion-check \
  --since 1 --until 3 --campaign-dir . --json
```

Sign the exact current v2 item for each of `world_state`, `campaign_state`,
`party`, and `planning` (via `summary_native review document sign` or the
Shared review UI). A changed source, support file, rule, audience, authority
record, or draft invalidates the affected sign-off.

Private phone review may save review decisions. It cannot run a model,
migrate, or publish.

> **Note (#813):** The legacy pairwise claims ontology checker
> (`summary_native claims ...` and `--check-report`) has been retired.
> Historical claim artifacts and promotion receipts remain read-only on disk.

## Preview and publish

```bash
summary_native promote --config config/config.yaml --since 1 --until 3 \
  --review promotion-check --dry-run --json
summary_native promote --config config/config.yaml --since 1 --until 3 \
  --review promotion-check \
  --preview-sha256 <preview-sha256> --request-id <unique-request-id> --json
```

Preview recomputes current source custody, outline checks, pointer checks,
exact-bytes document sign-offs, live differences, and the destination
generation. It writes nothing. Commit recomputes those bindings under the
publication lock and refuses a stale preview. Never submit a digest from an
earlier preview after refreshing.

An identical retry returns the original historical receipt, even after a newer
publication. Reusing a request ID for different intent refuses.

## Status, receipt, and recovery

```bash
summary_native promotion status --config config/config.yaml --json
summary_native promotion receipt --config config/config.yaml \
  --operation <operation-id> --json
summary_native promotion recover --config config/config.yaml \
  --operation <operation-id> --json
```

Status is read only and may report blocked, edited live, recovery required, or
unknown without claiming publication failed. A transport loss after activation
can produce `PROMOTION_COMMIT_UNKNOWN`; keep the operation ID and inspect or
recover it. Do not retry with a new request ID. Recovery either proves the
durable activation or aborts a known preactivation attempt. It never silently
publishes an orphan.
