# Research

## Reuse the #679 authority boundary

**Decision** Extend the verified-generation contract so the decision, record changes and receipt publish with one authority selector replacement. Reuse #679's durable staging, digest verification, campaign lock and bounded rebuild.

**Rationale** The existing publisher assumes its caller holds the lock and has verified the target. Its rehearsal checks a synthetic input, so the new wrapper must verify actual authority, consulted revisions, evidence and approval. Stage under the generations directory without reacquiring the authority-root lock. Rebuild after releasing the lock.

**Alternatives considered** In-place Markdown updates could expose partial state. A separate receipt file would introduce another publication boundary. Record and receipt publication in one generation avoids both failures.

**Dependency** #679 is implemented in a separate, uncommitted worktree at planning time. Bring in its reviewed commit before implementation. Its snapshot loader currently expects a fixed set of verified files. Specify receipt compatibility and document an explicit upgrade if the generation format breaks compatibility.

## Idempotency and concurrent changes

**Decision** Under one authority-root writer lock, inspect the committed receipt history for the campaign and operation ID. An identical approved request returns the existing receipt before stale-preview validation. The same ID with different contents is refused. For a new operation, revalidate the evidence and all previewed effects against the current snapshot before publication.

**Rationale** A successful commit advances the snapshot and makes the operation's original preview old. Orphaned generations cannot establish a committed receipt. Recompute the closure of declared dependencies so an added or changed dependent forces a fresh preview. If only unrelated records changed, apply against the current complete generation after verifying the approved effects still match.

**Alternatives considered** Checking only the target revision misses changes to evidence and dependent prose. Rejecting every intervening authority revision can cause repeated review for unrelated edits. Scanning all generation directories would mistake staged writes for committed decisions.

## Reviewed-summary evidence

**Decision** Verify campaign and session scope, a recorded review or GM attestation bound to the exact summary revision and selected citation, and the explicit outcome verdict. Evaluate the existing summary-native authority-source and custody checks for reuse at implementation.

**Rationale** A caller-supplied label cannot establish that a source was reviewed. Source validation can establish revision and location. The GM determines what happened and who did it. A4 is prep intent and cannot satisfy the played-outcome evidence contract. [Source selection precedent](../../pipelines/summary_native/authority_sources.py) · [Byte custody precedent](../../pipelines/summary_native/review/custody.py)

**Alternatives considered** A search for similar wording cannot establish reviewed custody or attribution. A reviewed prep note is still evidence of a different kind.

## Derived views and experiment

**Decision** Stage each complete output set against a committed generation revision. Expose stale or unavailable output when rendering fails or when a later generation supersedes it. Regenerate from committed authority with the original receipt. Use the #679 projection for the bounded A7 experiment.

**Rationale** A rendering failure should leave the GM's committed decision recoverable. A restarted renderer reads the approved passage bytes and derives one review item using its identity and changed ruling revisions.

**Alternatives considered** Including rendering in the authority transaction would unnecessarily block valid rulings on view failures. Timing only the write would omit the cost of preparing the question and delivering the result. Measure the bounded skill-facing adapter from question preparation to delivery using the #678 count categories. Distinguish prerecorded verdicts and live observations, and record timing and tokens only when observable.
