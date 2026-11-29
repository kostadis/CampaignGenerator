# Research

## Historical inputs and scope

**Decision** Use `af65f03244a32cce7b65533df4ee24f81967590d` for the starting snapshot and `3d52b32ee628e56633338d73ad891a06fe835a1e` for the post-ruling evidence. Use the reviewed Ch. 62 summary for played context. Use the dated prep's A4, A7 and A9 for the selected GM decisions.

**Rationale** The starting snapshot contains the pending move and old closing condition. The result commit contains the dated answers and their effects. The heist-window change appears in the Soulcoin Ledger, the Maerimydra sandbox and the Audit clock. Include the prep's ruling entry as an observed view. Verify each applicable excerpt during fixture collection.

**Alternatives considered** Copying all eleven changed files would introduce unrelated Underdoor moves and prep rulings. Reconstructing the before state from post-ruling prose would weaken the evidence. [Starting snapshot](https://github.com/kostadis/campaigns/tree/af65f0324) · [Result commit](https://github.com/kostadis/campaigns/commit/3d52b32ee)

## Answer status and move state

**Decision** Pin `f124d072a2658c8ee45ab814f1205ad71e19eac2` as the corrected behavior for tonight's answer. Verify a same-date ruling is accepted while the move remains pending and an earlier stamp cannot satisfy that check.

**Rationale** The pilot documented a false failure from the previous checker. Today's explicit elsewhere or commitment ruling can settle the question before an event occurs. Preserve the historical failure as a baseline note.

**Alternatives considered** Using the pre-fix checker as the acceptance oracle would reproduce the pilot's bug. Treating a dated answer as a firing would collapse two distinct observations. [Move check correction](https://github.com/kostadis/campaigns/commit/f124d072a)

## Exact text and synthetic cases

**Decision** Use a clearly labeled synthetic dependent passage for the byte comparison unless independently sourced historical approval is available. Capture travel, commitment and offscreen firing as separate simulations governed by the existing move rules.

**Rationale** The selected prep records Pass 1 and says Pass 2 scene lines had yet to be written. The pilot never ran the three additional cases. The offscreen firing simulation should exercise the ADVANCE report and overrule boundary for a committed trigger.

**Alternatives considered** Labeling Pass 1 prose as approved scene dialogue would invent an approval. Combining synthetic runs with the historical trace would obscure which outcomes were observed. [Dated prep](https://github.com/kostadis/campaigns/blob/3d52b32ee/Hillsfar/notes/session_prep/20261127_chapter_62.md) · [Moves design](https://github.com/kostadis/campaigns/blob/3d52b32ee/gm-assistant/working/arc-tracking/MOVES-DESIGN.md)

## Fixture and baseline

**Decision** Use CampaignGenerator's pytest fixture convention and a shared observation contract. Capture the current workflow run against a disposable copy. Retain archival pilot counts separately and defer the paired run until it is possible.

**Rationale** This gives an independent reviewer a resettable case and makes comparisons repeatable. A deterministic replay removes bookkeeping steps, with zero GM decisions delegated to a model. Any assisted walkthrough may apply documented verdicts and record measurements. Any unresolved precision choice goes to the GM before use.

**Alternatives considered** A standalone product command would add a user surface unrelated to the fixture. Measuring the old path from commit diffs alone would conflate changed paths with model-issued operations. Simulating the future metrics would create a comparison with no observations.
