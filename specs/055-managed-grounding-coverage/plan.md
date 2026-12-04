# Implementation Plan: Managed incremental grounding coverage

**Spec**: [spec.md](spec.md)

Add an optional managed target to the immutable delta plan. The managed preflight is a local-only CLI operation and automatically runs before proposals and review staging. Verify an explicit Git ref against SHA-256 source identities. Consider numbered files for diagnostics only and accept sources from the plan and the verified managed lineage.

Load explicitly supplied checked-note ranges using the existing summary-native manifests and note reader. Verify source identity and note compatibility, then run the same deterministic renderers used in full synth. Store the rebuilt artifacts beside the checked prose. Bind the generated artifacts and source identities into the delta's existing check, preview, review and promotion paths. Stage under a plan-scoped output root so the original checked ranges remain available.

Use the native publication transaction and existing sign-off and claims gates. The model proposal and consistency stages retain their current boundaries. No new external call or mutable live-document fallback is required.
