# Data Model: Epistemic Prep Queries (`075`)

## 1. Error Code Addition (`pipelines/summary_native/epistemic/errors.py`)

- `EPISTEMIC_UNAPPROVED_CHAPTERS = "EPISTEMIC_UNAPPROVED_CHAPTERS"` (default exit code: `EXIT_VIOLATION = 1`): raised when `epistemic query` is invoked without `--allow-unapproved` while one or more unapproved `docs/epistemic/chapters/ch*.json` candidate files (or unexpected files under `docs/epistemic/chapters/`) exist on disk.

---

## 2. Typed Query Models (`pipelines/summary_native/epistemic/models.py`)

### `KnowEntry` (frozen dataclass)
Structured provenance for one `(actor, secret)` knowledge record evaluated by Lean 4:
- `actor: str` — canonical actor name
- `secret: str` — tracked secret ID
- `chapter: int` — `0` for `initial`, otherwise positive chapter integer
- `scene: str` — `"initial"` or verbatim scene citation
- `via_kind: str` — `"initial" | "direct" | "revealedBy" | "speakWithDead"`
- `via_actor: str | None` — canonical speaker (for `revealedBy`) or corpse (for `speakWithDead`), else `None`
- `actor_dead: bool` — `True` when `actor` is in `dead_actors`

Helper `format_provenance() -> str`:
- `initial` -> `"initial"`
- `direct` -> `"ch020 020.02, direct discovery"`
- `revealedBy` -> `"ch020 020.01, revealed by Valphine"`
- `speakWithDead` -> `"ch021 021.04, speakWithDead on Glasstaff"`

### `ClassifiedDeception` (frozen dataclass)
- `listener: str` — canonical listener actor name
- `listener_dead: bool`
- `secret: str` — tracked secret ID
- `speaker: str` — canonical speaker actor name
- `chapter: int`
- `scene: str`
- `claim: str` — verbatim cover story
- `status: str` — `"active"` (listener does NOT know `secret`) or `"superseded"` (listener also knows `secret`)

### `EvaluatedLedgerState` (frozen dataclass)
Complete deterministic Lean 4 evaluation output used by all four query modes:
- `verified: bool` — `True` only when `--allow-unapproved` is `False` and full lock + `lake build` proof check passed
- `allow_unapproved: bool`
- `approved_chapters: tuple[int, ...]`
- `evaluated_chapters: tuple[int, ...]`
- `unapproved_chapters: tuple[int, ...]`
- `drift_warnings: tuple[str, ...]`
- `violations: tuple[ViolationReport, ...]`
- `dead_actors: tuple[str, ...]`
- `knows: tuple[KnowEntry, ...]`
- `deceptions: tuple[ClassifiedDeception, ...]`

### `FactionSecretRollup` (frozen dataclass)
Aggregates one faction's epistemic position on one secret:
- `faction: str` — canonical faction name
- `secret: str` — tracked secret ID
- `total_members: int`
- `knowers: tuple[KnowEntry, ...]` — faction members who know `secret`
- `actively_deceived: tuple[ClassifiedDeception, ...]` — active cover-story records whose `listener` is a member of `faction`
- `superseded_deceived: tuple[ClassifiedDeception, ...]`
- `unaware_members: tuple[str, ...]` — faction members who do not know `secret`
- `asymmetric: bool` — `(0 < len(knowers) < total_members) or len(actively_deceived) > 0`
- `cell_status: str` — `"empty" | "all" | "asymmetric" | "deceived_only" | "none"`

### `QueryResult` (frozen dataclass)
Top-level return envelope from `query_epistemic_ledger(...)`:
- `mode: str` — `"secret" | "actor" | "faction" | "matrix"`
- `target: str | None` — canonical secret ID, actor name, faction name, or `None` for `matrix`
- `verified: bool`
- `allow_unapproved: bool`
- `approved_chapters: tuple[int, ...]`
- `evaluated_chapters: tuple[int, ...]`
- `unapproved_chapters: tuple[int, ...]`
- `drift_warnings: tuple[str, ...]`
- `violations: tuple[ViolationReport, ...]`
- `payload: dict[str, Any]` — mode-specific structured dictionary (`to_dict()` merges envelope metadata + `payload`)
