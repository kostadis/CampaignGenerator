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

`prepare.py` in `20261107-unnamed-identity` is wired to the Curse of the Hags file layout
(`summaries/chapter_enhance_review/unnamed_review_items.json`, `notes/vtt_known_additions.md`).
For another campaign, write the same `payload.json` shape (`{"chapters": {"NN": {chapter,
file, text, questions: [{id, question, reviewer_evidence, canon_candidates}]}}}`), then:

```sh
python experiments/20261107-unnamed-identity/run_models.py --run <dir> \
    --model claude-opus-5-5 --effort medium --arm context --arm question_only
python experiments/20261107-unnamed-identity/evaluate.py --run <dir>
```

**Known defect:** `run_models.py`'s system prompt hard-codes the Curse of the Hags party
(Slerdax, Wukong, Gaxim, Marron/Merrin). On another campaign (todq, 2026-12-04) the model
was told the wrong party. Parameterise the party from `config/party.yaml` before reuse.

**Limit:** the evidence is one chapter. Questions whose answer lives in another chapter
(todq ch 25's "little girl from the Island" is plausibly Elisande of ch 3) come back
`ambiguous`. A cross-chapter arm (search the corpus for the surface's cues, pass the hits)
is the missing piece.

Campaign text, prompts and raw responses stay out of git (`private-runtime/` or a session
scratchpad). Promoting `prepare.py` to a campaign-agnostic CLI is the obvious next step.
