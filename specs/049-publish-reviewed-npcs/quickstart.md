# Validation guide

Use a disposable campaign fixture with a committed campaign UUID, published baseline and native review material. Use a local bare Git repository as the remote so tests need no network or real credentials. A and B must have separate working directories and Git object stores. Seed seven selected NPCs and an eighth unselected dossier. Record baseline receipt IDs and target bytes. Designate the destination explicitly and commit the generated configuration to the designated branch before testing publication. [Operator setup](../../docs/cli/delta_howto.md#designate-the-npc-publication-branch)

Run the regression, two-clone integration, transport, and frontend tests from the project environment.

```sh
python -m pytest -q tests/test_delta_transfer.py tests/test_delta_npc_e2e.py
python -m pytest -q tests/test_npc_remote_publication.py
python -m pytest -q tests/test_publication_remote_adapter.py tests/test_npc_publication_attempt.py tests/test_delta_parity.py
npm --prefix frontend test -- src/views/grounding/DeltaRun.test.ts
```

| Exercise | Observe |
|---|---|
| Remove access to A before binding, complete native review and publish from B. Repeat with B previously bound. | The remote gains one child commit, seven exact dossiers and their receipts. The eighth dossier is byte-identical. |
| Restore A and publish from its obsolete baseline. Race two distinct requests at the same expected head using a barrier before push. | The stale publisher sees the winning receipt. Exactly one update uses the original head. |
| Advance the remote with an unrelated change, then retry. Repeat with changed source, baseline, draft and selection, individually. | The unrelated edit survives and valid approvals carry forward. Changed inputs require the applicable fresh checks. |
| Lose acknowledgment after acceptance, advance the branch again, restart B and retry. | The original receipt is returned with zero duplicate publications. |
| Deny remote writes or disconnect before push. Change a local target during reconciliation. | No false confirmation. A local edit survives and remote acceptance can be distinguished from local reconciliation. |
| Try a different campaign UUID, an inaccessible root and a readable checkout missing its identity. | Distinct actionable refusals. |
| Repeat confirmation through web, direct CLI and resumed delta run. Hold one selected member. | Identical authority rules. Zero selected dossiers published for a held selection. |

## Recorded verification

All scenarios above ran with disposable bare Git remotes. The offline cases used independent clones with and without an existing transfer binding. Both committed seven verified dossiers and their ordinary receipts together and preserved the eighth dossier. The race, refusal, restart, shallow-history, and dirty-target tests checked the branch and local output bytes directly.

| Command | Result |
|---|---|
| `python -m pytest -q tests/test_delta_transfer.py tests/test_delta_npc_e2e.py tests/test_publication_remote_adapter.py tests/test_npc_publication_attempt.py` | 29 passed. |
| `python -m pytest -o addopts='' -vv tests/test_npc_remote_publication.py tests/test_delta_npc_e2e.py tests/test_delta_fix_round.py tests/test_npc_publication_attempt.py -k 'not http'` | 51 passed, including all 20 non-HTTP remote-publication cases. |
| `python -m pytest -q tests/test_npc_remote_publication.py::test_http_and_cli_share_preview_confirmation_and_receipt tests/test_delta_parity.py` | 7 passed. Real HTTP and CLI returned the same preview, confirmation, and receipt. |
| `python -m pytest -q tests/test_delta_no_llm_in_records.py tests/test_summary_native_no_llm.py tests/test_no_writes_to_authored.py tests/test_delta_receipt.py` | 96 passed, including legacy receipt parsing and publication guards. |
| `python -m pytest -q tests/test_delta_run_resume.py tests/test_delta_partial_outcome.py tests/test_delta_batch_invariance.py` | 19 passed, including interrupted approval, remote acceptance, and local reconciliation. |
| `npm test -- src/views/grounding/DeltaRun.test.ts` and `npm run build` | 19 tests passed and the production build succeeded. Both ran in an isolated frontend copy with lockfile-matched dependencies. |

The monorepo follow-up ran `test_publish_and_recover_across_two_sparse_campaign_checkouts` in
`tests/test_npc_remote_publication.py`. Two sparse-index checkouts published different campaign
directories to one branch. The first recovered its original receipt after the second advanced the
branch. The sibling campaign could neither list nor retry that request. The adapter and journal
tests also verified Unicode paths and compatibility with existing standalone campaign records.
