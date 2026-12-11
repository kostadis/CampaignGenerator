# Spike: GM rulings in the shared review store (research R8)

**Date**: 2026-12-11

**Setup**:

- `docs/` and `config/` of `~/out-of-the-abyss/out-of-the-abyss` copied into a scratch directory.
- 50 located notes from the stage-1 replay of ch002–080 (15 status rows, 10 thread notes, 16 events, 8 world, 1 party) staged as one `grounding_documents` review, `note-support`.
- Each item is `review_claim_against_evidence`, `item_id = note-<evidence_id[:16]>`, with one evidence row per support excerpt and one `summary-<digest>` input binding per chapter file. The binding's `semantic_sha256` is the digest of the cited scene's text.
- A fixed rationale is used, so the item's identity does not depend on the reviewer's wording.
- Rulings: 10 decided one at a time, then 40 in one batch (25 accept, 25 reject).
- The live campaign's `docs/authority.yaml` sha256 was the same before and after.

Scripts: `spike.py` and `spike2.py` in the session scratchpad. Throwaway, not committed.

## Answers

| # | Question | Measured |
|---|---|---|
| 1 | Preconditions | Needs `docs/reviews/campaign.json` and a version-2 `docs/authority.yaml`. OOTA, Storm Giants, Phandalin, toee and obelisk have both. `~/src/campaigns/Hillsfar` has neither, so it needs `review init` and an authority ledger before a single ruling. |
| 2 | Ledger side effects | **Every decision transaction rewrites `docs/authority.yaml` and bumps its revision, rejects included.** Ten single decisions took revision 138 to 148; an approval also appends a `ReviewDecisionRecord`. Each transaction stores a before and after copy of the whole ledger under `docs/authority/snapshots/`, permanently: **+3.4 MB per transaction** (+34.4 MB for 10 single rulings; +3.5 MB for the batch of 40). The GM filtered evidence digest did **not** change, so GM extraction keys survive. The GM authority manifest **did** change after every transaction, so every synth output recording it reports "authority inputs changed since this output — rerun synthesis with --force". |
| 3 | Decision path | `save_decisions` with the item's revision and digest works with no hand-built digests beyond what `read_review_state` returns. **3.3 s per transaction** (authority lock plus a full ledger rewrite), single or batched. Reading back 50 rulings: 0.04 s. |
| 4 | Wording | The viewer shows **Approve / Reject / Discuss**, with no explanatory text for this action: `renderClaimMeaning` maps only five other actions. Worse, `review_status` counts a **reject as still pending**, and "Hide approved" hides only approvals. In the store, reject means "reject the proposed action", so a note the GM rejected stays in the queue as pending. A rejection here is a final ruling, so this is the opposite meaning. |
| 5 | Copy | **Refused**: `REVIEW_CAMPAIGN_MOVED: deliberate verified rebind is required (git rev-parse failed for NPC publication)`. The only rebind path is the NPC publication branch. The spike rewrote `canonical_root` in the copy by hand, which is not a supported operation. |
| 6 | Re-staging and retirement | Re-staging an unchanged set computes zero additions, and the store refuses an empty append (`REVIEW_INVALID_SELECTION`), so an adapter must skip the call. **There is no API to retire an item**: a note that became SUPPORTED or disappeared stays in the review forever, and only its decision can be withdrawn. |
| 7 | Cost | Staging 50 items: 0.1 s, 53 files, 130 KB. Ruling in the viewer is one transaction per save: about 3.3 s and 3.4 MB of snapshots per ruling. At the measured rates, a queue of 500 notes ruled one at a time is about 27 minutes of lock time and **about 1.7 GB of permanent snapshots**. Batched, it is a few transactions. |

## Two further findings

- **Restricted audiences cannot be held at all.** `ReviewManifest.audience` and `ReviewItem.audience` are `Literal["gm"]`. FR-019 rulings for a restricted audience would need a schema change to the shared store.
- **Staleness is per file, not per scene.** Inserting one line into scene 032.05 made the item citing only 032.03 stale, and any new decision on it was refused (`REVIEW_STALE_CUSTODY`) until reverted. In the store, a summary correction anywhere in a chapter requires `review refresh` (a new generation) and a fresh ruling on every note citing that chapter. Under Option B, the evidence identity binds only the cited scene's text, so the same edit voids nothing.

## What Option A would buy

- An existing web viewer, including batch selection.
- An append-only audit trail.
- Export and import bundles, and delegated remote review.

None of these is needed to rule on a note, and the viewer would need a new action label and a change to how a reject is counted.

## Recommendation

**Option B: `docs/summary_native/note_review/rulings.yaml`**, written by `note-review-rule` and the queue table on the Summary-native page.

The decision rule in R8 required workable answers to questions 1–6 **without ledger side effects that invalidate drafts on every ruling**. Question 2 fails that outright. Questions 4, 5 and 6 and the audience limit each need changes to shared review code, which other features depend on.

Option B has none of these costs. Staleness is handled by the view digest (R14), scoped to the range's notes rather than to the whole ledger.

**What Option B gives up:** the store's audit trail. A ruling's history is the file's Git history, and `note-review-rule` stamps each entry with a date and an optional note. This is the GM's call.
