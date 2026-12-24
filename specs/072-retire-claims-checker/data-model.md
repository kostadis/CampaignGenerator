# Data Model: Retire Pairwise Claims Ontology Checker

**Feature**: `072-retire-claims-checker` | **Date**: 2026-12-24

## Retained & Updated Entities

### 1. Grounding Promotion Selection (`BundleSelection`)
- **Location**: `pipelines/summary_native/promotion/models.py`
- **Role**: Immutable description of the four grounding documents (`world_state`, `campaign_state`, `party`, `planning`), timeline, references, dependencies, config identity, review ID, and rule versions selected for promotion.
- **Change**: Unchanged core fields; no longer paired with a `SourceSelection` or `CheckReport` during preview or promotion.

### 2. Document Sign-Off Context (`signoff_context`)
- **Location**: Validated by `validate_signoff_context` (relocated from `claims/review.py` into `review/documents.py` / shared helper) and checked by `promotion/review_bindings.py`.
- **Active v2 shape (new sign-offs)**:
  - `support_digest`: 64-char lowercase SHA-256 of bundle support inputs
  - `authority_digest`: 64-char lowercase SHA-256 of active authority records
  - `authority_record_ids`: list of active authority record IDs
  - `audience_digest`: 64-char lowercase SHA-256 of target audience (`"gm"`)
  - `rule_digest`: 64-char lowercase SHA-256 of sorted rule versions
- **Read-only historical shapes (accepted on existing signed records, never newly produced)**:
  - Transitional shape (`analysis_digest`, `resolution_digest`, `support_digest`, `authority_digest`, `audience_digest`, `rules_digest`)
  - Retired claims-bound shape (`analysis_digest`, `resolution_digest`, `support_digest`, `audience`, `rule_versions`, `resolution_complete`, `source_corrections_applied`, `signoff_context_digest`, optional `coverage_limitations`)

### 3. Promotion Gates (`GateResult`)
- **Active gates evaluated on preview and promotion**:
  - `document-world_state`, `document-campaign_state`, `document-party`, `document-planning` (exact bytes, outline check, pointer check, custody)
  - `document-signoffs` (all four documents have current, exact-bytes GM `document_signoff` approvals matching current `support_digest`, `authority_digest`, `audience_digest`, `rule_digest`)
- **Removed gate**:
  - `claims` gate (`CLAIMS_INCOMPLETE`, `CLAIMS_BLOCKED`, etc.) is removed from preview and publish evaluation.

### 4. Promotion Receipt (`PromotionReceipt`) & Preview (`PromotionPreview`)
- **Active fields**: `bundle_digest`, `review_id`, `signoff_context_digest` (when present), document member hashes, destination paths, timestamps, actor.
- **Historical compatibility fields**: Existing persisted `receipt.json` files on disk may contain `claims_report_id`, `analysis_digest`, and `resolution_digest`. The reader MUST preserve deserialization compatibility for historical receipts (`Optional[...] = None`), while new promotions emit `None` (or omit them where optional).

### 5. Historical Review Items & Events (`ReviewItem`, `DecisionEvent`)
- **Historical read-only state**: Saved review directories in existing campaigns (`Hillsfar`, `ToEE`) contain past items with retired `proposed_action.action` values (`confirm_claim_mapping`, `resolve_claim_finding`, `dismiss_claim_finding`, `accept_claim_uncertainty`, `prepare_claim_source_correction`).
- **Invariant**: Reading review history (`read_review_state`, `history`, `promotion history`) MUST continue to load these records read-only without error and without mutating disk files. Creating *new* items or recording *new* decisions for these retired actions is no longer supported.

### 6. Retired On-Disk Artifacts (Untouched)
- `state/promotion/claims/` (selections, packets, imports, runs)
- `state/promotion/checks/` (`report.json`, `report.md`)
- **Invariant**: Left untouched on disk in existing workspaces. Never read, validated, or deleted by routine commands.

## Removed Entities (Deleted with `pipelines/summary_native/claims/`)
- `SourceEntry`, `SelectedChunk`, `ScopeResolution`, `SourceSelection`
- `ClaimPredicate`, `ClaimAnnotation`, `ChunkOutcome`, `CandidateRun`, `ExtractionRunBinding`
- `ClaimFinding`, `FindingResolution`, `CheckReport`, `ClaimDigestChain`
- `PacketChunk`, `SourcePacket`, `CandidateProposal`
