# Transcript corrections — how to actually use it

> Task-oriented walkthrough for the GM. The ruling behind it is **R4** in
> [`docs/design/ExtractionContract_proposal.md`](../design/ExtractionContract_proposal.md)
> (issue #250). This page is the operator's manual.

## What changed, and why you should care

A session has two transcripts: `*.transcript.vtt` straight from Zoom, and
`*.transcript.cleaned.vtt`, which is the one everything downstream reads.

Until now the cleaned one was **hand-edited, by a model, with no record**. On
Phandalin ch46 that came to **74 substitutions** nobody could enumerate. Most
were fine — `Blueberry` → `Brewbarry`, `Cryovane` → `Cryovain`,
`sir Kaelin` → `Ser Kaelen`. Two were not:

| cue | tape said | cleaned says | |
|---|---|---|---|
| 168, 206, 414 | `Brynn and Giles` / `Brennan Giles` | `… Slipper-Shine` | a surname nobody spoke, added three times |
| 215 | `the Telosians have been defeated` | `the Talosian have been defeated` | spelling fixed, grammar broken |

Neither was reviewable, because nothing listed the edits. Every quote-verbatim
guarantee in the pipeline is measured against this file.

**Now the cleaned tape is generated.** The raw file is the archive and is never
written. `transcript_corrections.yaml` is the record. `sd_corrections` turns
one into the other.

---

## Step 0 — capture what is already there

Do this **once per session that already has a hand-edited `.cleaned.vtt`**:

```bash
cd ~/Phandalin/Phandalin/summaries/20260623
sd_corrections import --dir .
```

That diffs raw against cleaned and writes one entry per differing cue:

```yaml
- id: cue-0168
  cue: 168
  was: 'Kostadis Roussos: Alright, Brynn and Giles are actually in the temple, so let''s just put them where they belong.'
  now: 'Kostadis Roussos: Alright, Brynn and Giles Slipper-Shine are actually in the temple, so let''s just put them where they belong.'
  recorded: 2026-08-10
  verified: false
  note: reverse-engineered from an already-edited transcript; not reviewed
```

**Every imported entry lands `verified: false`, and that is correct, not a
bug.** Nobody reviewed these when they were made — that is the entire reason
the import exists. `--verified` exists but do not reach for it unless you have
genuinely read all of them.

Then read the file and fix it. Deleting an entry is how you *revert* an edit:
drop `cue-0168` and the next `apply` puts `Brynn and Giles` back the way it was
spoken.

---

## Step 1 — regenerate

```bash
sd_corrections apply --dir .
```

Reads raw + record, writes `*.transcript.cleaned.vtt`. Deterministic: running
it twice produces identical bytes, so nothing downstream sees a spurious
change. `--dry-run` reports without writing.

**It is all-or-nothing.** If any correction no longer fits the tape, nothing is
written and every failure is named. A half-repaired tape is worse than an
unrepaired one, because the record then describes a file that does not exist.

---

## Step 2 — check, whenever you like. It is free

```bash
sd_corrections check --dir .
```

Calls no model, writes nothing, and answers two separate questions:

| | question | what a failure means |
|---|---|---|
| **complete** | are all the cleaned tape's cues explained by the record? | somebody edited the tape without writing it down |
| **current** | is the file on disk what `apply` would write? | just run `apply` — header-only staleness is **not** a finding |

It also lists the unreviewed backlog. That is a to-do list, not an error.

Exit codes: `0` nothing to report, `1` findings, `2` could not run.

---

## Adding a correction by hand

This is the normal case once a session is imported. Say
`sd_verify_quotes` flagged a span and you traced it to cue 224:

```yaml
- id: cue-0224-lathander
  cue: 224
  was: 'Gary Young: I mean, the town has been protected by the strength of the pandemic.'
  now: 'Gary Young: I mean, the town has been protected by the strength of Lathander.'
  recorded: 2026-08-11
  verified: true
  note: Zoom misheard Lathander; the tape reads it correctly 10x elsewhere.
```

Then `sd_corrections apply --dir .`.

**`was` must match the cue exactly**, speaker prefix included. That is checked
on every apply, and it is the property that makes the record self-invalidating:
if the raw tape is ever replaced, a correction written for the old one fails
loudly instead of pasting yesterday's repair over today's words.

**One entry per cue.** Two corrections on one cue are refused — the second's
`was` describes a tape the first already changed, so which wins would depend on
file order.

---

## Where `/vtt-spell-pass` fits

The spell pass is how you get *dozens* of these entries without writing each by
hand. It is the bulk route to the same record: it clusters unknown proper nouns,
puts each cluster to you, and maintains the campaign-wide glossary at
`<campaign>/notes/vtt_transcription_corrections.md`.

**It does not write the cleaned tape.** It writes a *candidate* to scratch, and
you import the diff:

```bash
# the skill's Phase 5 — note the scratch output
python ~/.claude/skills/vtt-spell-pass/apply_replacements.py \
  --vtt 20260623.transcript.vtt \
  --glossary ~/campaigns/Phandalin/notes/vtt_transcription_corrections.md \
  --output "$SCRATCH/candidate.cleaned.vtt"

# the skill's Phase 7 — the diff becomes reviewable entries
sd_corrections import --dir . \
  --raw 20260623.transcript.vtt \
  --edited "$SCRATCH/candidate.cleaned.vtt" \
  --record "$SCRATCH/proposed.yaml"

# review → merge into ./transcript_corrections.yaml → then apply + check
```

`apply_replacements.py` requires `--output`, has no `--in-place`, and refuses
outright to write a `.cleaned.vtt` that a record in that directory claims. So
the collision fails loudly instead of producing a tape whose edits nothing
enumerates — which is exactly how ch46's 74 got there.

Two divisions of labour worth keeping straight:

| | glossary | this record |
|---|---|---|
| scope | campaign-wide, every future transcript | one tape, one cue each |
| must be safe applied blind? | **yes** | no — a cue-scoped entry can hold what no rule could |
| holds | the approved *rules* | the approved *results* |

That second row is why the skill stopped hand-editing the tape for one-offs.
`Embrace → Fembris` can't be a glossary row (it would corrupt "corrosive
embrace") and used to be applied as a direct edit; as a record entry pinned to
one cue it is both safe and auditable.

**Merging into an existing record is a hand-merge.** `import --force`
overwrites, discarding your notes and every `verified: true` you set. Import to
a scratch path and merge the entries you want.

**Imported entries land `verified: false` even though you approved the
clusters.** The import captures whatever differs — including a substitution some
glossary row made in a cue nobody looked at. Flip `verified` per entry against
your own answers, and delete rather than approve any cue you didn't rule on.

---

## Check for ordinary-word mishearings before enhancement

After the spell pass, use `cg sd_sense_check scan --dir "$session"` or **Transcript sense check** in the Session Doc Editor. Supply `--skip-before SECONDS` or `--session-trims FILE` when play has a declared start. The scan reports its scope and any candidates it could not assess.

Open the printed JSON report and review each cue against the transcript or recording. Save a decisions JSON with `schema_version: 1`, the report's `report_id`, and a `decisions` list. Each entry names a `finding_id` and an action. Use `accept` for the suggested wording, `replace` with exact span edits for different wording, `keep` to retain the cue, or `defer` for later review. Approvals include the `reviewer` and an ISO `reviewed_at` date. The report and decision format are described in the [CLI contract](../../specs/066-transcript-sense-check/contracts/cli-and-editor.md).

```bash
cg sd_sense_check record --dir "$session" --report "$report" --decisions "$decisions" --dry-run
cg sd_sense_check record --dir "$session" --report "$report" --decisions "$decisions"
cg sd_corrections apply --dir "$session"
```

Recording validates the complete prospective correction record before writing it. Regeneration reads that record and writes the cleaned VTT. Re-apply the approved speaker mapping before enhancement if the session uses a labeled derivative.

## Things that will bite you

**Cue index, not file line.** A correction that adds a header shifts every line
number in the document and moves no cue index at all. If `check` says a cue "is
not in the transcript (it has 1,244 cues)", you probably pasted a line number.

**The generated NOTE header is not yours.** `apply` rewrites it every time and
strips the one it wrote last. Author notes elsewhere in the file are preserved;
a prose block explaining your edits is now redundant, because the record
explains them better.

**Line endings become LF.** Raw Zoom tapes are CRLF. The generator normalises
and says so in the header — a declared change rather than the silent one the
hand-edited files were already making.

**Nothing here calls a model.** Deciding *which* mishearings deserve fixing is
a scope decision, and the whole point of #250 is that the pipeline does not
make those. `sd_corrections` applies what you wrote down.

---

## Troubleshooting

| message | what it means |
|---|---|
| `cue N does not say what \`was\` claims` | The record is stale, or you edited raw. Compare the two texts it prints; usually the fix is updating `was`. |
| `cue N is not in <file> (it has M cues) — a file line number, perhaps?` | Exactly that. |
| `the two transcripts do not carry the same cue indices` | `import` refuses to pair positionally — one file is not an edit of the other. Check you passed the right pair. A `prepare_input.py --filtered-output`/`--dedup-output` copy will always fail this: it drops cues, so it can never be recorded. Use those for scanning only. |
| `expected exactly one non-.cleaned .vtt in <dir>, found 2` | An `audio-to-vtt` run left `<stem>.transcript.retranscribed.vtt` beside the original. Auto-detection won't guess — pass `--raw`. Whichever raw you name is what the record is written against, and it decides which `.cleaned.vtt` `apply` produces. |
| `transcript ... is already a .cleaned.vtt` | Point `transcript:` at the raw archive. The cleaned file is output. |
| `N cue(s) ... are NOT explained by the record` | Someone hand-edited the generated file. `import --force` captures it, `apply` discards it. Read the diff before choosing. |
| `generated NOTE line contains a colon` | An internal guard. `vtt_voice_compare` has no NOTE rule and would read that line as dialogue. |
