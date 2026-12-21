# Research Decisions

## A correction has its own publication scope

**Decision** — Give corrections an explicit same-slug operation in the existing `summary_native` family. It submits to the existing designated NPC branch and uses the existing remote and journal helpers.

**Rationale** — [Delta NPC update](../../pipelines/summary_native/delta/npc_update.py) builds from census and chapter evidence. Reusing it for a historical ruling would attach the wrong chapter semantics. The [remote lineage publisher](../../pipelines/summary_native/delta/publication_lineage.py) already shows how a different operation can use the same designation, fast-forward push, request manifest, and recovery. The [remote adapter](../../pipelines/summary_native/delta/publication_remote.py) verifies ordinary baselines and restricts each candidate to a single parent and explicit paths.

**Alternatives considered** — Replaying a historical delta risks duplicating events. Reusing rename's baseline exemption would allow an unrelated hand-patch repair and conflict with the same-slug requirement. A second transport would duplicate the destination and failure semantics.

## Draft approval and final published composition

**Decision** — Share the existing exact native sign-off authority and item dependency derivation. Use one locked review-state read for the current decision, item, custody generation and semantic stale markers. Verify the selected draft, evidence and verifier output, then compare the retained final GM composition to the existing deterministic composition of those inputs and applicable authored material. Honor any additional composition and original publication bindings attached to a richer approval.

**Rationale** — [Native publish](../../pipelines/summary_native/npc_publish.py) already checks the draft's exact bytes, passing verification, accepted ledger event and review item. Its composition header alone cannot prove the body was unchanged. [Delta publication preflight](../../pipelines/summary_native/delta/publication_service.py) shows an exact composition comparison. A legacy draft approval covers content, while the new immutable preview and explicit confirmation authorize submission to the designated branch. A richer destination-scoped approval must still satisfy its original scope where applicable.

**Alternatives considered** — A matching filename, arbitrary passing verification report, or older superseded event cannot authorize publication. Generating a fresh draft or review would discard the approval this feature is intended to reuse.

## Preview and recovery

**Decision** — Bind the exact fetched destination head and relevant current artifacts into the preview. Build one atomic candidate with all selected targets, the updated log, necessary retained artifacts, receipts, and request manifest. Confirm existing accepted attempts from the recorded manifest and receipts before checking old input freshness on retry. Reconcile locally only against expected preimages and current remote state.

**Rationale** — The [attempt journal](../../pipelines/summary_native/delta/publication_attempt.py) already records and recovers ambiguous delivery. A branch advance invalidates an unused preview. Once a request is accepted, old inputs may legitimately be superseded. Recovery must prove it was accepted and avoid reapplying an older change over newer publication.

**Alternatives considered** — Automatically rebuilding on an unrelated branch advance could be sound with a separate exact-state comparison. Binding the head is simpler and makes review predictable. A per-member push could publish a partial ruling.

## Same-slug lineage and later delta inputs

**Decision** — Keep published coverage separate from the origin range of the signed draft. Persist a correction pointer and retained artifacts in additive publication metadata. Keep existing rename lineage and use an explicit correction predecessor link.

**Rationale** — [Baseline construction](../../pipelines/summary_native/delta/npc_baseline.py) currently uses the log range for both the chapter horizon and artifact paths. [Later drafts](../../pipelines/summary_native/delta/npc_update.py) independently reconstruct paths for prior draft and inherited evidence. Centralize those locators so both use the approved corrected artifacts and the original coverage. The remote validator's existing `supersedes` record requires that the predecessor slug is gone, which is incorrect for a correction. Verify existing ordered history with current section and citation parsing. Corrected wording can vary while chapter/event membership and order remain stable. Refuse if the available artifacts cannot establish those facts.

**Alternatives considered** — Updating the log range to the selected draft range could shift the inheritance horizon. Copying drafts into an older mutable range would change the identity bound by native sign-off. Fabricating a new grounding generation would change the semantics of [rebind](../../pipelines/summary_native/delta/rebind.py) unnecessarily. Pending rebind and delta work should use the ordinary corrected baseline and keep existing stale-binding protections.

## Chapter custody without chapter reads during publication

**Decision** — Keep preflight, preview, and confirmation free of chapter-source byte reads. For each chapter dependency derived by the existing review rules, use a retained custody proof that connects the review's recorded content digest to an exact regular Git blob at the designated branch path. During publication compare only the fetched tree metadata at that path to the proof. Use the existing byte checks for non-chapter artifacts. If a legacy sign-off has no complete proof, expose an explicit preparation step through the native review authority. It verifies only the already-bound source bytes independently of correction publication, records the proof, and reuses the existing sign-off if every digest matches. It rereads no unrelated summaries and runs no extraction, verifier rerun, redraft, or sign-off. Where an exact retained source-custody snapshot already exists, it can establish the mapping without opening the original source body. A missing, stale, or foreign proof blocks the correction.

**Rationale** — [SourceFile](../../pipelines/summary_native/review/models.py) stores path, content digest, and size. It has no Git blob identity. Default [disk custody](../../pipelines/summary_native/review/custody.py) opens byte streams, including chapter dependencies. A legacy digest and a current Git blob ID alone cannot establish equality. The [grounding custody store](../../pipelines/summary_native/delta/custody_store.py) retains exact summary snapshots in some cases, but those snapshots do not cover every ordinary native review. Receipt-bound proof preparation is necessary only for dependencies not already covered. The designated branch is the chapter freshness authority for this path.

**Alternatives considered** — Compute the exact known content digests during preflight and confirmation. That keeps the no-replay property and avoids separate setup, but reads chapter bytes during publication. Trusting archived verification or matching file names without a current custody proof would weaken the existing gate.
