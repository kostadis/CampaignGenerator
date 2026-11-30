# Validation guide

From the repository root, use the project’s Python test environment. These tests create disposable campaign fixtures and need no model credentials.

~~~sh
python -m pytest -q tests/test_summary_native_review_cards.py tests/test_summary_native_review_cards_contract.py tests/test_summary_native_review_cards_review_fixes.py tests/test_summary_native_authority_transactions.py tests/test_summary_native_review_cards_concurrency.py tests/test_summary_native_review_cards_recovery.py tests/test_summary_native_review_delegated.py
python -m pytest -q tests/test_summary_native_review_cards.py::test_scale_800_items_export_and_decide_under_60s --durations=1
~~~

The card suite checks that a late validation failure leaves zero decisions. The concurrency and recovery modules exercise these cases using disposable campaigns and independent processes.

| Exercise | Evidence to inspect |
| --- | --- |
| Confirm 99, 100, 101 and 120 eligible members, then one oversized card and the 802-item fixture | Compare every event and grouped receipt with the preview. Repeat with unmarked, refused and no-op members. Verify the scale test still passes. |
| Give a competing process item 120 before apply, then reverse the order | Use synchronization points with independent processes. Confirm zero writes from the losing stale plan, a complete winner, and preserved competing history. An unrelated edit that keeps the preview valid must survive. |
| Open the review during an active write and after simulated process exit | Shared readers see complete state or recovery guidance. Inspect the review view, receipts and authority ledger together. |
| Interrupt before journal preparation, after a prefix of target writes and after commit before response | Expect zero writes before preparation. For a pending transaction run the command below, reopen the review, and compare the full eligible set with history. Repeat recovery and confirm no duplicates. |
| Introduce unexpected target bytes while recovery is pending | Recovery must preserve those bytes and report attention required. |
| Reopen an old partially recorded review | Its recorded prefix remains history. Preview the remaining decisions, explicitly confirm, and verify only those members are added. |
| Confirm through the launcher and inspect stale and pending responses | The launcher reports the same result and recovery action as the CLI. Also exercise ordinary per-item and delegated writes to catch regressions in authorization and batch limits. |

Use the transaction ID reported for the disposable campaign:

~~~sh
summary_native authority recover "$TRANSACTION_ID" --json --config "$CAMPAIGN_DIR/config/config.yaml"
~~~
