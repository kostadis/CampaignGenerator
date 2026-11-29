# Implementation plan — Publish reviewed NPC dossiers from another checkout

**Feature** 049-publish-reviewed-npcs · **Date** 2026-11-28 · [Approved scope](spec.md)

## Summary

Make the designated Git branch the single publication authority. Preserve the existing GM review and exact-member preview. Prepare the entire selection away from live files, advance one remote ref from its validated revision, then reconcile the local checkout. A successful local file write cannot establish publication.

## Technical context

Python ≥3.10, Git CLI, filesystem-backed campaign records, existing CLI, HTTP and web front end. Target Linux and Windows through WSL. Use pytest with a disposable bare remote and two independent clones. Seven selected dossiers exercise the reported case. This workflow requires zero model calls.

## Constitution check

Before design, principles I, II, IV and X require durable evidence, human sign-off, exact bytes and explicit selection. After design, those constraints hold through a digest-bound preview and remote receipt. Principles V, VI, VIII, IX, XI and XII require one Git adapter behind the existing CLI, equivalent web controls, discoverable pending operations and shared settings. Under XIII, document initial designation and compatibility with existing receipts before rollout. No automatic conversion of campaign identity or publication history. Retrieval and generation are outside this workflow.

## Project structure and implementation sequence

1. In the campaign configuration and delta transfer layer, implement explicit remote and full branch selection, one Git adapter, remote identity proof and baseline validation. Split root accessibility checks from identity-file checks. In review/store.py and delta/cli_plan.py consume that proof on moved checkouts. Retain existing review access for unrelated workflows.
2. In pipelines/summary_native/delta/npc_update.py and pipelines/summary_native/npc_publish.py separate preparation from delivery. Reuse verification, review_binding, member dependency checks, preview rows, published log and ordinary receipt formats. Build immutable candidate bytes in isolation. If any selected member is held, fail the whole requested publication before advancing the ref.
3. Add durable attempt tracking, conditional push, subsequent receipt lookup, and safe local reconciliation as specified in [the data model](data-model.md). Route direct npc-publish, delta npc publish, and delta run resume through the same publication boundary. Preserve existing caller output fields. Explicitly test that direct force options cannot override remote authority or exact sign-off.
4. Extend existing CLI and incremental-update web controls with configuration, preview, confirmation, conflict and recovery states. Keep server routes as adapters. Update docs/cli/delta_howto.md with configuration, migration, refusal and recovery examples.
5. Exercise [the validation guide](quickstart.md), including standalone, resumed and web publication. Check that ordinary receipts remain readable by existing consumers. Inspect the independent fix/offline-npc-publication worktree before reusing any changes: a local takeover record cannot serialize remote publication.

Design artifacts: [research](research.md), [data model](data-model.md), [interface contract](contracts/publication.md), [quickstart](quickstart.md).
