# Research

## R1 — Admit identity evidence by provenance

**Decision.** Keep groupings backed by current reviewed identity inputs, including dedup state, alias decisions and applicable dossier frontmatter. Skip the untyped ensemble map as a grouping and presence source. Continue excluding the registry's own generated projection from independent comparison.

**Rationale.** The latest check already excludes the projection and skips ensemble aliases in Summary Native mode. Its ensemble path still adds every map term to both grouping and presence accounting. Filtering individual glossary matches would leave unknown or historical garbles behind and would let accidental absence from a glossary stand in for identity evidence.

**Alternatives considered.** Renaming the ensemble file breaks existing consumers and leaves old copies ambiguous. Adding a garble type to registry aliases extends the identity schema and changes downstream consumers outside #216.

## R2 — Protect the projection destination

**Decision.** Keep the existing projection path and JSON shape. Preflight the existing file before writing either projection output. Detect affirmative evidence of transcription content, including canonical-to-garble pairs established in the glossary and absent from the registry's identity projection. Preserve the file and report the evidence when there is a conflict. An unreadable or invalid destination also receives a refusal.

**Rationale.** External consumers read the raw projection. A mere difference from the current registry can represent a normal stale projection. The existing glossary parser provides recorded wrong-to-right pairs. If producers include comparable formatting and normalization differences, handle them consistently with existing name normalization. A missing glossary supplies no positive evidence.

**Alternatives considered.** Comparing hashes against the current projection would reject ordinary updates. A new envelope or sidecar would require migrating old projections. The design guards known collisions without claiming to infer every legacy file's origin.

## R3 — Keep decisions on the existing surfaces

**Decision.** Attach skipped-source notices to the central collector as an additive field. Render them in the text report and ensemble panel. The check and project MCP tools retain their current delegation to the CLI handlers.

**Rationale.** The ensemble status endpoint already forwards findings from the collector. Sharing the result keeps names, source explanations, and failure semantics aligned.
