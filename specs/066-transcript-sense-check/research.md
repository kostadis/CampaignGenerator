# Research Decisions — Transcript sense check

## Recovering the three reference errors

**Decision** Use two deterministic candidate sources followed by one review queue. First, compare ordinary tokens and short phrases with campaign and rules vocabulary using phonetic agreement, bounded edit similarity, and local domain anchors. Second, compare nearby cue phrases that share distinctive wording but differ by one or two words. Rank cue-level signals by evidence and context specificity. Group multiple signals in one cue and use a stable cue-order tiebreaker. Do not use reference cue numbers or known wrong forms as detection rules.

**Rationale** The existing lowercase proper-name sweep ignores words shorter than six characters and uses a similarity floor that rejects `feed`/`feat` and `decks`/`Dex`. Both pairs share Double Metaphone keys. `jack` and `hack` share no such key. In the reference recording, cue 881 already says `feat`, cue 943 contains `infinite damage hack`, and cue 946 repeats `infinite` with different wording near a rules reference. A rules term such as `Dex` paired with a numeric-bonus phrase gives cue 892 local context even without an immediate repetition.

**Alternatives considered** Exact phonetic matching alone misses the third case. Reviewing every cue with a model would give the model the full conversation and defeat the review budget. A lookup table of the three wrong forms would pass one fixture without demonstrating generalization.

**Pilot result** A read-only heuristic probe preselected 23 of the 1,008 raw cues and included all three target cues without cue-specific rules. It used short phonetic matches with nearby rules evidence and repeated phrases within four cues. This demonstrates candidate feasibility. It does not measure model triage or held-out precision.

**Validation required** The reference scan is a delivery gate, not an established precision measurement. Measure actual ranking and review counts. In addition to the three-cue fixture, test unseen substitutions, ordinary word use, a valid repeated phrase with different meaning, and disfluency. Keep rules vocabulary small, independently curated, and separate from spelling replacements. Confirm the ownership and license of the existing phonetic helper before sharing or vendoring it. Avoid a runtime dependency on a sibling checkout.

## Transcript custody and approval

**Decision** Project the effective text from the raw VTT and existing correction record using the existing parser and renderer. Require an up-to-date cleaned VTT when the correction workflow declares one. Bind proposed changes to the raw source, observed record revision, cue timing, and full effective cue text. Review findings and decisions remain separate from the correction record.

**Rationale** The existing record permits one verified correction per cue. `was` binds the archived text and `now` is the complete corrected text. The renderer also applies entries marked unverified, so a provisional sense finding cannot be written there. Existing approved changes can carry through when their edited spans are disjoint. A conflict or previously unverified entry needs separate reconciliation.

**Alternatives considered** Running on a relabeled derivative could transfer speaker edits into the wrong stage. Writing the corrected VTT and record together adds a second durable write path and crash window. Record once, then use the existing idempotent regeneration command.

## Boundary, budget, and review

**Decision** Use the spell pass's existing time-boundary convention with a read-only adapter for a cue boundary if one becomes available. Select one explicit session. Restrict model assessment to preselected candidates and a small neighboring cue window, trim context at the effective play boundary, and persist disjoint counts and reasons for deferred work. Continue with the existing provider and model resolution.

**Rationale** A known boundary can skip pre-roll without renumbering cues or changing the version 1 correction schema. A stable ranked queue controls model spend and reviewer workload. Strict structured output prevents a model from inventing candidate IDs or recording decisions.

**Alternatives considered** Adding the #479 field to the correction schema here would combine independent migrations. Automatically inferring the play boundary would make a scope decision that the operator did not approve. Processing candidate-free sessions through a model adds no review value.

## Packaged phonetic and vocabulary inputs

**Decision** The packaged detector uses a small independently implemented consonant key for short ordinary-word candidates. It combines the key with local rules-language evidence or a nearby vocabulary phrase. The repeated-phrase path uses nearby transcript evidence. The detector accepts names and terms supplied by its caller, and it does not read files or import a separate checkout.

**Rationale** The spell-pass helper in mytools documents its derivation from Lawrence Philips' Double Metaphone algorithm through the Andrew Collins and oubiwann BSD port. The corresponding helper directory carries no separate retained license notice. The detector needs a much smaller comparison function, so this implementation uses original code and preserves the two repositories' independent packaging. Registry names and aliases can use CampaignGenerator's `campaignlib.registry.load_registry`. The spell-pass glossary scanner in mytools can serve as a reference for the existing table format. Discovery should consume canonical spellings only.

**Measured local replay** With optional glossary and registry vocabulary, the deterministic selector proposed six candidates in the raw 1,008-cue recording. Cues 946, 880, and 892 ranked first, fourth, and fifth with the expected readings. The candidate-stage test also exercises genuine ordinary-word use, disfluency, valid differences between repeated rules phrases, and two new candidate patterns. These measurements cover discovery. Model assessment and reviewed correction application have their own acceptance checks.
