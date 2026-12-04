# Research decisions

### Where to check a grounding note

`notes.check_chunk` already enforces the six-section grammar, citations, quotes and typed rows. `extract._read_cached` and fresh extraction both call it. A chunk-wide quote match can succeed in the wrong scene. Resolve each support excerpt with `notes.target_text` on the admitted chapter object and its exact cited target. Use the neighboring source clause within that target to establish speaker, referent or qualification. Cross-target assertions may combine explicitly cited pieces.

### What counts as support

Have the extractor propose a clean bullet and target-bound excerpts. The checker independently compares each material assertion with the source clauses. Start with witnessed action and recipient, attributed speech or belief, identity and relation, counted subject, and the status/location/disposition fields of structured rows. Permit controlled equivalents, active/passive inversions that preserve roles, unambiguous local pronouns and established aliases within the permitted view. Require equivalent negation, uncertainty and reported-versus-witnessed scope. Prefer a source-like paraphrase if the relation would otherwise be unclear. An unrecognized material relation stays out of checked inputs and is visible for GM review. Even a verbatim substring may need the enclosing clause to reveal “posing as” or “the SEER reports.”

A keyword-presence test admits both swapped actors when both names occur. A second generative judge introduces another precision decision and another model call. The separate `claims/check.py` workflow checks structured annotations under its own review contract. It cannot certify arbitrary free prose. Reuse applicable number, name and evidence utilities without creating a second claims ledger. Before expanding matching rules, inspect rejected faithful controls and measure retention against existing checked fixtures. Avoid campaign-specific names in production rules.

### Where the dossier behavior already exists

`noise.analyse_numbers` handles ordinals, citation syntax and idioms. Its evidence token comparison can find the right number attached to the wrong object. Full `npc_verify.verify_scoped` collects number findings for the review adapter, while its CLI advisory accounting is separate. The review adapter also compares similar same-citation sentences. Extend the shared analysis to bind the number to the counted referent and compare the same event with a checked History bullet. Compare actor, action and affected participant where both clauses establish them. Group multiple reasons for the same discrepancy at one sentence. Existing status wording and quotation checks retain their own meanings. Repeating a count anywhere in a scene or finding two sentences with different participants is insufficient evidence of a contradiction.

### Where to fix repeated individuals

Give dossier drafting the continuity rule at reduction, where notes across chapters become Identity and Last Observed State. Preserve uncertainty about whether two mentions refer to the same person. An explicit distinct individual or authoritative correction can establish a larger count. Editing the experimental Manshoon dossier alone would leave other generated dossiers vulnerable.

### Re-extraction and recovery

Bind the new producer grammar and checker revision into cache and resume identity. Old checked notes remain readable. A request for modern evidence must re-extract any legacy raw chunk needed for that request. Use existing incomplete-run, retry and scoped publication behavior for truncated or unusable output. A missing attachment on an otherwise valid individual note is a content finding. A backend failure or unusable response is a run failure. Neither should fabricate a successful empty refresh.
