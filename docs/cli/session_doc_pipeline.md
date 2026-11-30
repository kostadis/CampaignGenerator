# Post-session narration pipeline

(`sd_consistency` + `sd_plan` + `sd_narrate` — the Phase-5 split of the old `session_doc.py` monolith, now living in `session_doc/`.)

Generates per-scene first-person narration from a session recap, the human-verified `scene_extractions/` directory (Stage 2 output), per-character voice files, and optional style examples. Writes one file per scene; `assemble` (Stage 4) combines them.

## Where it sits in the post-session flow

```
gm-assist.md (structure, human-authored)
    │
    ▼  Stage 1 — enhance_summary
session-summary.md  ◄── sd_verify_quotes ──► quote_report.md
    │                   HUMAN REVIEW (edit freely)
    ▼  Stage 2 — scene_extract --summary
scene_extractions/NN_<slug>.md  ◄── sd_verify_quotes ──► quote_report.md
    │                               HUMAN REVIEW
    ▼  Stage 3 — sd_consistency + sd_plan + sd_narrate  ← these scripts
narration/session_doc_scene_NN_<slug>.md  ◄── HUMAN REVIEW
    │
    ▼  Stage 4 — assemble
session_doc.md
```

The "LLM extracts → human reviews and imposes structure → LLM renders inside that structure" rule (`~/.claude/CLAUDE.md`) drives the boundaries: each stage is the LLM doing one thing the human can verify before the next call inherits its output. Per-scene narration files mean a single bad voice take only requires re-running that scene.

## Review character pronouns in the recap

Declare each PC's pronouns in `config/party.yaml` alongside the name and sheet, for example `pronouns: he/him`. The Party editor can save this field. For a recap drafted outside the pipeline, run `summary_pronouns --prompt <recap-path>` to get the constraints for the drafting prompt. Run `summary_pronouns <recap-path>` on the draft before publishing it, including recaps named `session_YYYY_MM_DD_<title>.md`. Both commands find the campaign roster above the recap path or accept an explicit `--party-config`.

`enhance_summary` applies the same constraints and flags possible mismatches in its input and output. `check_consistency` also checks its input. Findings report a line and the nearby PC name for review. Check who the pronoun refers to before changing it, especially in dialogue or when a sentence mentions more than one character.

## Batched scene extraction — `scene_extract --batch-scenes`

### What it is

Stage 2 (`scene_extract`) normally runs a loop: the full VTT is cached once as
a system-prompt prefix, then the script issues **one call per scene**, each
carrying that scene's name and gm-assist bullets. `--batch-scenes` replaces
the loop with one exchange — the transcript is assembled once and every
pending scene is requested together — or, when one exchange would not fit
the output ceiling, the fewest exchanges that will (see "The grouping rule"
below). Either way the on-disk result is unchanged: one
`scene_extractions/NN_<slug>.md` per scene, same front-matter, same `##
Scene summary` / `## Verbatim moments` structure as the per-scene loop
produces today.

### Why the subscription backend needs it and the metered one does not

On the `anthropic` backend, the repeated transcript is already close to
free after the first scene — it is marked as a cached prefix, so scenes
2..N read it at cache-hit rates, and `--batch` (Message Batches) compounds
that with a further 50% discount. None of that applies on `claude-code`
(the subscription path): each scene is a separate `claude -p` subprocess
with a fresh session, the cache markers are flattened to plain text on the
way in, and Message Batches submission isn't available there at all. So on
the subscription, the per-scene loop pays for the full transcript, from
scratch, once per scene.

Measured on the calibration session (`~/Phandalin/Phandalin/summaries/20260811`,
8 scenes; research D14): the per-scene loop transmitted **~158,700** input
tokens across 8 calls; `--batch-scenes` transmitted **~19,800** across 1 —
an **87.5%** reduction in tokens sent over the wire for the same extraction.
That percentage is the measured part — the run report counts transmissions, and
the payload is identical across them. The absolute token figures are estimates:
the subscription backend reports no usage, so they are character counts over the
transcript's ~7.4 chars/token.

### `--batch` and `--batch-scenes` are different features, and are refused together

| | `--batch` | `--batch-scenes` |
|---|---|---|
| What | Submits N per-scene requests as one Message Batches job | Collapses N scenes into one exchange (or a few) |
| Calls | N requests, one job | 1, or the fewest groups that fit |
| Backend | `anthropic` only | Any — the point is the subscription |
| Buys | 50% list-price discount | Removes transcript repetition |

Passing both is **refused, not silently composed** — `scene_extract` exits 1
before any input is even read. The combination looks appealing (why not
both discounts?) but buys nothing: `--batch` only runs on the metered
backend, and on that backend prompt caching already makes the repeated
transcript cheap. The saving `--batch-scenes` exists for doesn't exist on
the path `--batch` runs on, so implementing the composition would spend
engineering effort making a no-op flag combination "work" instead of just
saying so. See `specs/013-batched-scene-extraction/contracts/cli-surface.md`
§1 for the full flag reference.

**In the web UI you never see that refusal.** The two settings arrive from
different places there — Message Batches from the backend profile, batched
scenes from the checkbox / config pin / backend default — so both can be on
without anyone having asked for the pair. The re-extract route resolves it
rather than failing: Message Batches wins, batched scenes stand down, and the
run output opens with a note saying so and naming the setting to change. Turn
Message Batches off in the backend profile if you want batched scenes instead.

### Two ceilings, not one

