"""Shared grounding-doc configuration models and I/O for ``<config>/grounding.yaml``.

Phase 6 of ``docs/config/grounding-isolation.md``. Mirrors
``server/ensemble_config_shared.py``: grouped, **strict** (``extra="forbid"``)
pydantic models plus the YAML load/save pair, used by both the service layer
and the one-shot migration CLI.

**Why one document for four pages.** ``campaign_state``, ``distill``, ``party``
and ``planning`` are not four services — they are one pipeline (extract → human
review → synthesize) run four times over four inputs, through one router
(``server/routers/grounding.py``), with a near-identical parameter block each
time. Four services would mean four schemas and four migration CLIs
maintaining the same shape. One document, one service, one shared base model.

Four things this schema fixes, all code-verified in the design doc:

* **``ui.campaign_state`` and ``ui.distill`` were write-never.** Both Vue pages
  read six keys on mount; neither ever called ``updateSection``. Every value
  the GM typed was lost on reload, recoverable only by hand-editing
  ``ui_state.yaml``.
* **``ui.party`` and ``ui.planning`` persisted 2 of 9 and 2 of 12 fields.** The
  rest were dead reads against keys nothing wrote — what an unmodelled
  ``extra="allow"`` section buys you.
* **The routes read no config at all.** Every default is a literal in a route
  signature (``chunk_size: int = 60000``, five times), with a *different*
  default for ``split_chapters`` in Python (``""``) than in all four Vue pages
  (``'# Chapter'``). Phase 8 points the routes here.
* **``summaries`` was filed as a service.** ``ui.grounding`` holds one
  campaign-wide input pointer that all four runs consume. It moves to this
  document's root, where an empty per-doc ``input`` inherits it — the
  precedence the Vue pages currently hand-code as
  ``r.input || g.summaries || v.summaries``.

Paths are stored **relative to the campaign root** and are not resolved here —
the CLI engines run with ``cwd == campaign_dir``, and this matches the base
Phase 2 established for ``party.yaml``/``planning.yaml``.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

import yaml
from campaignlib.selection import Backend, ClaudeCodeEffort, ModelSelection
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from campaignlib.util import atomic_write_text
from pipelines.summary_native.schema import (
    DEFAULT_CHUNK_CHARS,
    DEFAULT_DRAFT_BACKEND,
    DEFAULT_DRAFT_MODEL,
    DEFAULT_DUP_THRESHOLD,
    DISTILLED_DIR,
    DEFAULT_OUT_ROOT,
    DEFAULT_PARTY_BUDGETS,
    DEFAULT_PLANNING_BUDGETS,
    DEFAULT_PROSE_BACKEND,
    DEFAULT_PROSE_EFFORT,
    DEFAULT_PROSE_MODEL,
    DEFAULT_SYNTH_MAX_TOKENS,
    DEFAULT_RECENT_CHAPTERS,
    DEFAULT_RECURRING_MIN,
    DEFAULT_WORLD_BUDGETS,
)
from server.platform_config_shared import OptStr

GROUNDING_CONFIG_FILENAME = "grounding.yaml"

#: Shipped default for the chunk-splitting heading prefix. The Python routes
#: defaulted to "" while all four Vue pages defaulted to '# Chapter'; the Vue
#: value is the one that has actually been in use, so it is the declared one.
DEFAULT_SPLIT_CHAPTERS = "# Chapter"

#: Shipped default chunk size, previously a literal in five route signatures.
DEFAULT_CHUNK_SIZE = 60000


class GroundingRun(BaseModel):
    """Knobs shared by all four grounding-doc runs.

    ``input`` empty means *inherit the root ``summaries`` pointer* — it is not
    a silent "no input". A run with neither an explicit ``input`` nor a root
    ``summaries`` has nothing to extract from and the route refuses it, per the
    "no silent all" precedent ``ensemble.yaml``'s ``chapters_selected`` set.
    """

    model_config = ConfigDict(extra="forbid")

    input: OptStr = None
    output: OptStr = None
    extract_dir: OptStr = None
    split_chapters: str = DEFAULT_SPLIT_CHAPTERS
    chunk_size: int = DEFAULT_CHUNK_SIZE
    context: list[str] = Field(default_factory=list)
    no_log: bool = False


class CampaignStateRun(GroundingRun):
    """campaign_state.md — completed vs currently-true state.

    ``track_files`` + ``track_items`` replace three separate UI fields:
    ``track_file`` (singular), ``track_files_extra`` (a newline textarea) and
    ``track`` (inline items). The CLI has always taken ``--track-file`` as
    ``action="append"`` (``campaign_state.py:158``), so the singular/plural
    split existed only in the UI.
    """

    track_files: list[str] = Field(default_factory=list)
    track_items: list[str] = Field(default_factory=list)


class DistillRun(GroundingRun):
    """world_state.md — living canon by NPC / faction / location / thread."""


class PartyRun(GroundingRun):
    """party.md. ``mode='config'`` reads the roster from ``party.yaml``
    (``PartyConfigService``); ``'flat'`` is the legacy per-file-list form.

    ``config_path`` points at the roster document rather than embedding it:
    ``party.yaml`` is hand-authored campaign content with a CLI consumer and
    git-meaningful diffs, while everything else here is machine-written state
    that churns on every UI edit (D1).
    """

    mode: Literal["config", "flat"] = "config"
    config_path: OptStr = None
    characters: list[str] = Field(default_factory=list)
    backstory: list[str] = Field(default_factory=list)
    arc_scores: list[str] = Field(default_factory=list)


class DossierBuild(BaseModel):
    """planning --build-dossiers: the per-NPC dossier seeding sub-run.

    A nested group rather than ``build_``-prefixed siblings, because it is a
    genuinely separate invocation of the CLI with its own inputs — the flat
    prefix was how it rode along on an unmodelled section.
    """

    model_config = ConfigDict(extra="forbid")

    summaries: OptStr = None
    dossier_dir: str = f"{DISTILLED_DIR}/"
    extract_dir: OptStr = None
    split_chapters: str = DEFAULT_SPLIT_CHAPTERS
    since: int = 0


class PlanningRun(GroundingRun):
    """planning.md — forward-looking NPC/faction dossiers.

    ``synth_mode`` rather than ``mode``: the page's ``mode`` toggle chooses
    between *synthesize* and *build-dossiers*, which is a choice of which
    command to run, not a config value. Only the input-shape choice is stored.
    """

    synth_mode: Literal["config", "flat"] = "config"
    config_path: OptStr = None
    npc: list[str] = Field(default_factory=list)
    arc_scores: list[str] = Field(default_factory=list)
    dossiers: DossierBuild = Field(default_factory=DossierBuild)


class ExtractBlock(BaseModel):
    """``summary_native.extract`` (spec 033): the map step that writes the checked notes.

    Strict. Endpoints are machine wiring, not campaign state, so there is no ``endpoints`` key
    (research R6); they come from ``--endpoints`` / ``DGX_ENDPOINT`` / the wiring.
    """

    model_config = ConfigDict(extra="forbid")

    backend: Backend = DEFAULT_DRAFT_BACKEND  # type: ignore[assignment]
    model: str = DEFAULT_DRAFT_MODEL
    chunk_chars: int = Field(default=DEFAULT_CHUNK_CHARS, ge=1)

    @field_validator("model")
    @classmethod
    def _model_not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("model must not be blank")
        return v.strip()


class ProseBlock(BaseModel):
    """``summary_native.prose`` (spec 033): the per-section prose calls in ``synth``.

    Strict. ``budgets`` names world_state's prose sections (a typo refuses rather than being
    silently ignored). ``fallback_npc_lines`` is deliberately NOT a key: it is per run only
    and never persisted (GM ruling 2026-10-07).
    """

    model_config = ConfigDict(extra="forbid")

    backend: Backend = DEFAULT_PROSE_BACKEND  # type: ignore[assignment]
    model: str = DEFAULT_PROSE_MODEL
    effort: ClaudeCodeEffort = DEFAULT_PROSE_EFFORT  # type: ignore[assignment]
    budgets: dict[str, int] = Field(default_factory=lambda: dict(DEFAULT_WORLD_BUDGETS))
    #: party's and planning's section budgets (spec 034). Same rules as ``budgets``; ``Characters``
    #: in ``party_budgets`` is words per character.
    party_budgets: dict[str, int] = Field(default_factory=lambda: dict(DEFAULT_PARTY_BUDGETS))
    planning_budgets: dict[str, int] = Field(default_factory=lambda: dict(DEFAULT_PLANNING_BUDGETS))

    @field_validator("model")
    @classmethod
    def _model_not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("model must not be blank")
        return v.strip()

    @staticmethod
    def _check_budgets(v: dict[str, int], known: dict[str, int], doc: str) -> dict[str, int]:
        unknown = sorted(set(v) - set(known))
        if unknown:
            raise ValueError(f"unknown {doc} section(s) {unknown}; known: {sorted(known)}")
        bad = sorted(k for k, n in v.items() if n < 1)
        if bad:
            raise ValueError(f"budget for {bad} must be at least 1 word")
        return v

    @field_validator("budgets")
    @classmethod
    def _budgets_known_and_positive(cls, v: dict[str, int]) -> dict[str, int]:
        return cls._check_budgets(v, DEFAULT_WORLD_BUDGETS, "world_state")

    @field_validator("party_budgets")
    @classmethod
    def _party_budgets_known_and_positive(cls, v: dict[str, int]) -> dict[str, int]:
        return cls._check_budgets(v, DEFAULT_PARTY_BUDGETS, "party")

    @field_validator("planning_budgets")
    @classmethod
    def _planning_budgets_known_and_positive(cls, v: dict[str, int]) -> dict[str, int]:
        return cls._check_budgets(v, DEFAULT_PLANNING_BUDGETS, "planning")


class SummaryNativeRun(BaseModel):
    """The summary_native pipeline (feature 031): grounding-doc drafts built
    straight from reviewed session summaries.

    A pipeline, not a fifth promotable doc, so it is deliberately absent from
    ``GROUNDING_DOCS``. Every default is imported from
    ``pipelines/summary_native/schema.py`` — the one place they are declared
    (Principle XII); re-spelling a literal here is how two copies drift.

    ``range_since``/``range_until`` are ``None`` by design: the UI refuses to
    run without an explicit range (no silent "all", FR-005f). ``--audit`` is
    not stored here — it defaults to ``campaign_state.track_files``. The two
    paths ``canon_file`` and
    ``registry`` are ``None`` by design, and ``None`` means "derive it"
    (``<out_root>/canon.yaml``; auto-discover the entity registry from the
    campaign root). The derivation lives once, in
    ``pipelines/summary_native/resolve.py``. Precedence everywhere is
    command-line flag > this file > derived default. There is no per-run UI
    control for either (GM ruling): this file is where they change, and the
    routes never pass ``--canon``/``--registry``/``--out-root`` because the CLI
    reads this group itself. A relative value resolves against the campaign
    root (``~`` expanded); ``registry`` may be a file or a campaign directory.
    """

    model_config = ConfigDict(extra="forbid")

    summaries_dir: OptStr = None
    out_root: str = DEFAULT_OUT_ROOT
    canon_file: OptStr = None
    registry: OptStr = None
    range_since: int | None = None
    range_until: int | None = None
    recent_chapters: int = DEFAULT_RECENT_CHAPTERS
    recurring_min: int = DEFAULT_RECURRING_MIN
    max_tokens: int = Field(default=DEFAULT_SYNTH_MAX_TOKENS, gt=0, strict=True)
    dup_threshold: float = DEFAULT_DUP_THRESHOLD
    extract: ExtractBlock = Field(default_factory=ExtractBlock)
    prose: ProseBlock = Field(default_factory=ProseBlock)

    @model_validator(mode="before")
    @classmethod
    def _parts_is_retired(cls, data: Any) -> Any:
        """``parts`` split one-shot documents into N calls; every document is now built one call per section
        (spec 034). A stale key is refused naming the fix, not silently dropped."""
        if isinstance(data, dict) and "parts" in data:
            raise ValueError(
                "summary_native.parts is retired (every document is built one call per section from the "
                "checked notes): delete the `parts:` line from grounding.yaml")
        return data


class GroundingConfig(BaseModel):
    """Root model — the ``<config>/grounding.yaml`` shape."""

    model_config = ConfigDict(extra="forbid")

    #: The canonical timeline every grounding run reads by default. Lives at
    #: the root because all four consume it (D2); a per-doc ``input`` overrides
    #: it. SessionConfig.vue writes it here instead of ``ui.grounding``.
    summaries: OptStr = None

    #: Feature 003 — this service's own model/backend override. Empty means
    #: "defer to the platform selection", which is the default and the common
    #: case. Set it to run this document's generation on a different model or
    #: backend from the rest of the app, affecting only this service's runs.
    selection: ModelSelection = Field(default_factory=ModelSelection)

    campaign_state: CampaignStateRun = Field(default_factory=CampaignStateRun)
    distill: DistillRun = Field(default_factory=DistillRun)
    party: PartyRun = Field(default_factory=PartyRun)
    planning: PlanningRun = Field(default_factory=PlanningRun)
    summary_native: SummaryNativeRun = Field(default_factory=SummaryNativeRun)

    def input_for(self, doc: str) -> str | None:
        """The effective input for ``doc``: its own ``input``, else the shared
        ``summaries``. Returns None when neither is set — the caller refuses to
        run rather than guessing (no silent "all").
        """
        run = getattr(self, doc, None)
        if run is None:
            raise KeyError(f"unknown grounding doc {doc!r}")
        return (run.input or "").strip() or (self.summaries or "").strip() or None


#: The four promotable grounding docs, in the order the UI presents them.
GROUNDING_DOCS: tuple[str, ...] = ("campaign_state", "distill", "party", "planning")


def load_grounding_config(path: Path) -> GroundingConfig:
    """Load ``grounding.yaml``.

    A missing file, or one parsing to an empty/null document, returns the
    all-defaults config rather than raising — an all-defaults grounding config
    is a legitimate state (a campaign that has never opened these pages), and
    the "emptied file reads back as 400" bug ``planning-isolation.md`` fixed
    twice is not worth re-introducing. Malformed YAML raises ``ValueError``.
    """
    if not path.exists():
        return GroundingConfig()
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ValueError(f"invalid YAML in {path}: {exc}") from exc
    if not raw:
        return GroundingConfig()
    return GroundingConfig.model_validate(raw)


def save_grounding_config(path: Path, cfg: GroundingConfig) -> None:
    """Write ``cfg`` to ``path`` atomically, creating parent dirs as needed."""
    data: dict[str, Any] = cfg.model_dump(mode="json")
    atomic_write_text(
        path,
        yaml.safe_dump(
            data, default_flow_style=False, sort_keys=False, allow_unicode=True
        ),
    )
