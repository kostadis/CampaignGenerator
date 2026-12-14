# Who is who: identifying unnamed and masked characters

**Use this when** a campaign's chapters or summaries mention someone without a name ("the
birdman", "a peculiar friend in the guard", an untagged line of speech) or with a name the
GM suspects is wrong (Marron/Merrin), and the GM wants to know whether that person is a
known character.

This is where the process lives. It was built as experiments (2026-11-03 to 11-07) and used
for real on Curse of the Hags (57 of 57 proposals approved by the GM). Code and results:

| What | Where |
|---|---|
| Method, protocol, evaluation | `experiments/20261104-provenance-identity-series/` (DESIGN.md, EVALUATION.md) |
| Unnamed people (the usual case) | `experiments/20261107-unnamed-identity/` (`prepare.py`, `run_models.py`, `evaluate.py`, FINDINGS.md) |
| Masked names (which of two names is right) | `experiments/20261107-aasimar-control-resolution/` |
| Real-campaign report, before/after tables | `experiments/20261107-cos-identity-series/README.md` |
| Scale test | `experiments/20261103-identity-scale/` |

Not to be confused with **speaker attribution** (which voice on a recording said a line:
the `speaker-attribution` skill) or with the **entity-triage** skill (is this surface form
a new entity, an alias, or not an entity at all).

## What decision this removes from the GM

None. The model proposes; the GM rules on every identification. A proposal never enters
the chapters, summaries or registry without a ruling (campaigns CLAUDE.md: every name
change is asked).

## The method

1. **Freeze the questions.** One record per unnamed person: chapter, the question as the
   GM will read it, and the exact surface text. Freeze before any model call.
2. **Build the payload per chapter.** The full chapter text, the questions for that
   chapter, and the canon entries (entity registry, `config/party.yaml`, known additions)
   for every name the question mentions. Do **not** send an earlier agent's guess or
   evidence: the model must read the chapter itself.
3. **Two arms, same instructions.**
   - *context*: chapter + question + canon entries.
   - *question only* (control): question + canon entries, no chapter.
   If the control identifies as much as the context arm, the answers come from the
   question's framing, not the text, and are not evidence.
4. **Answer format, per referent:** `same` / `member-of` / `distinct` / `ambiguous`, a
   confidence, and evidence quotes. Every quote must be an **exact substring** of what the
   model was given; `evaluate.py` rejects any that isn't (curly vs straight quotes are the
   usual near-miss).
5. **Model:** `claude-opus-5-5`, effort medium, CampaignGenerator's `claude-code` backend,
   one call per chapter per arm.
6. **Review gate.** Every positive identification becomes a review card: the exact
   before → after text, the model's quoted cues, a guess, and a keep-as-is option. Flag
   proposals that rest on a canon note rather than the chapter text.
7. **Record the rulings** in the campaign's `docs/identity/identity_rulings.yaml`; apply
   approved renames at the origin (bible / source rulings), never in a replica.

## What works and what doesn't

- Works: an untagged line resolved by the reply that follows; self-naming; a role epithet
  ("the rogue", "the barbarian") tied to a named character elsewhere in the chapter.
- The control arm abstains almost entirely when the method is sound.
- "Keep" verdicts from an earlier pass often mean "not enough evidence", not "wrong".
- Forward leaks: an identity established in a *later* chapter is evidence for the GM's
  ruling, but the chapter's own summary must not be rewritten with knowledge it could
  not have (chapter-enhance rule). Say which chapter the evidence comes from.

## Running it on a new campaign

The unnamed-character workflow has been promoted into the campaign-agnostic `who_is_who` CLI
(also reachable via `cg who_is_who` and the CampaignGenerator web UI at `/npcs/who-is-who`;
see `specs/062-who-is-who-cli/`):

```sh
# 1. Freeze campaign party (config/party.yaml), canon (docs/entity_registry.yaml + optional
#    notes/vtt_known_additions.md), single-source chapter texts (summaries/ by default, or
#    explicit --source chapters for docs/chapters/), hashes, and cross-chapter hits:
who_is_who prepare --campaign-dir <campaign> --questions <questions.json> \
    --run <private-run-dir> [--source summaries|chapters]

# 2. Run proposal arms (context, question_only, cross_chapter) through campaignlib.api.client:
who_is_who run --run <private-run-dir> --arm context --arm question_only --arm cross_chapter \
    --backend claude-code --model claude-opus-5-5 --claude-code-effort medium

# 3. Deterministically verify quotes (with curly-quote normalization), forward clues, and control abstention:
who_is_who evaluate --run <private-run-dir>

# 4. Emit review-pages cards (review_items.json + review_map.json; --build-bundle optional):
who_is_who cards --run <private-run-dir>

# 5. After GM adjudication in review-pages, record rulings to docs/identity/identity_rulings.yaml:
who_is_who record --campaign-dir <campaign> --decisions <review-results.json> \
    --map <private-run-dir>/cards/review_map.json
```

**Guardrails enforced by the CLI:**
- `--run` and `cards --out` refuse any git-tracked directory that is not git-ignored (`git_guard`).
- `--source summaries` (default) and `--source chapters` enforce single-source provenance per run with no silent fallback.
- Cross-chapter retrieval is frozen during `prepare` (`pipelines/who_is_who/retrieval.py`), keeping retrieval strictly separate from model invocation (`pipelines/who_is_who/run.py`).
- Any evidence quote from a chapter numbered later than the question's chapter is marked as a forward clue (`has_forward_leak: true`, `summary_rewrite_allowed: false`).
- `who_is_who` never modifies `summaries/`, `docs/chapters/`, or `docs/entity_registry.yaml`; every identification requires an explicit GM ruling.

The original Curse of the Hags prototype scripts remain archived under
`experiments/20261107-unnamed-identity/`.
