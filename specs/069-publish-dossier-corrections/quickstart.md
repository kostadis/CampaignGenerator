# Validation Quickstart

## Prepare the acceptance fixture

Use temporary campaign checkouts and a disposable bare Git remote. Extend existing NPC publication test fixtures. Create three already published dossiers representing the Harper Seat, Adrian, and Cullen Sharpe, plus one unaffected dossier. Give the three selected members distinct signed drafts from their original review ranges, with at least one draft range different from the live dossier's coverage. Produce real native review events. Point the campaign to the fixture's published branch. The selected NPCs should be absent from the current chapter.

Record the remote head, dossier and log digests, original chapter coverage and ordered history events, and current approval IDs. Instrument model calls, chapter parsing, and the applicable custody checks. No real campaign or remote service is required.

## Exercise the workflow

Before the happy path, use one legacy sign-off without retained chapter custody proof. Confirm preflight refuses without opening chapter bytes. Run explicit proof preparation with exact bound inputs and check that the original approval IDs stay unchanged. Instrument all chapter-source byte reads during preflight, preview, and confirmation. They must remain zero. Repeat with mismatched source proof and check that the entire batch is held.

1. Use the [contract](contracts/dossier-correction.md) to preflight, preview and confirm the three explicit member/draft choices with a recorded ruling. Check the diff and current branch in the preview. Expect a single new commit with the three corrected bodies and receipts. Compare the approved wording, preserved event count and coverage, unchanged fourth dossier, and original approval IDs.
2. Repeat with one draft changed after sign-off, a withdrawn approval, invalid verification, altered composition, a mismatched draft identity, and a moved destination head. Each case should leave every selected published target and record unchanged. Try an empty selection and two drafts for one slug.
3. Simulate ambiguous delivery after the remote accepts the commit. Retry with the request ID, check that it resolves to the accepted commit, and verify that no duplicate receipt or history is produced. Test local reconciliation with an already-applied write and with a divergent local copy. A divergent checkout must report pending reconciliation without overwriting local work.
4. Rebind an ordinary pending plan and then run a later delta in which a corrected NPC appears. Verify the corrected baseline uses its signed artifacts, applies the old horizon, and carries the corrected history forward once. Check that a pending binding for any older artifacts still undergoes its normal staleness checks.
5. Run a second correction and an ordinary later publish. Walk the predecessor records and verify that the original correction remains traceable. Exercise a rename on a disposable corrected dossier and check that both the rename and prior correction history remain visible.
6. In the browser, enter the same selections and cause, inspect one refusal and a passing preview, and cross-confirm a preview produced by the CLI. At 1280×720 and 1024×600, use keyboard and pointer to reach selection, error, diff and confirmation. Use a long diff line and enough rows to scroll both axes.

## Automated checks

At implementation time, add dedicated correction tests alongside the existing suites below. Run the new tests with the related existing remote publication, lineage, baseline, rebind, and route suites, against temporary remotes only.

```bash
python -m pytest -q tests/test_npc_remote_publication.py tests/test_npc_lineage_remote.py tests/test_npc_lineage_republish.py tests/test_delta_npc_baseline.py tests/test_delta_npc_e2e.py tests/test_rebase_rebind.py tests/test_summary_native_lineage_routes.py
npm --prefix frontend test
npm --prefix frontend run build
npm --prefix frontend run test:e2e -- npc-correction.spec.ts
```
