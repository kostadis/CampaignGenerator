# Verified extraction carry

## User Story 1 — Reuse verified historical chunks in a managed rebuild

An operator selecting a new extraction producer can carry verified historical
chunks from an explicitly named campaign range. Only chunks whose input or
artifact fails the carry checks need a call to the new producer.

## Requirements

- FR-001 Add an explicit cross-range, cross-producer carry operation.
- FR-002 Check exact source bytes, prompts, scope, authority, and supported
  schema and checker revisions. Re-run the current checker over saved raw output.
- FR-003 Preserve original producer, key and hashes on carried chunks. Keep the
  normal raw cache keyed to the exact inference settings.
- FR-004 Schedule missing or invalid chunks without invalidating usable siblings.

## Success Criteria

- SC-001 A managed test run with two producers records the original producer
  and sends only new or changed chunks to the selected model.
- SC-002 An unchanged build with an explicit compatible carry makes zero calls.
