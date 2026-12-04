# Verified batch review implementation plan

**Spec** [spec.md](spec.md)

**Tech stack** Python standard library, the shared review artifact kit and Git plumbing.

The running workflow lives in mytools. Update its canonical shared review-pages scripts, tests, and batch grounding references in an isolated checkout based on mytools origin/main. CampaignGenerator retains this specification and implementation record.

## Design

- Keep one handler for the default single listener and the opt-in dual profile. A known exact IPv4 per route gives stable private binding and route-specific verification. The capability and revision metadata added to live responses do not change the frozen HTML. Use the receipt as the commit point and derive the revision from the digest of normalized decisions. On restart, reconstruct an interrupted normalized copy from the receipt-linked raw export.
- Read Git blobs using a pinned tree and an exact repository-relative bundle directory. Verify digest and replay with the same page validation as live readback. A temporary materialization of selected blobs lets both source types use the same readback validation. A verification snapshot taken from the live saved review pins exact decisions and provenance before staging.
- Reuse the existing saved decisions, raw export and receipt contract. Document which files to stage and the command to verify the staged tree or a merge commit.

## Constitution check

I and VIII store decisions and evidence in discoverable disk records. II and IX preserve human authorization and confine serving to the existing review interface. III separates frozen rendering from Git replay. IV and VII retain the reviewer-visible artifacts and reuse the existing readback. V, VI, XI and XII share one handler and one CLI verifier with explicit options. X selects the bundle and tree explicitly. XIII keeps existing bundles readable and adds revision metadata to served responses without a frozen-artifact migration.

## Verification

Use an isolated Git fixture with deliberate differences between index and worktree, and a disposable two-listener fixture with no live decisions. Exercise unavailable routes, cross-route readback, stale writes, restart, missing or modified Git blobs, and exact decision provenance.