`--max-tokens` (default `8192`) is the **per-scene** output budget for the
per-scene loop — unchanged, and it keeps governing that loop whether or not
`--batch-scenes` is set. `--batch-max-tokens` (default `32000`) is a
different knob: the **per-group** ceiling a batched run packs scenes
against. Raising `--max-tokens` does nothing for a batched run, and raising
`--batch-max-tokens` does nothing for the per-scene loop — they are not
interchangeable, and the CLI accepts `--batch-max-tokens` even without
`--batch-scenes` (it's simply inert there, with a note).

### The grouping rule

A batched run projects each pending scene's output size from its
gm-assist summary-bullet size, then packs scenes into the fewest
contiguous groups whose projected total fits under `--batch-max-tokens`.
One call when the whole request fits; the fewest calls that fit otherwise.

Already-extracted scenes are filtered out **before** projection and
grouping — not sent and discarded afterward — so a partial session
projects and requests only what's actually missing. A session with 5 of 8
scenes already on disk projects and groups over the remaining 3, not the
full 8; with every scene already extracted and `--force` not set, the run
makes no call at all.

The projection is an estimate made before any response exists, and it only
has to decide *how many groups to try* — it doesn't have to be exact.
Measured against the calibration session: projected **23,336** output
tokens against **23,684** actually produced — **−1.5%** (research D14).

### Exit code 3 — the partial state

If a response ends before covering every requested scene — the model runs
out of room, the process dies, a group's response is truncated mid-scene —
the scenes that arrived complete are written, and the run exits **3**,
naming every scene that didn't come back. This is a **resumable state, not
a failure**: the files that were written are valid, and re-running without
`--force` requests only the still-missing scenes.

Exit **4** is a different failure: a group's response could not be
reconciled against the scenes that were requested of it (a mismatched
scene, an unparseable split). **Nothing from that group** is written — but
other groups in the same run are unaffected, and any scenes they wrote
stay on disk. See `contracts/cli-surface.md` §4 for the full exit-code
table.

Either way the run leaves a log under `<output-dir>/logs/`, the same as a
per-scene run does, and it is written *before* the exit — so the partial runs
worth investigating are not the ones that lose their record. Alongside the
usual sections it carries the batched specifics: the ceiling, the group count,
how many times the transcript was sent, which scenes came back empty, which
were not extracted, and any group that failed reconciliation. `--no-log`
suppresses it.

### Fidelity — measured, not assumed

Batching changes what the model sees when it writes a quote: instead of
one scene's bullets with a full output budget to itself, it sees every
scene boundary in the group at once and rations one budget across all of
them. That's exactly the condition under which a quote could get
paraphrased or dropped, so fidelity was measured rather than assumed to
hold — the same session, extracted both ways, checked with the existing
deterministic quote verifier (`sd_verify_quotes`).

Final measurement (research D14, after two prompt fixes — see that section
for what regressed and was corrected along the way): quotes verified exact
went **937 → 948**, **100% exact-verbatim in both runs** — batching did not
trade quote accuracy for fewer transmissions. Extracted moments went
**654 → 835**. The worst single scene's moment count changed by **−17%**,
inside the −20% bound the gate was measured against. Read
`specs/013-batched-scene-extraction/research.md` D14 for the method, the
two intermediate failures the gate caught and how they were fixed, and the
one pre-existing (non-batching) defect it surfaced in the per-scene path.

### `sd_agent --stage scenes`

The orchestrator forwards the mode too, and picks it from the backend when you
do not say:

```bash
sd_agent --stage scenes --session-dir DIR --backend claude-code    # batched
sd_agent --stage scenes --session-dir DIR --backend anthropic      # per-scene
sd_agent --stage scenes --session-dir DIR --backend claude-code --no-batch-scenes
```

`sd_agent` normally forwards an enumerated flag list rather than inferring
anything — implicit forwarding once dropped `--similarity` silently for a month
(#197). This flag is the one exception, and it is safe only because `sd_agent`
prints every resolved command before running it, so the mode it chose is
visible in the output rather than hidden in a subprocess. The flag is always
rendered explicitly, never omitted.

It reaches the `scene_extract` step only. `enhance_summary` has no such flag,
so `--stage summary` never sees it.

`CG_BACKEND` counts as much as `--backend` for this choice, because the child
process resolves its own client that way — `CG_BACKEND=claude-code sd_agent
--stage scenes` batches, without `--backend` being typed at all. An explicit
non-anthropic `--backend` still wins over the variable, and an explicit
`--batch` still makes the inference stand down.

A partial generation does not end the stage. `scene_extract` exits **3** or
**4** with everything that succeeded already on disk, so `sd_agent` says the
generation was PARTIAL, runs the quote verifier over the scenes that landed,
and returns `2`. Re-run the stage (without `--force`) to request the rest.

### Turning it on

The CLI default is off — an unadorned `scene_extract` invocation behaves
exactly as it does today. The Session Doc Editor's Re-Extract Quotes
control exposes batched mode as its own toggle, pre-selected when the
resolved backend is the subscription and left off on the metered API,
always overridable by the GM before the run.

## Quote verification — `sd_verify_quotes`

Stages 1 and 2 both instruct the model to quote dialogue verbatim. `sd_verify_quotes` is what checks that it did. It is **deterministic and free** — a quote is a span of the VTT or it is not, so no model is called and no token is spent.

```bash
SESS=summaries/20260623

sd_verify_quotes --vtt "$SESS"/*.transcript.vtt \
    --summary            "$SESS/session-summary.md" \
    --scene-extractions  "$SESS/scene_extractions_new" \
    --out                "$SESS/narration/quote_report.md"
```

Exit code `0` = no unverified quotes, `1` = findings, `2` = could not run (missing transcript or artifact). A finding is not an error.

### Three verdicts, not two

Measured over 522 real quotes, **only 65% are exact verbatim** — and that was a Claude-generated session. Most of the rest are *disfluency edits*: the extraction says `"I do cross promotions."` where the tape says `"I do, like, cross promotions."` A binary verbatim check would report ~180 findings per session with the overwhelming majority benign, which teaches you to ignore the report.

| verdict | meaning | a problem? |
|---|---|---|
| `verified` | exact, or differing only by whitespace/reflow | no |
| `near` | not verbatim, but traceable to a transcript line — usually a filler word removed | no, informational |
| `unverified` | no plausible source line | **yes — review these** |
| `unscored` | under 4 tokens; matches anything, so neither a high nor low score means anything | no |
| `exempt` | `(paraphrase)`, `(truncated)`, `[inaudible]` — the sanctioned markers | no |

Every finding carries the **nearest transcript line**, so a reflow is distinguishable from a fabrication at a glance. Quotes containing `...` are additionally flagged **Likely stitched** — two separate utterances joined into one, which is fixed by splitting rather than rewording.

### What it does not check

Stated in every report, because silent non-coverage reads exactly like a pass:

- **Inline `"…"` in prose** — not reliably dialogue (`the "liberators of the Ordning"` is a label). Only `> "…"` blockquotes are verified.
- **Speaker attribution** — it answers *were these words said*, not *did this person say them*.
- **`## Scene summary` sections** — human-authored gm-assist content, not model output.
- Multi-line blockquote quotes, if any appear (none exist in the measured corpus); the count is reported.

### Nothing is auto-corrected

The only write to a checked file is an additive `<!-- cg:unverified -->` marker on an unverified quote's line, applied idempotently — re-running leaves the file byte-identical. Quote text is never altered. `--report-only` suppresses even that. Repair is a human decision made in Claude; the autonomous-repair alternative is what removed spells from narration in issue #151.

### `near` means *an edit*, not *a safe edit*

Similarity cannot tell a harmless edit from a damaging one, because both are edits of the same size. Measured on a real DeepSeek run:

| score | quote | transcript | verdict |
|---|---|---|---|
| 0.92 | "**My kind** has been spreading violence…" | "**Mankind** has been spreading violence…" | `near` — but the meaning changed |
| 0.94 | "No, I have my soul is for rent." | "No, I, I have, my soul is for rent." | `near` — harmless |

The corrupting edit scored *lower* than the harmless one, and no threshold separates them. **Skim the `near` list for changed words, not for low scores.**

### Which `.vtt` — it is not a tie-break

**Use the same `.vtt` the artifact was generated from.** A session may carry both `*.transcript.vtt` and `*.transcript.cleaned.vtt`; where they differ it is on proper nouns — exactly where false findings cluster. On session 20260623 the two differ on **72 cue lines** (`Blueberry`→`Brewbarry`, `Cryovane`→`Cryovain`, …), and the same 522 quotes score:

| VTT | verified | near | unverified |
|---|---|---|---|
| `*.transcript.vtt` (raw ASR) | 339 (65%) | 139 (27%) | **39** |
| `*.transcript.cleaned.vtt` | 374 (72%) | 113 (22%) | **31** |

A 26% swing in the finding count from the transcript choice alone. Any `unverified` number is meaningless without naming the VTT behind it. When more than one is present `sd_agent` takes the first alphabetically (`…cleaned.vtt`) and prints which one it used — pass `--vtt` to choose deliberately.

## One stage at a time — `sd_agent`

`sd_agent` runs a stage's generation **and** that stage's checks as one action, then stops:

```
sd_agent --stage summary  →  enhance_summary  →  sd_verify_quotes  →  sd_consistency  →  STOP
sd_agent --stage scenes   →  scene_extract    →  sd_verify_quotes                     →  STOP
```

**It stops at the stage boundary on purpose.** The Stage 1 → Stage 2 human review is a checkpoint; an orchestrator that ran straight through would delete it. There is no `--stage all`.

```bash
SESS=summaries/20260623

sd_agent --stage summary --session-dir "$SESS" \
    --context "$SESS/../../docs/campaign_state.md" \
    --backend dgx --model deepseek-ai/DeepSeek-V4-Flash-0731

# after you have reviewed session-summary.md:
sd_agent --stage scenes --session-dir "$SESS" \
    --dossier-dir docs/npcs --gm-player Kostadis \
    --backend dgx --model deepseek-ai/DeepSeek-V4-Flash-0731
```

Every resolved command is printed before it runs, so the hop is visible rather than implicit. Backend flags reach **generation only** — verification calls no model. Exit `0` clean, `1` findings, `2` a step could not run.

Two things it will tell you rather than do silently:

- **`--context` omitted** ⇒ the consistency check is skipped and the run says so. There is nothing to compare a recap against without grounding docs.
- **`--dossier-dir` omitted on `--stage scenes`** ⇒ it checks whether `scene_extract` can auto-discover `docs/entity_registry.yaml` from the CWD. **If it can, you need no flag** — a registry *replaces* the dossier scan outright, so the roster already reaches the model (run from the campaign root and this is the normal case). **If it can't**, the run says so loudly: since `6e00f54` the roster is the *only* channel for canonical spellings (the VTT is deliberately never rewritten — see `docs/rlm/dossier_aliases.md`), so a run without it produces name-shaped quote findings that look like fabrication but are really missing grounding.

Use `--skip-generate` to re-check an artifact without re-spending tokens, and `--dry-run` to print the commands and exit.

## Passes

Inside the three `session_doc/sd_*.py` tools:

| Pass | Status | System prompt | Purpose |
|---|---|---|---|
| 1 | optional (runs iff `--context`) | `CONSISTENCY_SYSTEM` | Compare recap against campaign context; surface factual errors |
| 2 | skipped (`--enhanced-sections` supplies it) | — | Memorable Moments / NPCs / Scenes block (built upstream, e.g. by the Editor) |
| 3 | always runs (unless `--plan-file`) | `PLAN_SYSTEM` | Assign one narrator per scene from the `scene_extractions/` checklist |
| 4 | skipped (scene-extraction file supplies it) | — | Character moments — `## Scene summary` + `## Verbatim moments` already in each `NN_*.md` |
| 5 | sequential by default; bundled on request | `NARRATE_SYSTEM_BASE` or bundle templates | First-person memoir rendered against each scene's summary + moments |

Pass 5 user-prompt assembly order (in `build_narrate_prompt()`): narrator + focus → character roster → party document → scene scope ("what happened") → voice notes → handoff sentence → narrator's extracted moments.

## Typical invocations

All three CLIs accept the shared `--batch` flag (Message Batches, 50% cost —
see `docs/cli/cli_tools.md` § Shared flag). `sd_consistency`/`sd_plan` submit
their single call as a one-item batch. `sd_narrate` remains sequential by
default; `--batch-scenes` explicitly sends all selected narration scenes in
one exchange. Provider `--batch` is independent: with bundled content it
submits one bundled item, while sequential content remains one item per scene.


```bash
SESS=summaries/20260414
VTT="$SESS/20260414.transcript.vtt"  # Use the session transcript filename.

# Full Stage 3 run
# Pass 1 — consistency check (writes consistency_report.md)
sd_consistency "$SESS/session-summary.md" \
    --context docs/campaign_state.md docs/world_state.md docs/party.md \
    --out     "$SESS/narration/consistency_report.md"

# Pass 3 — narrative plan (writes plan.md)
sd_plan \
    --scene-extractions "$SESS/scene_extractions/" \
    --party-config      config/party.yaml \
    --players-config    config/players.yaml \
    --vtt               "$VTT" \
    --party             docs/party.md \
    --session-summary   "$SESS/session-summary.md" \
    --out               "$SESS/narration/plan.md"

# Pass 5 — per-scene narration (one file per scene)
sd_narrate "$SESS/session-summary.md" \
    --plan              "$SESS/narration/plan.md" \
    --scene-extractions "$SESS/scene_extractions/" \
    --party             docs/party.md \
    --party-config      config/party.yaml \
    --party-config      config/party.yaml \
    --players-config    config/players.yaml \
    --vtt               "$VTT" \
    --voice-dir         voice/ \
    --examples          examples/ \
    --per-scene-output  "$SESS/narration/"
# REVIEW & EDIT narration/session_doc_scene_NN_*.md (one narrator per file).

# Generate every reviewed plan scene in one exchange. The CLI prints the
# exact replacement scope and refuses rather than splitting the bundle.
sd_narrate "$SESS/session-summary.md" \
    --plan              "$SESS/narration/plan.md" \
    --scene-extractions "$SESS/scene_extractions/" \
    --party             docs/party.md \
    --party-config      config/party.yaml \
    --party-config      config/party.yaml \
    --players-config    config/players.yaml \
    --vtt               "$VTT" \
    --voice-dir         voice/ \
    --examples          examples/ \
    --per-scene-output  "$SESS/narration/" \
    --batch-scenes --batch-max-tokens 32000

# Bundle an explicit full-plan subset instead.
sd_narrate ... --batch-scenes --scene 2 5

# Re-narrate a single scene after editing its quote file
sd_narrate "$SESS/session-summary.md" \
    --plan              "$SESS/narration/plan.md" \
    --scene-extractions "$SESS/scene_extractions/" \
    --per-scene-output  "$SESS/narration/" \
    --scene 3

# Re-narrate a single scene from one exact reviewed/smoothed extraction file
sd_narrate "$SESS/session-summary.md" \
    --plan                  "$SESS/narration/plan.md" \
    --scene-extractions     "$SESS/scene_extractions/" \
    --scene-extraction-file "$SESS/scene_extractions_smoothed/03_scene_name.md" \
    --per-scene-output      "$SESS/narration/" \
    --scene 3

# Inspect the plan only (no narration)
sd_plan \
    --scene-extractions "$SESS/scene_extractions/" \
    --party-config      config/party.yaml \
    --players-config    config/players.yaml \
    --vtt               "$VTT" \
    --party             docs/party.md \
    --out               "$SESS/narration/plan.md"

# Single character (filters the plan to one narrator; still per-scene output)
sd_narrate "$SESS/session-summary.md" \
    --plan              "$SESS/narration/plan.md" \
    --scene-extractions "$SESS/scene_extractions/" \
    --per-scene-output  "$SESS/narration/" \
    --narrator Brewbarry
```

Stage 4 — combine per-scene narration into one document:

```bash
assemble "$SESS/narration/" \
    --output "$SESS/session_doc.md" \
    --title  "Chapter 37 — A Gem of a Problem"
```

## Answering a gap — the block model and the reviewer

`--gap-marking` leaves the GM's descriptions unwritten. This is what consumes
them. **Start here for the task**: `docs/cli/gap_review_howto.md`.

### Three files per scene

```
session_doc_scene_NN_<slug>.md             generated — the draft, with markers
session_doc_scene_NN_<slug>.authored.yaml  hand-authored — rulings and prose
session_doc_scene_NN_<slug>.composed.md    generated — the two merged
```

The tape's `transcript_corrections.yaml` pattern: **the record is the source of
truth and the composed document is output.** Generated files are never
hand-edited; only the record is.

`sd_compose` merges them, deterministically, and **refuses** when the record's
`generated_sha256` no longer matches the narration — the same self-invalidating
property `was`-checking gives the tape.

### The reviewer is a static file, not a page you regenerate

`session_doc/review/reviewer.html` is versioned here and copied to a device
**once**. `sd_review export` writes the per-scene JSON that gets pasted into it.
The page makes no network request of any kind, so it works at work, on a phone,
in airplane mode.

That inverts the workflow it replaces, where every review meant publishing a new
page — and it makes the export an interface, so both sides carry a version and a
test asserts they agree.

### Ruling and writing are two different completions

The reviewer shows **two** figures. *Ruled* is what a mobile session drives to
completion; *written* is what the assembly gate reads. A scene where every gap
is ruled and eight are unwritten is a finished triage, and the disposition
`mine` exists to say exactly that — distinct from a gap nobody has looked at.

Dispositions are `mine`, `authored`, `cut` and `edited`; a block nobody touched
has **no entry at all**. Alongside them, an optional critique — `wrong-scope`,
`model-should-have-written` — says the *marking* was wrong rather than that the
chapter needs something, and never changes the composed document.

### The gate

`assemble --require-composed` refuses any scene still holding a marker, naming
every one responsible. It reads the **documents**, not the records, so it holds
for a scene composed by hand too.

A scene with both a `.scrubbed.md` and a `.composed.md` is refused rather than
guessed — `--use` records the choice, the same flag `#429`'s collision uses.

### What this layer may not do

Call a model. Ever. `tests/test_block_model_no_llm.py` walks the AST, because
asked to resolve its own eleven markers the model discarded nothing and handed
both of the GM's Order-of-the-Gauntlet lines to a player character
(`experiments/20260907-phandalin-gm-gaps-selffill`). Copying a gap out to a chat
is a human act, one gap at a time; nothing is handed the gaps unasked.

## Gap marking — `sd_narrate --gap-marking`

Off by default. With the mode on, a passage the source attributes to the **GM**
is not written into the prose at all: the model emits a marker where it belongs
and carries the scene on around it.

```
[GM NARRATION — TO BE WRITTEN: Aurelan arrives huffing and excited, pats himself
down and straightens his clothing before he speaks.]
```

### The defect it removes

`sd_narrate` asks one call to do two jobs — reshape the players' recorded
dialogue, and author the scene description around it. The contract forbids "the
GM as a character" and offers no third option, so **silent reassignment is the
compliant move**. Six drafts of one scene by three renderers, on a single GM
line explaining a two-way drop: one gave it to a PC as dialogue, one dissolved
it into another PC's own observation, one dropped it. The finished prose does
not say which. That is an attribution error, the class this repo reserves for a
human checkpoint (#418).

### What is gapped, and what is not

| The GM's turn | Result |
|---|---|
| Describes or explains something — a place, an event, a world fact, how something works | **Gapped.** Yours to write. |
| Only confirms or adjudicates a player's question (`"Yep."`) | **Dropped**, as table operation, exactly as today. |
| Voices a named NPC (`**[GM, as the banker]**`) | **Written as that NPC's dialogue.** Not a gap. |

Everything the players said and did is written normally. The markers are
required output, not commentary — a scene with no markers means no GM
description in it, not a model that declined.

### One rule, selected by the mode

The rule about GM attribution has exactly one home. `writing_brief.md` and
`prose_mode.md` each carry a `{gm_attribution}` slot, and the mode chooses its
value: today's "GM descriptions become experienced facts" when off, the contract
when on. Turning the mode off produces a **byte-identical** prompt to the one
that shipped before the feature — asserted, in
`tests/test_prompt_golden_pre_feature.py`, against a golden frozen before the
first edit.

The contract is a repo prompt fragment
(`config/agents/session_doc/narrate/gm_attribution_gap.md`), not a per-campaign
file. The genre rulebook is per-campaign because register varies; this does not.
A missing fragment refuses at import, naming the paths searched, rather than
rendering without it.

### Reaching it

`--gap-marking` on the CLI, `narrate.gap_marking` in `session_doc.yaml`, a
profile knob, and a toggle in the Session Doc Editor's Stage-④ knobs. It applies
to per-scene and bundled renders alike.

### What it does not do

Answering a gap is not part of this. The marker survives assembly as content —
it is deliberately *not* an apparatus comment, so nothing strips it — and it is
also deliberately visible to the unknown-name scan, because a proper noun that
appears only inside a marker is exactly the invention that check exists to
catch. The authored/composed document model that answers a gap is #455; the
block editor is #456.

## The table-speech audit hatch

Upstream extraction sometimes attributes the GM's table narration to a
character, so a quoted span can carry a speaker who could not have said it.
`sd_narrate` renders that beat as narration rather than quoting it, and records
what it did on the scene's final line:

```
<!-- table-speech reclassified: "Alice, roll me a perception check." -->
```

**Where it lives.** In the per-scene file, and only there. `assemble` strips it
(`session_doc/apparatus.py`) because the assembled document feeds the release
append and the chapter split, so anything left in it travels into the bible.
The per-scene file is the audit trail; `/voice-critic`'s *Reclassified table
speech* section is where the GM reviews it, and `/scrub` masks it so its
contents cannot generate residue candidates.

**What it does and does not cover.** Mislabelled attribution and
table-instruction/mechanical/editorial spans only. The writing brief separately
licenses omitting incidental acknowledgments and abandoned procedural
fragments — that is ordinary editorial work and is deliberately never logged
here (#386). A hatch listing filler means the prompt needs tightening.

**It is a review queue, not a detector.** The model self-reports, and both
arms of the #245 benchmark missed the same span in opposite directions
(`docs/design/ExtractionContract_proposal.md`, "Why the model is not the
flagger"). An empty hatch means *no call was recorded*, never *the scene is
clean*. On a scene that is entirely table operation it may produce nothing at
all — which is what `/no-mech` exists to prevent, upstream.

**Never hand-write one.** That fabricates a record of a decision the pipeline
never made. Cut the lines by explicit decision instead, and say the hatch is
absent.

## Exact source overrides — `--scene-extraction-file`

`sd_narrate` accepts an exact-file override:

```bash
sd_narrate "$SESS/session-summary.md" \
    --plan                  "$SESS/narration/plan.md" \
    --scene-extractions     "$SESS/scene_extractions/" \
    --scene-extraction-file "$SESS/scene_extractions_smoothed/03_scene_name.md" \
    --per-scene-output      "$SESS/narration/" \
    --scene 3
```

The spelling is deliberately singular: `--scene-extraction-file FILE`.
Sequential mode retains the one-file/one-scene contract. In bundled mode the
option may repeat, once for each selected scene whose exact reviewed source
does not come from the base `--scene-extractions DIR`. This is how a UI run
reproduces a mixed raw/smoothed selection without staging copies. Output order
always follows the reviewed plan, not option order.

Validation happens before any model call. The command refuses instead of
falling back when:

- `--scene-extraction-file` is supplied without `--scene` in sequential mode;
- sequential mode receives more than one exact file or more than one scene;
- a bundled exact file does not match exactly one selected full-plan scene, or
  two exact files claim the same scene;
- `FILE` does not exist, is not a regular file, or is not readable UTF-8;
- `FILE` is not an eligible `NN_*.md` extraction under the shared
  `session_doc.io` rules, including scaffold shadowing and ignored sibling
  artifacts;
- `FILE` cannot be associated with the sole selected plan scene by exact
  `scene:` identity or by that scene's two-digit `NN_` prefix.

Every refusal names the option/path/rule. It never silently uses a different
file from the directory.

## Bundled narration outcomes and recovery

`--batch-max-tokens` is a total output ceiling for the one narration exchange;
`--narrate-tokens` remains the per-scene sequential ceiling. A projection over
the bundle ceiling exits `1` before client creation and suggests raising the
ceiling, narrowing `--scene`, or using sequential mode. Bundling never creates
automatic groups or silently falls back. `--narrator` also remains a sequential
filter; combine bundled mode with explicit full-plan `--scene` indices instead.

The response uses indexed scene markers. Fully closed, exactly attributed
sections are written as the usual per-scene files. A structurally valid short
response exits `3`, keeps every complete section, names the missing scenes, and
leaves their existing files untouched. An identity, marker-pairing, duplicate,
or order violation exits `4` and writes nothing from that exchange. Every run
writes an atomic JSON report under `narration/logs/` by default; `--run-report`
selects an exact path for callers such as the editor.

The override is read-only. It does not copy, move, rename, rewrite, or
normalize the source file. Output naming still comes from the selected plan
scene and `--per-scene-output`, not from the exact input filename.

### How the Editor hands off smoothed extractions

The web Session Doc Editor keeps the raw editor buffer and the Narrate source
decision separate. The top-level extraction fields still describe the
configured raw extraction file: Save, Reload, Diff, Open/Edit, and Reviewed
operate on that raw file only.

For Narrate, the server computes a fresh source state from disk every time
the detail panel is read and again immediately before launching the SSE run.
The browser displays the server-returned state; it does not construct paths,
pick layers, or send a browser-selected source.

Source selection is:

| Disk state | Editor/API state | Narrate command |
|---|---|---|
| Readable file in `<session_dir>/scene_extractions_smoothed` | active **Smoothed**, available | keep `--scene-extractions` as the configured raw directory when it exists, and add one exact `--scene-extraction-file <smoothed file>` |
| Readable smoothed file, no configured raw directory on disk | active **Smoothed**, available | use the smoothed file's parent for required `--scene-extractions`, and add one exact `--scene-extraction-file <smoothed file>` |
| No eligible smoothed file, readable raw file exists | active **Raw fallback**, available | legacy command shape: `--scene-extractions <raw dir>`, no exact-file flag |
| Smoothed candidate exists but is unreadable/not UTF-8 | **Smoothed unreadable**, blocked | no subprocess is launched; the message names the failing smoothed file |
| No eligible smoothed or raw candidate | **Missing**, blocked | no subprocess is launched; the message names both directories checked |

Eligibility is the same for both layers: ignored artifacts such as
`plan.md`, `consistency_report.md`, underscore-prefixed notes, non-Markdown
siblings, and non-`NN_` Markdown files do not activate a source. A
`NN_<slug>.scaffold.md` shadows the matching plain `NN_<slug>.md`.

## What "review" means at the Stage 2 / scene-extraction checkpoint

Each `scene_extractions/NN_<slug>.md` has two sections, parsed by
`_split_scene_body` in `session_doc/io.py`:

1. `## Scene summary (from gm-assist, verbatim)` — the structural skeleton
   for Pass 5.
2. `## Verbatim moments` — the VTT-derived quotes / action beats that Pass
   5 narrates over.

Pass 5's prompt explicitly tells the model not to reorder events: *"The
scene scope defines the authoritative event order — do not reorder, skip,
or reorganise events."* So Pass 5 is a **renderer over two pre-anchored
inputs**, not a rearranger.

Practical implication for the human review step:

- **Reading through and confirming the moments are in a sane order is the
  checkpoint.** If the order already reads right, you do not need to edit
  anything. The VTT is timestamped, so the extracted moments are already
  roughly chronological; the LLM follows the order it is given.
- **Edits are only required when something is actually wrong.** Examples:
  an interleaved exchange that should be tightened, a moment that is out
  of order relative to the scene's arc, a stray line that belongs in a
  different scene, a hallucinated quote, a missing beat the GM remembers
  but the VTT garbled.
- A "no edits needed" review pass is a valid outcome. It is not a sign
  you skipped the checkpoint — it is the checkpoint succeeding.

## All flags

| Flag | Default | Description |
|---|---|---|
| `recap` (positional) | required | Session recap markdown (typically `session-summary.md`) |
| `--scene-extractions DIR` | required | Stage 2 output — `NN_*.md` scene files |
| `--per-scene-output DIR` | required* | Where to write per-scene narration files. *Unless `--plan-only` or `--extract-only`. |
| `--summary-extract-dir DIR` | — | VTT session extractions (action detail, events, environmental context) — passed to Pass 3 plan prompt |
| `--session-summary FILE` | — | Synthesised VTT session summary — passed to Pass 1 and Pass 3 |
| `--context FILE [FILE …]` | — | Campaign context files for Pass 1 consistency check (typically `campaign_state.md world_state.md party.md`) |
| `--party FILE` | — | `party.md` — backstory, personality, relationships. NOT the roster: since #265 the character classes come from `--party-config`, and `--party` without it is an error |
| `--party-config FILE` | — | `config/party.yaml` — the roster, read from each character's sheet frontmatter. Required whenever `--party` is given |
| `--party-config FILE` | Campaign roster | Read the declared narrator names from `party.yaml`. |
| `--characters NAMES` | Full roster | Optional comma-separated subset of declared names, such as `"Vukradin, Valphine Sotorra"`. |
| `--voice-dir DIR` | — | Directory of per-character voice specs written by players. Filenames need not be `{name}_voice.md` — `{name}.md` and `{name}_<anything>.md` resolve too, and an ambiguous prefix is refused rather than guessed (#247). `_`-prefixed files (`_genre.md`) are shared campaign material, not specs. **A declared directory must deliver (#300):** a path that is not a directory is fatal, and once the directory holds *any* spec, every narrator in the render must resolve to one — checked before the first API call, so a miss stops the run instead of surfacing as one narrator who quietly lost their voice. A directory that exists but holds no specs yet is not an error; it renders without them, as does omitting the flag. |
| `--examples DIR` | — | The campaign's example directory. Read **only** to report files nothing declares — it routes nothing. A character's examples come from its `examples:` entry in `party.yaml`, and the campaign-wide ones from `shared_examples:`. Filename-stem matching was removed (#247); see §4. |
| `--enhanced-sections FILE` | — | Pre-built Memorable Moments / NPCs / Scenes block to inject as scene context |
| `--narrator NAME` | — | Filter the plan to one character's scenes only |
| `--plan-file FILE` | — | Supply a pre-written plan; skip Pass 3 |
| `--plan-only` | off | Run Pass 1 + Pass 3, write `plan.md`, exit |
| `--no-plan-review` | off | Skip the Pass-3 review checkpoint when `--extract-dir` is set |
| `--extract-dir DIR` | — | Save `plan.md` + `consistency_report.md` here for human review before narration |
| `--extract-only` | off | Run Pass 1 + Pass 3, save artefacts to `--extract-dir`, exit before Pass 5 |
| `--scene N [M …]` | — | Run only the listed scene number(s) from the plan (1-based) |
| `--scene-extraction-file FILE` | — | Exact source file for a single selected scene. Requires exactly one `--scene N`; validates existence, regular-file status, UTF-8 readability, shared extraction eligibility, and association to that plan scene before any model call. |
| `--narrate-tokens N` | 16000 | Override the Pass-5 narration token limit. Per-scene override: add `tokens: N` as the first line of the scene-extraction file. |
| `--prose-mode` | off | Strip mechanical / GM framing from narration (no rolls, HP, "the GM says…") |
| `--narration-genre-file PATH` | — | File holding the genre/register rulebook injected into Pass 5, conventionally `<campaign>/voice/_genre.md`. A one-line directive or a full document both work; anything longer than a short label gets its own delimited block. **The file is the single source of truth** — a missing path means Pass 5 runs with no register rules at all, and warns. Replaces `--narration-genre TEXT` (#276). |
| `--reflections` | off | Inject `campaign_state` and `world_state` context into Pass 5 so the narrator can draw on past events as memories. Requires `--context`. |
| `--dossier-dir DIR` | — | Per-NPC dossier files. Aliases in frontmatter are rewritten to canonical names before Pass 5; a "Known NPCs" roster seeds the prompt. |
| `--campaign-dir DIR` | `$CAMPAIGN_DIR` or recap parent | Campaign workspace root. Used to locate `docs/dossier_proposal.md`. |
| `--require-proposal` | off | Refuse to run unless the proposal has been approved (see `docs/rlm/rlm_pipeline.md`) |
| `--session-name NAME` | — | Title injected at the top of the Pass-3 plan prompt |
| `--model` | `claude-sonnet-4-6` | Claude model (64K output cap required for long narrations) |
| `--fast` | off | Use Haiku 4.5 (~4× cheaper, faster, slightly lower quality) |
| `--dgx-endpoint URL` | — | Route LLM calls to an OpenAI-compatible server (e.g. vLLM on a DGX Spark). Falls back to `DGX_ENDPOINT` env var. |
| `--dgx-model NAME` | — | Model name for the DGX endpoint (falls back to `DGX_MODEL` env var) |
| `--verbose` | off | Print full system and user prompts before each API call |

## Who may narrate — the two eligibility filters

Pass 3 no longer chooses a narrator from the whole campaign roster. Two
deterministic filters run before the model is called, and neither costs a token.

**Filter A — session attendance.** `sd_plan --vtt` reads the tape's speaker
labels and matches them against each player's `display_names` in
`players.yaml`. A player with no label was not at the table, and a character
played only by absent players leaves the narrator pool for the whole session.

**Filter B — scene presence.** Within that pool, a character with no speaker
label in a scene's extraction cannot narrate that scene. The plan prompt now
carries an `eligible narrators` line per scene instead of a bare title, and a
plan naming somebody outside it is refused.

A speaker label is read verbatim and resolved against the roster, never judged
by its shape. Extractions differ on the form — `**Brewbarry**` and
`**[Brewbarry]**` are one convention apart, `**[GM, as the banker]**` qualifies
the game master, and `**[GM / Brewbarry]**` names two parties on one turn — while
the identical bold-bracket shape also carries scene apparatus
(`**[Reroll With Advantage]**`). A bracketed label is split on `/` into
speaker slots and each slot on `,` into pieces, and each piece must fold
*exactly* onto a roster name or the GM label; a piece that merely contains one
resolves to nobody. A later piece that resolves to nobody is a qualifier, not a
missing speaker — so `**[GM, as the banker]**` is fully understood while
`**[Vukradin, Brewbarry]**` still credits both. A label naming two roster
characters places both, by GM ruling. Anything resolving to nobody creates no
presence, and every slot that resolves to nobody is reported — including when
another slot of the same label resolved. Full grammar:
`specs/027-bracketed-speaker-labels/contracts/label-grammar.md` (#453).

The two read different label spaces, which is why they are two mechanisms and
not one applied twice: the VTT carries **player display names**
(`David Mendenhall`), while `scene_extract` normalises to **character names**
(`Vukradin`).

Eligibility is presence, not volume. One labelled turn is full eligibility —
in the session this came from, Soma has two lines in a scene against Vukradin's
sixty-six and both are legitimate narrators of it. Turn counts appear in the
prompt and the record as context for choosing, never as a threshold.

### Both inputs are required

`sd_plan` refuses without `--vtt` or `--players-config`, and refuses when no
roster player has a label at all (which is the wrong tape, not a session nobody
attended). It never falls back to the unnarrowed roster — that fallback *is*
the defect this exists to prevent (#385).

### What it prints, and what it leaves behind

Every exclusion is reported before the API call, naming the character, the
cause, and the artifact it was read from. `plan.eligibility.json` is written
beside `plan.md` with the attendance, the per-scene candidates and turn counts,
and every exclusion — so "which pool was this plan drawn from" is answerable
from disk months later.

Speaker labels matching no roster character are reported rather than dropped. A
label arriving as `Vukradin (David)` instead of `Vukradin` costs that character
their eligibility for the scene, and that must not happen quietly.

### A scene nobody can narrate

When a scene has no eligible narrator — pure GM narration, or a stretch the
party sat out — there is no honest first-person answer, so `sd_plan` does not
invent one. It writes `plan.a.md`, `plan.b.md`, `plan.c.md` and **no
`plan.md`**, differing in how that scene is treated: folded into the adjacent
scene, narrated in an ensemble register, or reported second-hand. Every other
scene is identical across the three, so the choice is one decision rather than
a diff.

The missing `plan.md` is the gate — Pass 5 already refuses without one. Resolve
it with:

```bash
sd_plan --choose b --out <narration-dir>/plan.md
```

which is exactly `cp plan.b.md plan.md`. The Session Doc Editor shows the three
and posts the choice; both write the same file.

### Pass 5 knows who was unvoiced

`sd_narrate --vtt` marks a character nobody voiced in the roster block. The
marker is about **voicing**, never about presence in the fiction — a GM may
place an unvoiced character in a scene, and the roster block must not
contradict the extraction. The character keeps full grounding so that placement
can still be narrated; what is added is "invent no dialogue for them". Without
`--vtt` the block renders exactly as it did before.

## Voice files

Per-character voice files live in `--voice-dir` (e.g. `voice/vukradin_voice.md`). Each file is injected only into that character's narration pass. Players write their own; see [`docs/player/voice_guide.md`](../player/voice_guide.md) for the format.

The `voice-critic` skill (`/voice-critic`) checks generated narration against a character's voice spec; the `voice-file` skill (`/voice-file`) scaffolds new voice files from existing narration.

## Player name mapping

VTT roleplay extractions reference players by real name (e.g. "David (Vukradin)"), but scene scopes reference characters by name only. `extract_character_roster()` parses player names from `party.md` — expected format:

```
## Soma
**Tortle Druid 5, Player: Wade**
```

The roster lines (`- Soma (Wade): Tortle Druid 5`) get injected into Pass 5 prompts so the narration prose uses character names, not player names.

If a player is absent and someone else plays their character, update `party.md` temporarily (e.g. `Player: Wade/Kostadis`).

## Design rationale

Why the pipeline looks the way it does. These are the engineering problems that drove the current shape — read this when you're tempted to "simplify" something.

### 1. Narrative bleed

Early versions passed all session extractions to every narrator. The result: the barbarian's section described things only the cleric witnessed; the druid's section referenced the bard's internal monologue. Characters "knew" things they weren't present for.

**Solution**: scene-anchored isolation.

- Pass 3 (plan) assigns one narrator per scene from the human-verified `scene_extractions/` checklist. The scene defines what that narrator covers — nothing else.
- Pass 5 receives only that scene's `## Verbatim moments` (the VTT-derived quotes) and `## Scene summary` (the gm-assist skeleton). No cross-scene contamination possible because each scene file is read in isolation.

The earlier `--by-scene` vs chunk-mode dichotomy is gone — every run is scene-anchored.

### 2. Coverage vs. redundancy

Pass 3 used to assign chunk ranges (multi-chunk overlap was possible and frequently produced redundant accounts). The current shape — one scene per narrator — sidesteps that: every scene in `scene_extractions/` becomes exactly one section in the final doc.

`--plan-only` writes `plan.md` for review before narration burns tokens. Re-running with `--plan-file plan.md` skips Pass 3 entirely.

### 3. Wrong character classes

The model kept misidentifying classes — calling the bard a paladin, for example — by inferring class from action descriptions in the VTT rather than reading `party.md`.

**Solution**: `extract_character_roster()` parses the bold class lines from `party.md` at startup (e.g. `**Human Bard 5, Player: Alice**`) and injects a compact `## Character Classes (definitive — never contradict these)` block at the top of the narration prompt, before any session content.

### 4. Style transfer

The handcrafted summaries have a distinctive voice: narrator intrusion, verbatim dialogue exchanges (both sides), humour, short punchy paragraphs, and a non-linear structure **in the narrator's inner life** — associative memory and interior digression, not a shuffled sequence of events. That last bound matters: the writing brief requires "the order of events and the timing of discoveries" to be preserved, so an unqualified "non-linear structure" would be a rule the model cannot obey alongside it (#400). This paragraph describes what the source material looks like; the render path's copy is bounded the same way in `config/agents/session_doc/narrate/examples_block.md`, and `test_non_linear_allowance_is_scoped_to_the_narrators_inner_life` fails the build if that bound is removed.

Getting the model to match this from a system-prompt description alone wasn't reliable.

**Solution**: few-shot examples, **declared per character in `party.yaml`** — never matched by filename:

- **Shared examples** — `shared_examples:` at the top level of `party.yaml` names the campaign-wide files, shown to every narrator under a `STYLE REFERENCE` block.
- **Per-character examples** — a character's own `examples:` field names theirs, shown only to that character's narration under a stronger `STYLE REFERENCE — {narrator}'s VOICE SPECIFICALLY` block. Its `voice:` field names the voice spec the same way.

**There is no fall-through.** A file nothing declares reaches nobody, and `players check` reports it. The rule this replaced matched a filename stem against a character's first name — a similarity-based identity assertion, which `provenance/identity.py` forbids everywhere else — and it produced five defects (#247, #300, #301, #315, campaigns#175). Its return fails the build: see `tests/test_no_prefix_identity.py`, and CLAUDE.md's "A player is an entity; every other copy of them is rendered".

Start from `docs/cli/player_identity_howto.md` for the task-oriented version (a file nothing declares, a renamed character, a narrator that sounds wrong), and `docs/config/players-isolation.md` for the schema behind it.

The `voice-examples` and `style-examples` skills can generate these from existing campaign narration; the generated file still has to be declared in `party.yaml` before it reaches anyone.

### 5. Handoff continuity

Between scenes, the last line of the previous narration's *prose* is passed as a "handoff" to the next narrator's prompt, so each voice picks up naturally from where the previous one left off — without knowing the full text of the previous section. A trailing apparatus comment is skipped (`session_doc.apparatus.strip_audit_comments`), so an audit record never becomes a continuity anchor — see `specs/022-bundle-narration/contracts/wire-protocol.md` §1 and #396.

For single-scene re-runs (`--scene N`), the handoff is empty; the contrast signal instead comes from sampling the previous narrator's per-character examples (see `extract_contrast_sample` and `PREV_VOICE_CONTRAST_BLOCK`).

### 6. VTT roleplay quote tracking

The VTT contains verbatim roleplay quotes that are higher fidelity than what the LLM summary alone produces. These need to be matched to scenes so the narration is built from the tape's actual speech, not a summary's gloss of it — narration may then adapt that wording per the writing brief's dialogue contract (#410); the match supplies grounded source material for Pass 5, not a verbatim guarantee at render time.

**Solution**: scene-anchored extraction happens at Stage 2 (`scene_extract`), not inside the `sd_narrate` loop. Each `NN_*.md` already pairs `## Scene summary` with `## Verbatim moments`.

### 7. Speaker labels in extractions

VTT speaker labels often include player names in parentheses: `Thorin (Joe)`, `GM (Kostadis)`. These need normalising before they bleed into narration prose.

Normalisation is now Stage 2's responsibility (in `scene_extract`). `scene_extractions/` claims verbatim (`## Verbatim moments`); `scene_extractions_smoothed/` claims voiced (`## Voiced moments`), not exact (#250-R5). `sd_narrate` consumes whichever layer it is pointed at without re-normalising speaker labels either way.
