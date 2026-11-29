# Implementation plan for review decision freshness (#656)

**Goal** Make review status, CLI show and card export agree on which item revision has a live decision. [Approved design](../specs/2026-11-28-review-decision-freshness-design.md).

## 1. Reproduce the disagreement

- [ ] In tests/test_summary_native_review_cards.py, use an eligible review item and the existing store fixtures. Approve revision 1, restage revision 2, then approve revision 2. Read status, CLI show and exported cards at each step. Assert approved counts of 1, 0, 1; pending counts of 0, 1, 0 for the single item; and card membership of false, true, false. The middle CLI page shows pending and stale, while item detail retains the earlier event.
- [ ] Run the new test against the original code. Confirm the failure is the stale status approval.

## 2. Share the read rule

- [ ] Move EventIndex and the current-decision check into pipelines/summary_native/review/decision_state.py. Keep delegated.py callers compatible. For the latest event, require a decision revision, a supported verdict, matching item revision and review digest, and absence from stale IDs. Withdrawals cannot qualify.
- [ ] In store.py, keep the locked snapshot and disk custody calculation. Index its events once. Handle stale-at-refresh and withdrawals before counting a current verdict; otherwise count the item as pending. Preserve reject/discuss pending semantics.
- [ ] In cli.py, use the shared index for detail, page entries and whole-review counts. Keep stale labeling distinct from existence of a current verdict. In cards.py retain eligibility and discuss-card behavior, using the same underlying predicate through the delegated interface.

## 3. Verify

- [ ] Cover digest-only mismatch, withdrawal following an approval, and an item marked stale at refresh. Confirm the earlier event never becomes current by fallback. Exercise a valid reject and discuss, including existing card filtering.
- [ ] Run the new regression, then the review suite with `python -m pytest -q tests -k summary_native_review`. Verify the live-custody regression for #647 alongside the freshness checks and inspect the diff for changes to persisted records or CLI output shape.

**Review focus** Historical event detail, stale-at-refresh versus live source custody, withdrawal counts, discuss-card eligibility, and compatibility with delegated consumers of EventIndex.
