# Research: Planning Note Outcomes

## Reviewed plot order

**Decision** — Add optional `plot_order` to an active planning `OVERLAY` note. It contains two ratified thread IDs, `before` and `after`. The note uses the existing staged YAML and apply flow. Its approved scope and audience govern the pair. Display the pair in the reviewed selection preview.

**Rationale** — `NoteRecord` already binds status, source anchor, scope, audience, content digest, and approval. Explicit IDs let synthesis distinguish an eligible, ratified plot from a prose mention. A planning topic can own the order record, letting endpoint eligibility be checked at synthesis time. An applied source correction continues to use the existing `RULED` workflow for established history.

**Alternatives considered** — A separate order file would add approval and freshness state. Extracting an order from prose would delegate the decision to the model. Reinterpreting every existing claim key would make previously approved notes change behavior without further review.

## Stable output order

**Decision** — Start with `Attachment.open_threads`. Deduplicate valid directed pairs, keeping the contributing record references. Report invalid endpoints. Find cyclic groups and set aside their internal edges while retaining unaffected edges. Among plots currently eligible to be placed, choose the one with the earliest rank in the existing recency order. Give the resulting sequence to both the planning prompt and final Active Plots assembly.

**Rationale** — `_active_plots_job` and `active_plots_md` currently read the same baseline independently. A single resolved sequence avoids divergence and supplies a deterministic baseline when constraints are absent. The existing generic authority conflict gate still applies to incompatible fact claims. Plot-order edges have their own review-and-fallback rule.

**Alternatives considered** — Letting the model reorder headings would produce variable output. Discarding every constraint after a cycle would suppress unrelated approved instructions. Changing the shared attachment directly would also change Campaign State.

## Prospective and unresolved material

**Decision** — Build a labeled block under the existing DM Notes heading from audience-authorized, effective `OPEN`, `PREP` and `OVERLAY` anchor sections. Use the existing authority precedence for notes and the current run record for displaced inputs. Add plot-order provenance to Active Plots. Keep prospective sections out of jobs that describe played history.

**Rationale** — `_planning_authority_prompt` currently appends selected notes late to every model job, while the system prompt asks for played evidence. A code-assembled block is still visible with no active plot or omitted prose, and preserves the current top-level outline.

**Alternatives considered** — Stronger prompt wording would still allow omissions or promotion into history. A new top-level heading would affect outline consumers and require additional compatibility work.

## Trusted prep date

**Decision** — Use the numerically latest actual chapter in the validated corpus range. Compare the reviewed chapter reference to that chapter. Compare a strict ISO calendar date to the one explicit authored `Date:` header on that chapter. Support an optional `planning_chapter` alongside the existing `planning_date` when both are authored. Report missing, ambiguous, invalid, or conflicting comparisons as needing review.

**Rationale** — The Summary Native parser and corpus already recognize the summary header. A requested range end can differ from the latest materialized chapter. Equal dates remain possible already-played cases. Treat duplicate headers and values in fences or body text as unavailable for this comparison.

**Alternatives considered** — File timestamps, filename hints, and a previous chapter's date are insufficient evidence about the latest included session. Automatic event matching would be a separate judgment about what actually played.

## Visibility and freshness

**Decision** — Emit audience-safe, flushed preflight messages through the existing CLI stream, then store the same diagnostics in run provenance. Keep the existing authority manifest plus corpus and thread-registry dependencies. Bind populated metadata through the canonical record digest. Materialize restricted reports only from the authorized note and support snapshot.

**Rationale** — The current route forwards subprocess output to the Summary Native RunPanel. The current run record already tracks authority digests and the corpus version. The selected-record path needs explicit coverage for mixed-audience files so raw requested record IDs, order effects, and suppressed warnings never pass into a restricted run.

**Alternatives considered** — A separate browser comparison or warnings endpoint would duplicate input resolution. A new readiness gate would add a review step beyond the existing approval workflow.
