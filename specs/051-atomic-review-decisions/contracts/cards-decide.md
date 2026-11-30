# Confirmed card decisions

The existing CLI arguments, launcher confirmation flow, decision file and success envelope remain the public interface. [Spec 043 CLI contract](../../043-review-card-contract/contracts/cards-cli.md)

| Situation | Observable outcome |
| --- | --- |
| Preview | Return the decision plan and a digest scoped to its target, reviewer and displayed decisions. Write zero decisions. |
| Valid confirmation | Return `REVIEW_CARDS_SAVED` after durable completion. `data.saved` has the existing ordered group receipts. Together they contain every newly written event exactly once. |
| No eligible members | Return `REVIEW_CARDS_SAVED` with `saved: []`. |
| Preview changed | Return `REVIEW_CARDS_PLAN_CHANGED` with the current plan for inspection. Require explicit reconfirmation. |
| Other pre-prepare refusal | Preserve the specific validation or custody cause. Zero decisions from this confirmation are committed. |
| Prepared operation interrupted | Surface recovery-required status, transaction ID and the existing authority recovery command. Withhold a success receipt until recovery completes. If recovery finds unexpected bytes, report attention required. |
| Original confirmation retried | Revalidate against current state. A fresh preview after a complete write shows no-ops for identical decisions; later supersessions require explicit review. |

Both CLI and launcher must preserve the distinction between refusal and pending recovery. A stale confirmation never silently authorizes the updated preview. The former partial-success detail for the card apply path is superseded. Other delegated batch commands retain their existing contract.
