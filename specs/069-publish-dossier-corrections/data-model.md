# Data Model

## Correction selection and preview

- Each member pairs an existing published slug with the campaign-relative path of one managed native draft. Validate both identity and origin. An empty selection, duplicate slug, foreign campaign, unsafe path, or reference to a retired or authored dossier is a refusal.
- A cause has a required kind (`summary` or `gm-ruling`) and a nonempty reference. The reference explains the correction and supplies no chapter selection.
- The persisted preview contains the canonical member ordering, selected draft and composition digests, verification and review proofs, coverage, previous target and log entry digests, full log digest, destination identity, campaign prefix, and exact fetched head. Each member has a readable diff.
- Use the shared publication request identity with a correction operation discriminator. The preview digest and request ID identify one exact confirmation. No synthetic chapter, census, delta plan, or review decision is created.

## Approved inputs and proof

- Per member, retain the exact draft and its canonical verification and composition artifacts, bound to that member and originating range. Record the applicable review ID, item revision, and accepted event ID. Native review custody determines the dependencies. The selected event, scope-specific fields already present on the approval, current verification, exact draft, and deterministic composition all have to agree.
- Chapter custody proof binds campaign, review generation and item, signed content digest, designated repository identity and object format, dependency path and verified regular Git blob ID. Retained proof is checked against the fetched destination tree. A legacy review without complete proof needs a separate explicit preparation step before correction preflight. Proof creation does not create or amend a sign-off.
- Record published coverage separately from the selected artifact range and run. Keep the prior dossier's coverage and existing identity. A selected draft from another review range must independently preserve that same stable historical event set and order.
- Use exact retained artifact snapshots where later operations require them. Bind their managed relative paths and digests to the publication receipt. Published bytes use the existing renderer, headers, and digest conventions.

## Publication record

- Use the ordinary slug, log entry, and target. Add an optional correction lineage pointer and active artifact locator to the log entry. Store correction receipts by request and member so subsequent corrections cannot overwrite their predecessors.
- Each receipt links the predecessor publication identity, same slug, coverage, body digest, and prior correction pointer if one exists. It records the cause, accepted review proof, artifact identities, and resulting publication facts. The request manifest links all member receipts.
- Preserve the existing rename `supersedes` chain. A correction does not claim that its slug was retired. A later ordinary publish retains the correction lineage pointer and uses its own normal artifact source. A rename carries the correction lineage into the successor's predecessor record.
- The baseline reader resolves exact artifact paths independently of coverage. Uncorrected legacy entries keep the current range-derived paths. A correction with a missing or wrong artifact refuses or reports a repair-required baseline, with no fallback to a different draft.

## States

| State | What the operator can do |
|---|---|
| Refused | Fix the member gate or refresh the preview. No live or log changes. |
| Preview ready | Review the complete selection, diff, cause and destination, then confirm its digest. |
| Submitted or unconfirmed | Use the saved publication request ID to verify delivery or safely retry. |
| Remote confirmed | The remote receipts prove publication, even if local reconciliation is pending. |
| Reconciled | All confirmed changes have been installed locally or were already present. |
