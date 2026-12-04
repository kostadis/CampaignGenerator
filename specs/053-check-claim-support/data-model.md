# Data model

| Record | Fields and invariants |
| --- | --- |
| Candidate note | Existing kind, text, citations and typed fields. Each material assertion in the bullet or populated row has one or more proposed support references. The checker also examines the full note for uncovered assertions. |
| Support reference | Assertion or field, one of the note’s chapter/target pairs, exact excerpt from that target. Resolve within the run’s authorized source snapshot. Disambiguate repeated wording by surrounding context or a source position. |
| Checked note | Existing stable ID, text and fields plus validated support references. Keep support metadata outside the text used for IDs, dialogue checking and synthesis. |
| Drop | Existing chunk, kind, note text and stable reason. For an unsupported assertion include the affected field/clause, citation and short explanation. Any displayed source excerpt must be authorized. |
| Extraction provenance | Contract revision bound to run, cache and checked artifacts. Absence means legacy provenance. Reading an old artifact does not update that provenance. |
| Dossier comparison | Section, sentence location, target(s), counted referent or event roles, supporting excerpt, and checked bullet when applicable. Respect existing manual-source and quote precedence. |
| Advisory | Dossier sentence, concrete discrepancy, evidence and review category. Stable identity for equivalent evidence in a run. A second affected sentence gets its own finding. |

**Lifecycle.** An extracted candidate becomes checked only after structural and source-support validation. Unsupported content becomes a drop. Operational errors follow the chunk failure/retry path. Regeneration publishes new checked results through the existing run boundary. A dossier remains a draft through verification. A meaning advisory can be corrected or reviewed for publication. Existing blocking findings still determine a failing verdict. Reverification recomputes findings affected by edits to the draft or its evidence.
