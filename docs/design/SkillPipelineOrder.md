# Skill pipeline order — post-recording

Companion to [TheFlow.md](TheFlow.md), which describes the whole loop end to end
(prep → session → memoir → grounding → next prep). This doc covers **one
segment** of it in detail: the ordering of the Codex/Claude skills and CLIs that run
between a finished recording and an assembled session document, and *why each
one sits where it does*.

`TheFlow.md` was written against the older monolithic `session_doc.py`
(Pass 1–5, `quote_ledger.py`, the `QuotePicker` UI). The chain below is the
current split-CLI pipeline (`sd_plan` / `sd_narrate`), with upstream cleanup,
reviewed dialogue editing, and final voice/consistency checks. Where the two
disagree on post-recording ordering, this document is authoritative.

**This is the single statement of the order.** A skill names its immediate
neighbours and links here; it does not keep its own copy of the chain. Copies
drift: before 2026-09-25, `speaker-attribution` and `transcript-rebuild` each
carried a diagram that went straight from the spell pass to extraction with no
`/staged-consistency` at all, and a run that followed one of them skipped phase
0. When the order changes, change it here, then check the neighbour lines in
the skills that moved.

Skills live **outside this repo**. Codex sources are in
`~/src/mytools/dotfiles/codex/skills/`, linked through `~/.codex/skills/`;
Claude sources are in the sibling `dotfiles/claude/skills/` collection.
`dialogue-edit` is a Codex skill. `[ ]` marks an optional pass, not automatic
execution; every editing pass retains its own human checkpoint.

## The order

```
recording (.m4a) + transcripts (Zoom VTT, gmassist VTT, Descript export)
  → transcript front end — pick what the transcripts need (see below):
      [ /audio-to-vtt ]         ← Zoom speakers/timing right, words wrong
      [ /transcript-rebuild ]   ← timings right OR speakers right, not both
      /speaker-attribution      ← shared mic, or voice-profile names known wrong
        (no audio at all: /speaker-attribution-text instead)
  → /vtt-spell-pass            ← on the UNLABELLED tape
  → sd_sense_check             ← GM reviews exact cues; regenerate after approval
  → approved speaker mapping  ← re-apply to the corrected .cleaned.vtt
  → /staged-consistency  phase 0   ← on gm-assist.md (the gmassist export),
                                    BEFORE enhancing: it is the spec the
                                    enhancement renders from
  → enhance_summary (/enhance-summary) → session-summary.md
  → /staged-consistency  phase 1   ← on session-summary.md
  → [ /remove-recap ]      ← scene list + summary prose, before extraction
  → /scene-extract
  → /session-summary-consistency   ← quote-level garbles in the extractions
  → /staged-consistency  phase 2   ← canon, on the corrected extractions
  → /voice-smooth
  → [ /no-mech ]           ← mechanics, before narration
  → sd_plan
  → sd_narrate             ← continue using the existing UI
  → GM review of narration
  → [ /scrub ]            ← residual cleanup, if needed
  → [ /dialogue-edit ]    ← exact proposals → per-scene GM rulings → derived revision
  → /voice-critic         ← inspect the actual selected edited revision
  → /staged-consistency  phase 3, on that same selected narration
  → GM selects/promotes final scene versions
  → assemble
```

**Drivers and one-shots are not steps.** `/session-doc-run` is a *driver*: it
walks this chain (it builds the display-name VTT and any session-local
`players.yaml` override that `/scene-extract` needs) and must stop at every
`/staged-consistency` phase and every optional skill above rather than skipping
between CLIs. `/consistency-check` is the one-shot checker that
`/staged-consistency` runs at each boundary; use it alone only for an ad-hoc
document. `/gmassist-precheck` (enhance_summary + one consistency check) is
**superseded by `/staged-consistency` phase 0/1** and is not part of the order.

**No recording at all** is a separate branch, not a shortened version of this
one. `/chapter-summarise` (compress) or `/chapter-enhance` (expand into the
full gmassist schema) builds `session-summary.md` from the chapter prose. There
is no tape, so nothing from `/audio-to-vtt` through `/scene-extract` applies.

