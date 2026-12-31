# Data Model: Epistemic Chapter Summary Extraction (`074-epistemic-chapter-extract`)

## Additional On-Disk Layout (`<campaign-dir>/docs/epistemic/`)

```text
<campaign-dir>/docs/epistemic/
├── chapters/
│   └── ch020.json                        # Unlocked candidate written by `extract` (locked later by `approve`)
└── runs/
    └── ch020-<timestamp>-<run_id>/
        ├── system_prompt.txt             # Exact system prompt sent (or dumped by --dump-only)
        ├── user_prompt.txt               # Exact user prompt (pre-chapter state + vocab + summary)
        ├── raw_response.txt              # Verbatim raw LLM output (absent when --dump-only)
        └── run.json                      # Provenance metadata (chapter, summary_path, summary_sha256, backend, model, status)
```

Note: `docs/epistemic/runs/` is outside `docs/epistemic/lean/` and not listed in `locks.json`, so diagnostic and `--dump-only` runs never interfere with `epistemic check`. Every path under `docs/epistemic/runs/` is validated via `safe_campaign_path` against symlinks.

---

## 1. Extended `ProposedSecret` Schema in `docs/epistemic/chapters/chNNN.json`

Slice 1's `ChapterRecord` already stores `proposed_secrets: tuple[dict[str, Any], ...]`. Slice 2 standardizes and validates each advisory entry emitted by `extract`:

```json
{
  "version": 1,
  "chapter": 21,
  "events": [],
  "proposed_secrets": [
    {
      "suggested_id": "falcon_scavenged_iymrith_hoard",
      "summary": "Falcon did not slay Iymrith; he scavenged coins and a lightning ring from her already-plundered hoard.",
      "scene": "021.02",
      "allow_direct_discovery": false,
      "initial_knowers": ["Falcon the Hunter"],
      "rationale": "Falcon confesses this secret to the party at breakfast and asks them to keep it secret."
    }
  ]
}
```

### Validation Rules for `proposed_secrets` Entries
- `suggested_id`: snake_case ASCII (`^[a-z][a-z0-9_]*$`), MUST NOT duplicate an already-tracked secret ID in `vocab.json` (if the model proposes an already-tracked secret, `extract` strips or flags it rather than duplicating).
- `summary`: non-empty string (no NUL or lone surrogates).
- `scene`: non-empty verbatim scene citation string.
- `allow_direct_discovery`: boolean.
- `initial_knowers`: list of strings (advisory; actor names in `vocab.json` are normalized to canonical names where resolvable, or kept with an `(unregistered)` note if a brand-new NPC was also introduced).
- `rationale`: optional non-empty string explaining why the secret matters.
- Backward compatibility with Slice 1: `transpile.py` continues to accept `proposed_secrets: []` or existing dict entries when `approve` runs, ignoring `proposed_secrets` during Lean transpilation so advisory suggestions never enter `Schema.lean` or `ChNNN.lean` automatically.

---

## 2. Pre-Chapter Verified State Payload (`PreChapterState`)

Evaluated via Lean `#eval` over locked chapters `< N`:

```json
{
  "through_chapter": 19,
  "approved_prior_chapters": [16, 17, 19],
  "dead_actors": ["Borg the Hammer", "Locutus"],
  "secret_knowers": {
    "kaella_is_carver_spymaster": ["Borg the Hammer", "Sister Kaella", "Skippy", "Soma", "The Carver", "Valphine", "Vukradin", "Brewbarry"]
  },
  "deceptions": [
    {
      "listener": "Adabra Gwynn",
      "secret": "treant_was_felled",
      "speaker": "Soma",
      "chapter": 16,
      "scene": "016.02",
      "claim": "In stable condition. Holding steady."
    }
  ]
}
```

---

## 3. Extraction Run Record (`docs/epistemic/runs/<run_dir>/run.json`)

```json
{
  "version": 1,
  "run_id": "ch020-20261231T050000Z-a1b2c3d4",
  "chapter": 20,
  "summary_path": "docs/summaries/020-session-blood-money-clean-gold-and-fine-wine.md",
  "summary_sha256": "<64-hex>",
  "backend": "dgx",
  "model": "qwen4-35b-a3b-basalt",
  "dump_only": false,
  "status": "clean",
  "events_count": 7,
  "violations_count": 0,
  "proposed_secrets_count": 1
}
```
