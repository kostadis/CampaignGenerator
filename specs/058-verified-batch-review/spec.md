# Verified batch review

**Source issues** [#716](https://github.com/kostadis/CampaignGenerator/issues/716), [#717](https://github.com/kostadis/CampaignGenerator/issues/717)

## User scenarios

### US1 · Review on either private network (P1)

A reviewer gets both verified links in the first handoff when the batch opts into dual private delivery. Both links open the identical frozen page and save to the same durable state. A save from the other route is visible after reload and restart. A stale browser tab cannot overwrite a newer save. On restart, recover decisions committed by the latest verified receipt if an interrupted save left the normalized copy incomplete. When a route is unavailable, report the route and keep presenting the other verified link.

**Independent test:** Start a disposable two-listener review on loopback, fetch the same page on both listeners, save through each route in turn, verify notes and the receipt, restart and restore the latest save, and check a fixture with one unavailable listener.

### US2 · Reconstruct a reviewed grounding change from Git (P1)

A batch owner verifies the staged tree before merging and replays the same evidence from a clean checkout after merge. Every declared page artifact is a tracked file with the manifest digest. The saved export yields the exact decisions, notes, picks, and provenance. Runtime files and capability URLs stay outside merged evidence.

**Independent test:** Build a fixture, save a review, stage the bundle in a temporary repository, and compare replay with the live readback. Remove or change a staged artifact without changing the checkout and confirm the verifier refuses the candidate.

## Functional requirements

- **FR-001** Use one review service for both listeners. Bind only to the selected private IPv4 addresses and verify the requested page independently on each listener. Test loopback is supported.
- **FR-002** Persist current decisions, notes, picks, raw exports, and receipts with the existing bundle. Use one save lock and one persisted revision across routes. Recover an interrupted normalized copy from the committed raw export and receipt. Keep the capability in runtime state outside the bundle.
- **FR-003** Verify each manifest-declared artifact using candidate Git blob bytes. Replay validated saved decisions without mutating the bundle or Git index. Compare with an independent readback before merging.
- **FR-004** Preserve explicit evidence required for replay and omit runtime-only state. Document the staged-tree and post-merge procedure in the shared review kit and the batch grounding workflow.

## Success criteria

- A disposable dual-route test demonstrates identical page identity, revision conflicts, cross-route readback, receipt checking, and restart recovery.
- Missing staged artifacts, incorrect bytes, mismatched decisions or provenance, and unexpected runtime files cause a nonzero replay result.
