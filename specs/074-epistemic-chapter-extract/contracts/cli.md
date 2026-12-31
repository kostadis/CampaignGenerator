# CLI Contract: `summary_native epistemic extract` (Slice 2, `#826`)

## Invocation & Flags

```bash
cg summary_native epistemic extract \
  --chapter N \
  [--summary PATH] \
  [--summaries-dir DIR] \
  [--force] \
  [--dump-only] \
  [--max-tokens TOKENS] \
  [--model MODEL] \
  [--backend BACKEND ...] \
  [--campaign-dir DIR] \
  [--config PATH] \
  [--json]
```

### Options
- `--chapter N` (required, positive integer): chapter number to extract (Principle X: explicit single-chapter selection).
- `--summary PATH` (optional): explicit path to the chapter summary `.md` file (overrides `--summaries-dir` lookup).
- `--summaries-dir DIR` (optional): directory containing structured chapter summaries (default: `<campaign-dir>/docs/summaries`).
- `--force` (optional): overwrite an existing **unlocked** `docs/epistemic/chapters/chNNN.json` (never overwrites an already-locked chapter).
- `--dump-only` (optional): write prompts and `run.json` to `docs/epistemic/runs/<run_id>/` and exit `0` without calling any model or modifying `docs/epistemic/chapters/`.
- `--max-tokens TOKENS` (optional, positive integer, default `4096`): maximum output tokens for the extraction call.
- `--model MODEL` (optional, `default=None`): model identifier, resolved via `campaignlib.api.client.resolve_cli_model(args, DEFAULT_MODEL)`.
- Shared backend options via `campaignlib.add_backend_args(parser, default_backend=None)`: `--backend`, `--endpoint`, `--batch`, `--codex-reasoning-effort`, `--claude-code-effort`, `--claude-code-thinking` / `--no-claude-code-thinking`, `--agy-effort`.
- Common workspace/output flags: `--campaign-dir DIR`, `--config PATH`, `--json`.

---

## Exit Codes

Matches `summary_native` exit-code conventions:
- `0`: Extraction succeeded with **zero** Lean 4 kernel violations (or `--dump-only` succeeded). `docs/epistemic/chapters/chNNN.json` is written unlocked and ready for `epistemic approve --chapter N`.
- `1`: Domain violation:
  - `EPISTEMIC_VIOLATION`: Candidate `chNNN.json` is schema-valid and saved unlocked for GM inspection/editing, but Lean 4 `collectViolations` reported one or more continuity violations (all listed on the review sheet / JSON `data.violations`).
  - `EPISTEMIC_LOCK_TAMPERED` / `EPISTEMIC_LOCK_MISSING`: Pre-flight ledger integrity check failed before any model call.
- `2`: Precondition / usage refusal (before any model call):
  - `EPISTEMIC_NOT_INITIALIZED`, `EPISTEMIC_CHAPTER_ALREADY_LOCKED`, `EPISTEMIC_CANDIDATE_EXISTS` (unlocked `chNNN.json` exists without `--force`), `EPISTEMIC_SUMMARY_NOT_FOUND`, `EPISTEMIC_SUMMARY_AMBIGUOUS`, `EPISTEMIC_CONFIG_ERROR`, `EPISTEMIC_TOOLCHAIN_MISSING`, `EPISTEMIC_SYMLINK_FORBIDDEN`.
- `4`: Model execution or model-output schema/vocabulary failure (`EPISTEMIC_MODEL_CALL_FAILED`, `EPISTEMIC_MODEL_OUTPUT_INVALID`):
  - Raw response is saved in `docs/epistemic/runs/<run_id>/raw_response.txt`, and `docs/epistemic/chapters/chNNN.json` is left untouched.

---

## Human Review Sheet Format (stdout on `0` / stdout+stderr on `1`, when `--json` is omitted)

```text
Epistemic Review Sheet — Chapter 020
Summary:  docs/summaries/020-session-blood-money-clean-gold-and-fine-wine.md
Backend:  dgx / qwen4-35b-a3b-basalt
Artifact: docs/epistemic/chapters/ch020.json (UNLOCKED — awaiting GM approval)

Candidate Events (3):
  1. [020.01] revealed   Valphine -> Vukradin : kaella_offered_deal
  2. [020.02] discovered Valphine : temple_funded_by_kaella_blood_money
  3. [020.02] deceived   Harbin Wester -> Vukradin : temple_funded_by_kaella_blood_money ("a donation made by the community")

Lean 4 Kernel Check: PASS (0 violations across chapters [16, 17, 19, 20])

Proposed New Secrets (1 — advisory only; not in secrets.yaml):
  - sridar_seeks_planar_artifacts [020.07] (allow_direct_discovery: false, initial_knowers: [Sridar])
    Summary: Sridar the Collector is hunting planar rift artifacts around Neverwinter Wood.

Next step:
  Review docs/epistemic/chapters/ch020.json for omissions, then lock with:
    cg summary_native epistemic approve --chapter 20
```
