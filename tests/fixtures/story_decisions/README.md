# A7 skill-facing decision replay

From the CampaignGenerator repository root, run:

```bash
python tests/fixtures/story_decisions/replay_a7.py
```

The script imports the Ch. 62 before fixture and initializes a disposable authority. A committed generations check, an exact passage comparison and a fresh-process retry verify that the resulting views preserve the ruling and the approved wording. The CLI receives the recorded A7 verdict. It receives no expected edits, resulting state or replacement prose. The passage approval in the migration fixture is synthetic because the historical prep stopped before that draft stage.

[A7 proposal](a7-proposal.json) · [historical source inventory](../hillsfar_prep_replay/sources.md) · [migration fixture](../story_migration/README.md)

## What this replay tests

One recorded ruling produces one committed decision and six consistent views. The approved passage is preserved byte-for-byte and one review item calls out the wording that needs GM attention. The retry returns the same receipt and leaves the file tree unchanged. The model issues zero initial file edits and zero corrective re-edits in this case. The targeted tests separately cover stale dependencies, invalid played evidence, competing writes, and interrupted publication or rendering.

The long-term measure is how often the model has to reopen, rewrite or repair campaign files to apply a GM decision, alongside the correctness of the delivered state. A zero count here establishes that the bounded adapter needs no such edits. Quantifying token savings requires an instrumented model run of the relevant workflows.

## Measurement boundaries

Time starts with question preview and ends when the rebuilt output is delivered and its authority status is current. The script counts the CLI calls in this window. Fixture import and initialization are setup. Assertions, a fresh-process retry, and a separate rebuild are post-delivery verification.

One GM question is represented by the recorded answer. There was no live GM interaction, model run, or model token measurement. Zero model-directed path reads and edits describe this bounded replay. CampaignGenerator performs its own disk I/O. The replay harness writes a verdict input in scratch and reads byte digests for verification, separately from the adapter's actions.

The old and new measurements have different scope. The #678 walkthrough counted A4 and A7, file reads and writes, and four subprocesses within one outer invocation. It excluded question preparation and review. This replay covers A7 from preview through committed view delivery, with an additional retry check. The file counts describe the work at each boundary. The different scopes make the wall times unsuitable for a direct comparison.

[Historical baseline](../hillsfar_prep_replay/baseline.md)

## Captured result

| Measure | #678 bounded legacy walkthrough | #680 bounded A7 replay |
| --- | --- | --- |
| Recorded questions represented | 2, A4 and A7 | 1, A7 |
| Live GM decisions | 0 | 0 |
| Model-directed path reads and writes | 11 reads, 5 writes | 0 reads, 0 writes |
| Corrective model re-edits | Unavailable as a separate count | 0 |
| Invocations | 1 outer invocation with 4 move-tool subprocesses | 5 CLI processes through delivery, plus 3 setup and 2 verification calls |
| Output differences | 0 across 8 historical edits | 0 across the ruling and its 6 declared uses |
| Elapsed time | 0.278 seconds, write-back scope | 1.843 seconds, preview-to-current-view scope |
| Model tokens | Unavailable | Unavailable |

The replay committed one generation with one receipt, rebuilt six structured uses, and retained the approved passage byte-for-byte with one open prose review. Reapplying the exact verdict in a fresh process returned the same receipt. It changed no campaign or view file bytes. Rebuilding again produced the same view. See the [captured observations](replay-observations.json).
