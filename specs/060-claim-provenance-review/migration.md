# Migration: checked notes and held status-bearing notes

Principle XIII requires a migration document for any change in the shape or meaning of state on disk. This feature makes two such changes. Neither needs a separate migration CLI: the first is handled by an existing command that makes no model call, and the second is an announced behaviour change.

## 1. `*.checked.json` gains `check_revision` (PR 1)

**What changed.** Every checked chunk records the extraction-check rules it was checked under, as `check_revision: 4`. Chunks written before this feature were checked under the retired meaning rules and have no such field.

**Affected.** Ranges extracted with the `@support` grammar (`support_revision: 3`). On this machine there are two:

- Out of the Abyss ch002–080;
- Hillsfar ch061–063.

Legacy ranges (no `support_revision`) are unaffected and stay readable.

**What happens if nothing is run.** `synth`, `annotate`, `thread-propose` and the delta readers refuse the range with exit 2, naming the command below. Nothing is read under the old rules, and nothing is silently upgraded.

**Command** (no model call; it does not need the original run's flags):

```bash
summary_native extract --since N --until M --dump-only
```

It re-checks each chunk's cached raw output and rewrites its `checked.json`. A chunk that now keeps nothing is reported, and the command exits 3. A normal `extract` run re-extracts only that chunk.

**Verify.**

- `grep -L '"check_revision": 4' docs/summary_native/chNNN-MMM/state/notes/*.checked.json` prints nothing.
- The command printed "no model call".

## 2. Status-bearing notes are held until reviewed (PR 2)

**What changed.** A status row's values, and a thread note's tag, take effect only with a `SUPPORTED` verdict from the adopted reviewer or a GM acceptance (clarification Q2). Until then:

- a status row renders `Unknown`, `—`, `—`, keeping its place in the NPC's order;
- a `[RESOLVED]` or `[ABANDONED]` note does not close its thread;
- the note's text reaches no prompt.

Notes judged not supported are held the same way, and prose notes judged not supported are withheld. This applies to every range, including legacy ranges carried from before spec 053.

**Affected.** Every campaign with summary-native grounding drafts: Out of the Abyss, Hillsfar, toee, obelisk and Phandalin. Published documents in `docs/` are not touched. Only the next `synth` changes. The `grounding-refresh` skill (outside this repo) needs a review step before its tables are useful again; that is tracked separately.

**What happens if nothing is run.**

- The next `synth` builds the NPC status section with every status `Unknown` and no thread closed by a note.
- Prose sections are unaffected (Q3).
- `synth` prints the held counts and the review command.

**Prerequisite.** An eligible reviewer configuration (`summary_native note-review-eval`, research R15). Its backend and model must differ from the extraction run's (FR-020).

**Command.**

```bash
summary_native note-review --since N --until M [--backend … --model …]
```

Verdicts are kept campaign-wide, so reviewing a longer range later re-judges only new notes.

**Verify.**

- `summary_native note-review-report --since N --until M` shows zero `no verdict` and zero `not judged`.
- The next `synth` prints `0 status rows … held` apart from notes in the GM queue.

## Operator docs

`docs/cli/summary_native_howto.md` gains:

- a "Review notes" step between extract and synth;
- both migrations above;
- the line `synth` prints after loading notes;
- the evaluation and eligibility step;
- how to rule on a queued note.
