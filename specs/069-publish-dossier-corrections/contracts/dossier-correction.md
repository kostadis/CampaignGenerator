# Dossier Correction Contract

## Command and workflow

Add a dedicated correction operation in the `summary_native` command family. The proposed leaves are:

```text
summary_native npc-correction custody-prepare --member SLUG=DRAFT_PATH [--member SLUG=DRAFT_PATH ...] --json
summary_native npc-correction preflight --member SLUG=DRAFT_PATH [--member SLUG=DRAFT_PATH ...] --cause-kind summary|gm-ruling --cause-ref REFERENCE --json
summary_native npc-correction preview   --member SLUG=DRAFT_PATH [--member SLUG=DRAFT_PATH ...] --cause-kind summary|gm-ruling --cause-ref REFERENCE --json
summary_native npc-correction show      --preview-sha SHA --json
summary_native npc-correction confirm   --preview-sha SHA --json
summary_native delta npc status --request-id ID
summary_native delta npc retry --request-id ID
```

`DRAFT_PATH` is campaign-relative and must resolve to the managed native draft for the member. The saved preview carries the complete selection. Confirmation uses only the explicit digest and cannot inherit a changed form selection. Preview creation writes the saved preview, while preflight has no publication writes. A passing preview shows the exact target branch and baseline, each chosen draft and approval, the before/after diff, and the cause. Confirmation checks them all again before submitting one fast-forward candidate.

When an older sign-off has no retained chapter custody proof, the separate `custody-prepare` action may read only the already-bound chapter inputs to establish the Git blob identities. It cannot publish or change an approval. No chapter-source bytes are read by correction preflight, preview, or confirm.

Use the existing structured refusal conventions for invalid input, gate failure, and stale preview. Each member-specific failure identifies the slug and gate. Verification, missing approval, mismatched member, and destination drift are distinct outcomes. Use the existing request statuses and receipt-driven retry. Recovery by request ID can confirm a previously accepted write even if the draft or approval has changed since that acceptance.

## Web

Add a correction action to the existing NPC lineage workflow. Use the existing campaign context and show the designated branch. Let the GM explicitly pair each published member with a draft, enter the cause, prepare missing legacy custody proof when needed, run preflight, inspect the diff and confirm the stored preview. A CLI-created preview can be looked up by digest in the UI and a UI-created preview exposes its digest for CLI confirmation. Show the request ID, result and retry action when delivery is uncertain. The UI uses the same CLI-backed preflight and publication responses. A change to the form invalidates its confirmation control until the new selection is previewed.

Extend the existing NPC lineage and delta publication route groups with thin command forwarding. Do not duplicate validation, draft selection rules, preview reconstruction, or publication logic in the browser or server. Reuse existing shared controls and diff presentation. Keep keyboard and pointer access at 1280×720 and 1024×600, including scrolling both axes together when a preview contains wide lines.

## Publication boundary

One commit contains all selected dossier updates and their required lineage and retained proof. Unselected dossier bodies and entries remain byte-identical. Existing actor validation, retired-target checks and destination configuration apply. This operation writes no chapter summaries, grounding generations, authored dossiers, or chapter-delta state.
