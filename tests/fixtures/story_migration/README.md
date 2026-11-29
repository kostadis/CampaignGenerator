# Selected Ch. 62 migration inputs

Each snapshot directory is a disposable campaign source. `selection-before.yaml` selects the starting snapshot and `selection-accepted.yaml` selects the accepted snapshot. Each path is relative to its snapshot directory. The selections declare which heist views depend on the ruling. Provenance includes the native source locator and pinned revision.

The historical Markdown contains exact excerpts from campaigns revisions `af65f0324` and `3d52b32ee`. Before the prep A7 entry existed, the old deadline was recorded in the Soulcoin Ledger beat. The fixture stages that line in `before/prep.md` to give the explicit `heist-window` mapping a consistent local path. The accepted counterpart contains the actual A7 entry. The same old line also appears as the independently selected Ledger view at its own local locator. See the [replay source inventory](../hillsfar_prep_replay/sources.md).

The approved Markdown passage is synthetic, since the historical preparation stopped before approved dialogue. Its approval is bound to the exact fixture bytes and the retreat ruling. The accepted snapshot declares the same passage and approval reference with the updated ruling, so the rebuild can preserve its bytes and surface a new review. The single-row YAML cases are illustrative inputs for clocks, calendar spans, knowledge, evidence, outcomes and verdicts. They are labeled synthetic.

`selection-review.yaml` adds three inputs to the starting selection. It selects two competing deadlines with one ambiguous prefix, an unsupported calendar span, and a whole prose passage without an approval. Use this manifest to check review and unsupported dispositions. Actual GM dispositions bind to the generated preview and evidence hashes. This fixture supplies no live campaign approval.

Compare rebuilt results with the independent [#678 replay fixture](../hillsfar_prep_replay/README.md). The import inputs do not use replay edit recipes.