## The organising principle

> **Fix the input. Don't clean the output.**

Every skill above is placed at the earliest point where the defect it targets
becomes *visible* and the artifact it edits is still *cheap*. Two consequences
follow, and they are the reason the order is not arbitrary:

1. **`/scrub` is the fallback, not the plan.** It repairs mechanical residue that
   reached the narration. Everything that can be removed upstream should be, and
   `/scrub` should find less every session it runs.
2. **Upstream defects get more expensive downstream.** A defect removed before
   `/scene-extract` costs nothing downstream. The same defect removed after
   `sd_narrate` costs a re-narration, and — if it changes the scene count — a
   re-plan and a full renumber.

Dialogue editing needs the context created by narration: it is deliberately
after `sd_narrate`. It improves how retained speech reads in the scene through
reviewed exact edits, without re-running the narrator. Source errors discovered
there are carried back to their owning stage rather than repaired by invented
dialogue.

This is the design principle from `TheFlow.md` ("never feed an LLM's output to
another LLM without human review") applied to *sequencing* rather than to
review gates: each skill is a human checkpoint, so putting a checkpoint late
means an LLM consumed unreviewed input in the meantime.

## Why each position

| Step | Why here |
|---|---|
| `/audio-to-vtt` | Only when Zoom's per-speaker labels and cue timing are reliable (separate microphones) but its words are not. Re-transcribes each cue group on the Spark with campaign vocabulary, keeping Zoom's boundaries. Must come before the spell pass, which then reads the better text. |
| `/transcript-rebuild` | Only for the split-brain case: one file has real timings, another has real speakers, neither has both. Rebuilds one transcript before anything is attributed or spelled. If the names are reliable and only the timeline is wrong, this is the step — not `/speaker-attribution`. |
| `/speaker-attribution` | Must precede `/scene-extract`. Attribution is inherited by every quote, extraction and narration downstream, and nothing further along re-checks speaker identity. Running it after means re-extracting. Its labels are **short player names**; display-name mapping is `/session-doc-run`'s job. With no audio, `/speaker-attribution-text` produces inferred labels instead, each marked as an inference. |
| `/vtt-spell-pass` | After attribution, before `/staged-consistency` phase 0 and `enhance_summary`, so every LLM stage reads corrected names. Run it on the **unlabelled** tape, never the `.speakers.vtt`: the glossary's player→PC rows would rewrite the speaker labels themselves (626 `Kostadis:` → `GM:` on OOTA ch02), which breaks the display-name mapping downstream. It writes `transcript_corrections.yaml` and generates the `.cleaned.vtt`; then re-apply the approved speaker mapping to the cleaned text (same turns, same approved names) to get the labelled cleaned tape. |
| `sd_sense_check` | After the spell pass and before Stage 0 or enhancement. Scan the effective cue text, review findings, record approved edits, and regenerate with `sd_corrections apply` before re-applying the approved speaker mapping. |
| `/staged-consistency` phase 0 | Checks `gm-assist.md` (the gmassist export, whatever its filename) **before** it is enhanced. It is the structural spec `enhance_summary` renders from, so a fix made here is carried into the enhanced summary instead of being re-derived after it. OOTA ch48: phase 0 found 12 issues, then phase 1 found 6 on a document three times longer. Supersedes `/gmassist-precheck`. |
| `enhance_summary` | Produces `session-summary.md` from the phase-0-reviewed gm-assist plus the cleaned VTT, including the `## Scenes` list that drives extraction. `/enhance-summary` is the skill that runs the CLI and verifies its quotes. |
| `/staged-consistency` phase 1 | Checks the enhanced summary **while it is still cheap**, before the scene structure is used; phase 1 is where the scene list gets its human sign-off. It must also confirm that phase 0's rulings survived the enhancement: on OOTA ch02 the enhancement re-introduced two overruled readings (a flattery credited from diarization labels, and Gracklstugh as a derro city). |
| **`/remove-recap`** | After the scene list is verified (Stage 0/1 can still move boundaries) and **before `/scene-extract`**, so no extraction, consistency, or smoothing budget is spent on the previous chapter. |
| `/scene-extract` | Needs a verified scene structure and a resolved speaker map. |
| `/session-summary-consistency` | Straight after extraction: fixes transcription garbles and unclear phrasing inside the verbatim quote blocks, with GM approval per correction. It runs before phase 2 so the canon check reads corrected quotes, not garbles it would misreport. |
| `/staged-consistency` phase 2 | The per-scene quote layer is the one that silently re-injects errors into the narrator. This is the highest-leverage check in the chain. |
| `/voice-smooth` | Renders verbatim quotes readable and in-voice, into a derived `scene_extractions_smoothed/`. Must run *after* the consistency pass — smoothing a garbled quote produces a fluent mistake, which is much harder to catch than a garbled one. |
| **`/no-mech`** | After smoothing (so it operates on the layer narration actually reads) and **before `sd_narrate`**, so the narrator never has to convert a die roll into prose. |
| `sd_plan` | Assigns narrators to scenes. Numbers sections by directory order — see the renumbering hazard below. |
| `sd_narrate` | Renders through the existing UI or CLI, using the selected reviewed smoothed extraction. Dialogue-edit changes neither its prompt nor its configuration. |
| `/scrub` | Residual cleanup when needed. Complete it before dialogue editing and voice fixes: a later scrub regeneration can discard downstream edits. |
| **`/dialogue-edit`** | After narration and any intended scrub pass, before final voice critique. Read the full scene, propose exact supported dialogue edits, obtain per-scene GM rulings, and write a separate revision. |
| `/voice-critic` | Review the actual approved revision for narrator/prose drift and register problems. Supply original scene identity and run provenance; do not accidentally critique an older raw/scrubbed file. |
| `/staged-consistency` phase 3 | Final consistency review names the same selected narration version. Missing events and source errors are carried to their owning stage. |
| GM promotion | Explicitly choose final reviewed scene versions for assembly. A dialogue-edit candidate or revision is not automatically collected. |
| `assemble` | Existing collection prefers `<scene>.scrubbed.md` per scene, falling back to raw `.md`. Confirm it selects the GM-approved final versions; the skill adds no new collection rule. |

## Placement details

The remove-recap and no-mech placements were established by the *obelisk*
chapter 10 pipeline run. Dialogue editing adds the later narration-context
checkpoint described below.

### `/remove-recap` — before `/scene-extract`

A recorded session opens with the GM recapping the previous chapter. Narrated
again, the campaign gets the same events twice, in two chapters.

**Three surfaces carry the recap, and cutting the scene fixes only one:**

| # | Surface | Effect if left |
|---|---|---|
| 1 | the recap **scene** in `## Scenes` | narrated as this chapter's opening |
| 2 | the **`## Summary` prose** in `session-summary.md` | the chapter's summary retells the previous chapter |
| 3 | the **enhanced-summary file** (same prose) | **worst**: it is `sd_narrate`'s positional *recap* argument, so it is framing context in every scene's prompt and can bleed into any of them |

On obelisk ch10 all three were live: the summary's first three paragraphs are
chapter 8, and chapter 10 does not begin until *"With the party still at the
Miner's Exchange…"* One insertion point, before extraction, catches all three.

**The recap is not reliably redundant.** Three things die if it is cut blind:
GM asides that deliver new canon while recapping (ch10's recap is where the
party learns the sword is named Talon); *this* chapter's bookkeeping announced
at the top (a level-up and a subclass); and beats the previous chapter's record
genuinely missed — which is a gap upstream, not licence to keep the recap.

### `/no-mech` — before `sd_narrate`

Removes the quotes that are the table operating the game — die rolls, DCs,
virtual-tabletop and quest-log operation, rules Q&A, session scheduling — from
the smoothed extractions.

The classifier is *who is being spoken to*, not "is this mechanical":
in-character speech and GM read-aloud description are kept; GM-to-player-as-player
is cut.

**What it buys is room, not correctness.** On obelisk ch10, `/scrub` finished
with zero mechanical residue in any of the eight narrated scenes — by its own
standard the session was clean. Two of those scenes were nevertheless built from
extractions that were almost entirely table operation, which `sd_narrate` had
quietly converted to prose. Removing the mechanics upstream and re-narrating
produced *visibly better* prose: with die rolls gone from its input the narrator
stopped spending budget on conversion and spent it on character.

It also prevents a hard failure the audit hatch cannot be relied on to catch.
`sd_narrate` does write `<!-- table-speech reclassified: … -->` when it
reclassifies a mislabelled span (#396), but that is a best-effort record of the
calls it *did* make, not a detector. On ch10 scene 02 — a scene that was
*entirely* mechanical — it produced no hatch at all, and the tooling reached the
page as in-fiction dialogue: `"Quest log."` and `"I cannot see your pointer."`
narrated as things a character said aloud. Removing the mechanics upstream is
what stops that. The hatch is the review queue for whatever survives.

### `/dialogue-edit` — after narration, before final `/voice-critic`

The answer to “after no-mech or before voice-critic?” is **both**, with
narration between no-mech and dialogue-edit:

`voice-smooth → no-mech → UI narration → scrub if needed → dialogue-edit → voice-critic`.

no-mech removes table operation from the smoothed extraction. Dialogue-edit
uses the finished prose: it can join fragments, clarify a source-supported
utterance, or reduce accidental repetition while retaining cadence, uncertainty,
speaker identity, and inner narration. Meaningful pauses and separate speakers'
agreement are not automatically disposable.

The Codex skill lives at
`~/src/mytools/dotfiles/codex/skills/dialogue-edit/SKILL.md`. It runs in the
conversation, using approach B's editorial guidance and review-derived cadence
safeguards from CG #387 / campaigns PR #232. Its deterministic helper freezes
exact proposals and applies actual GM approvals. It adds no CG command or UI button.

**Continue narrating through the UI.** Single-scene and bundled generation now
share the accepted narration-v1 writing brief in
[`writing_brief.md`](../../config/agents/session_doc/narrate/writing_brief.md).
It applies across campaigns, with their declared voice and genre references.
The brief governs quotation selection, scene construction, knowledge boundaries,
and prose mode; references supply diction, cadence, register, and tense.
Dialogue-edit remains the subsequent GM-reviewed editing pass using approach B.

The generation brief comes from campaigns PR #232's archived
[`narration_v1.md`](https://github.com/kostadis/campaigns/blob/0355cdd28179650cf11ecb4435e4841fbe61d54c/experiments/sd-narrate/prompts/narration_v1.md).
Its seven writing paragraphs carry two changed clauses. v1 opened by
mandating **present tense**; CG's brief defers tense to the campaign genre
reference instead (#395). Out-of-the-abyss and toee both mandate first-person
**past** across an existing bible; a shared brief declared to outrank them would
have flipped both campaigns on their next `sd_narrate` run. Present tense remains
the default when a campaign supplies no genre reference.

The second changed clause is the dialogue paragraph. #408 ruled narration to be
campaign fan fiction — accurate events, world facts, discoveries, decisions, and
knowledge boundaries, but only *recognizable* rather than transcribed dialogue —
and #410 replaced `writing_brief.md`'s verbatim-preservation clause with #408's
preferred Version B adaptation contract: dialogue is editable dramatic material,
so joining fragments, completing a clear thought, trimming filler, and
paraphrasing are licensed, provided speaker intent, characteristic diction, and
meaningful hesitation survive the edit. The ruling needed a doctrinal fix first:
constitution Principle IV bound exactness universally, so licensing adaptation
in the brief would have read as a violation rather than as compliance. #409
supplied that fix at v2.0.0, scoping IV to what
an artifact *declares* (`session_doc/io.py`'s `CLAIM_VERBATIM` / `CLAIM_VOICED` /
`CLAIM_NONE`); narration declares nothing, so adapting wording is compliant,
while traceability stays universal. #410 then applied the ratified text. Neither
ruling moves the fabrication floor: adapting the wording of an exchange that
happened and inventing one that did not are different acts, and the brief still
forbids the second outright. #397 — filed correctly against the narration
prompt's then-current verbatim clause — is closed working-as-designed; the
collision it caught between doctrine and prompt is the one #408–#410 resolved.

The output instruction retains CG's existing heading-free scene bodies
(assembly supplies headings) and bundle transport markers. Legacy word
targets, mandatory inclusion of every quote, and prose-mode speaker guessing
no longer compete with v1. CG also drops v1's
blanket ban on an audit: the narrowly scoped table-speech hatch lives in its own
[`audit_hatch.md`](../../config/agents/session_doc/narrate/audit_hatch.md) block
and reaches every narration mode (#396), because the reclassification judgment
it records survived into the brief's sixth paragraph — and a judgment with no
review queue is an LLM scope decision with no human checkpoint. The hatch covers
mislabelled attribution only; the brief's licensed omission of incidental filler
is ordinary editorial work and is never logged there (#386). The #223
anti-normalization rule — never alter, inside a quoted line, the name a
character used, since a nickname, a title, or the wrong name is part of what
the line reveals about the speaker — gets the same treatment: it now lives in
its own [`name_fidelity.md`](../../config/agents/session_doc/narrate/name_fidelity.md)
block reaching every narration mode, rather than riding along behind an
`if npc_roster:` guard where it vanished entirely for a campaign with no alias
map (#411). Existing narration files remain as generated; future Narrate runs
use the shared brief.

Each scene follows read → propose → GM review in chat or the shared standalone
page → apply exact approved changes → read the result and check adjacent seams.
Outputs live under `<session>/dialogue_edit/<scene-run>/`, outside active
narration inputs. The original remains intact. `dialogue_edit.sources.yaml`
records selected sources, decisions, revisions, and unresolved work. No
candidate is silently promoted into assembly.

Pass the exact approved revision to voice-critic with its original scene
identity, original `.knobs.json` location when available, and declared reference
provenance. Do not fabricate a new generation record for an edited scene.
The critic's prose scans often exclude dialogue: its report is not proof that
paraphrased dialogue is verbatim or faithful. The source review and GM ruling
carry that responsibility.

An early critique can diagnose systemic voice problems before local editing.
The final critique still follows the last approved edit; repeat affected checks
if further edits follow. If no-mech, scrub, or narration is rerun afterward,
reconcile the changed inputs and review revised proposals instead of replaying
stale edits.

## The renumbering hazard

`sd_plan` numbers plan sections by directory order. **Removing a scene shifts
every index after it**, invalidating `plan.md`, every `--scene N` invocation, and
every `session_doc_scene_NN_*.md` filename already in `narration/`.

This is why `/remove-recap` belongs before extraction. Run after `sd_narrate`, it
costs a re-plan and a re-narration of *every* scene, not just the one removed.

Related, and easy to miss: **re-narrating any single scene changes the seams
around it.** The narrator sometimes opens a scene by echoing the previous scene's
closing sentence, so regenerating a scene can silently drop an echo its neighbour
relied on — or render the echo as *quoted dialogue*, making a character appear to
speak the previous narrator's prose aloud. Walk the seams after any re-narration.

## Relationship to `scrub_mechanics.py`

`TheFlow.md` step G5 ("strip mechanical language") is `scrub_mechanics.py`, wired
to the **Scrub** button in the Session Doc Editor: one LLM call with a filter
prompt and no review step. That is *LLM extracts → LLM decides scope → LLM
renders*, which the design principle forbids, and it has already gone wrong —
the bundled prompt treated in-world magic as mechanical residue and rewrote spell
names into euphemisms (issue #151).

`/no-mech` and `/scrub` are the propose → review → apply replacements, at the two
different layers (input and output). Neither touches `scrub_mechanics.py`; wiring
the editor's button to the reviewed flow is a CG-side change and remains open.

## What never moves

Regardless of ordering, two layers are immutable:

- **The VTT** is the permanent record of what was said.
- **`scene_extractions/`** is the verbatim extraction of it.

Every skill above that edits anything edits a *derived* layer —
`scene_extractions_smoothed/`, `plan.md`, `narration/`, or the scene list. A
recap *was* said; table mechanics *were* said. Removing them from the chapter is
an editorial decision about the document, never a claim about the tape.
