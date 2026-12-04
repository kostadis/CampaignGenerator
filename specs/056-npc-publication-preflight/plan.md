# Implementation plan

Use the delta publication service's destination/source checks and deterministic
composition rules in one read-only preflight shared with preview and publication.
Reuse the sparse mechanical verifier on the exact draft, alongside comparison
against the composition expected from the draft and authored bytes. Bind a
per-member digest of the destination, target and required sources in native
review so carry follows unchanged review identities. Have handoff recompose from
the repaired draft before capturing it. Preserve original quote lines while
grouping them with their attributes; use the existing quote parser in verification
to detect orphaned attributes.

The design keeps existing review authority and does not call a model. Reusing
the shared gates ensures preview and publication evaluate the same source data.
