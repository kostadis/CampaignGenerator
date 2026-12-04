# Validation guide

Run from the repository root with the project test environment active. Use disposable campaigns, reviewed source excerpts and the existing offline model fixtures. Preserve the cited scene identifiers and speaker attribution.

~~~sh
python -m pytest -q tests/test_summary_native_notes.py tests/test_summary_native_extract.py tests/test_summary_native_authority_leaks.py
python -m pytest -q tests/test_summary_native_npc_chunked.py tests/test_summary_native_npc_verify.py tests/test_summary_native_noise.py tests/test_summary_native_review_verification.py tests/test_summary_native_npc_publish.py
~~~

The note and dossier-verifier suites passed 146 tests on the planning baseline. The checks below are acceptance work for implementation.

| Replay | Required comparison |
| --- | --- |
| Storm Giants extraction | For each of the seven cases in SC-001, inject the bad claim and a faithful corrected control through the same extraction entry point. Include both names in the forcecage excerpt. Verify seven drops with an explanation and seven accepted controls with target-bound evidence. Repeat with a valid fact at the wrong scene and a compound note with one invented motive. |
| Downstream grounding | Build, extract and synthesize a disposable range with the false alliance’s sole candidate rejected. Inspect checked JSON, synthesis input and final grounding draft. The drop report alone retains the rejected wording. |
| Count continuity | Draft Manshoon using 068.05, 069.05 and 070.02. Inspect both Identity and Last Observed State. Run controls with uncertain identity, a third unrelated object, an equivalent ordinal, and an explicitly distinct third simulacrum. |
| Existing dossier | Insert “third” in both cited prose sentences while History says “second.” Run npc-verify. Locate both sentences, follow each comparison and confirm advisory-only publication in the disposable campaign. Correct both and reverify. Add a blocking bad citation to an advisory-bearing copy and verify publication refusal. Repeat with a wrong victim and a different event at the same citation. |
| Scope and compatibility | Repeat a case where the only decisive excerpt is withheld from a player. Check notes, counts, reports, prompts and drafts. Exercise a legacy read, a fresh extract, a sibling-cache hit, an interrupted resume and an explicit rechunk. Check revision, stable IDs and prior outputs on failure. |
| Coverage and cost | Compare kept/dropped counts per note kind on representative existing fixtures. Inspect faithful notes newly dropped, including pronoun and paraphrase cases. Record the number of extraction calls and elapsed time by backend. Run the same canned outputs through both backend routes; the checked content and reasons must agree. |

Record the actual source range and which results used seeded model output. Offline replay proves checker and report behavior. Assess changes to generated wording separately on a representative drafting run and retain its output for review.

## Implementation replay

The eight baseline extraction, dossier and review modules passed 368 tests in 26.85 seconds before implementation. At baseline the review adapter surfaced numeric discrepancies, while the CLI did not include the same comparisons in its advisory accounting.

### Grounding notes

The build → extract → campaign-state synthesis replay used reviewed scenes from chapters 029–086 and identical canned model replies for both backend selections. Each route made seven extraction calls, rejected all seven seeded errors as `unsupported-claim`, kept all seven corrected notes with their evidence, and passed only the corrected notes to synthesis. One measured local run took 0.29 seconds for DGX and 0.19 seconds for Claude Code, including build and synthesis. These timings measure the offline paths. Changing withheld GM evidence left player-visible findings, counts, prompts and drafts identical.

| Fixture and note kind | Events | Concluded | Threads | NPC status | World | Party |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| State, kept | 6 | 2 | 4 | 9 | 10 | 4 |
| State, dropped | 1 | 0 | 1 | 0 | 1 | 0 |
| Party/planning, kept | 5 | 1 | 5 | 4 | 4 | 12 |
| Party/planning, dropped | 0 | 0 | 0 | 0 | 0 | 3 |

The original structural checker and the new checker on the corresponding revised fixtures gave the same counts above. The six original drops comprised one outside-chunk citation, one missing thread tag, one missing quotation, two invalid levels and one missing party subject. The revised fixtures explicitly state the evidence their canned responses attach. As a cross-check, pairing those revised attachments with the *original* chapter text lost 24 of 35 state notes and 27 of 31 party notes. Those attachments often quote text absent from the original. Retention on the revised fixtures therefore does not estimate recall on arbitrary prose. The seven corrected real-source controls, plus focused pronoun, admitted-alias and paraphrase controls, passed without adding statements to the source.

### Dossier verification

The seeded Manshoon draft produced one advisory in Identity and one in Last Observed State. Both the review interface and CLI identify the disputed prose and conflicting checked History. Changing both ordinals to the supported value clears both findings. Advisory-only publication, blocking failures, changed checked History, changed cited evidence and restricted same-scene excerpts have separate regressions.

### Locally generated Manshoon prose

The final reducer prompt was replayed with Qwen2.5-7B-Instruct (GGUF Q4_K_M, llama.cpp, temperature 0, seed 42). It received the three checked History bullets from 068.05, 069.05 and 070.02 and the final chapter's evidence from 070.02. The model generated these sentences without any seeded erroneous prose or authored correction:

- **Identity** — “A second simulacrum of Manshoon, identified by his proposal at the obsidian door and his fall into the lava. [ch 069 / 069.05; ch 070 / 070.02]”
- **Last Observed State** — “The second simulacrum of Manshoon was last observed falling into the lava, unable to react to Zalthir's actions. [ch 070 / 070.02]”

There were zero invented third individuals. Elsewhere the model misread the promise of revenge and added a nonexistent manual citation in Relationships. A smaller 1.5B exploratory replay also confused who carried the simulacrum. These runs validate the requested chronology and demonstrate why drafts still go through verification and GM review.

With the synthetic unresolved GM edit, Identity said “it is unclear whether this is a new encounter or a repeat of a previous one.” Last Observed State kept the fall into lava attached to the second simulacrum. With the synthetic distinct edit, Identity explicitly admitted the third arrival and cited the GM ruling. It also erroneously described the original as one of the three simulacra. Last Observed State retained the second copy's fall. The verifier controls for an evidence-backed third, an equivalent ordinal and a number attached to a different group passed.

### Fresh extraction without canned answers

One additional local Qwen2.5-7B-Instruct call (340 seconds on a shared CPU) extracted notes from the original synthetic party/planning chapter 004. The final prompt produced adjacent support lines. The checker kept four notes (two events, one world item and one party fact) and dropped five with `unsupported-claim`. Two drops were unsupported NPC statuses, including a claim that a wounded Daz was dead. One repeated excerpt lacked its offset. One abbreviated actor and one unresolved thread reference also failed comparison. The faithful world-item paraphrase “what became of it” survived with the correct item label and failed with a substituted item. This small-model result measures actual generation on one chapter. The production-backend comparison above measures deterministic checker behavior using canned outputs.

## Final suite

The repository suite (pytest with experiments excluded) collected 11,137 tests across 475 modules. Four shards completed with 10,700 passing, 437 skipped, zero failures and zero errors. The longest shard took 573.47 seconds. Both extraction launcher backend selections exposed the CLI drop report and counts, and dossier review matched CLI findings.
