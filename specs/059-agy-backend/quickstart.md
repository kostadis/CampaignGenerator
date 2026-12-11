# Quickstart Validation Guide: Antigravity CLI Backend (`059-agy-backend`)

**Worktree**: `/home/kostadis/src/CampaignGenerator/worktrees/059-agy-backend` (`059-agy-backend`)
**Important**: Always run `pytest` with `PYTHONPATH="$PWD"` in this worktree so imports resolve to the worktree rather than the main checkout's editable install.

---

## 1. Automated Unit & Contract Suite (No Live LLM Calls)

```bash
cd /home/kostadis/src/CampaignGenerator/worktrees/059-agy-backend
PYTHONPATH="$PWD" /home/kostadis/.venv/bin/pytest \
  tests/test_agy_cli_backend.py \
  tests/test_agy_cli_family.py \
  tests/test_agy_effort_config.py \
  tests/test_agy_effort_ui.py \
  tests/test_polish_agy.py \
  tests/test_codex_cli_backend.py \
  tests/test_codex_cli_family.py \
  tests/test_claude_code_backend.py \
  tests/test_claude_code_effort.py \
  tests/test_selection*.py \
  tests/test_backend_seam_guardrails.py \
  tests/test_batch_flag_uniformity.py \
  tests/test_no_credential_gate.py \
  tests/test_max_tokens_disposition.py \
  -v
```

**Expected outcome**: All tests pass with 0 failures, proving:
- Shared vocabulary & model compatibility (`compatible(model, "agy")`, legacy default omission).
- Isolation (temp `cwd`, `--disable-slash-commands`, `--sandbox`, session-only deny-all `--settings`, stripped metered API keys, temp-dir cleanup on error/timeout).
- All failure paths (`FileNotFoundError`, auth failure, non-zero exit with partial output, timeout, empty response, invalid/mismatched `--agy-effort`, `--batch` refusal) fail loudly with zero fallback.
- Application-brokered polish loop (`brokered_messages` via `--json-schema` + `structured_output`) executes only declared in-memory edits.
- Complete CLI-family inventory parity and server/UI selection parity.
- Zero regression across `anthropic`, `dgx`, `openrouter`, `claude-code`, and `codex-cli`.

---

## 2. Frontend Build & Type/Test Verification

```bash
cd /home/kostadis/src/CampaignGenerator/worktrees/059-agy-backend/frontend
npm run build
```

**Expected outcome**: Clean TypeScript + Vite build with `'agy'` and `agy_effort` wired across `AppSidebar`, `SelectionPanel`, `BackendModelPicker`, and all backend-aware views.

---

## 3. Manual Smoke Check Against Live `agy` CLI (Optional, Keyless)

With `ANTHROPIC_API_KEY` unset and `agy` authenticated:

```bash
cd /home/kostadis/src/CampaignGenerator/worktrees/059-agy-backend
env -u ANTHROPIC_API_KEY -u OPENAI_API_KEY -u GEMINI_API_KEY \
  PYTHONPATH="$PWD" /home/kostadis/.venv/bin/python -c '
from campaignlib.api.client import make_client, call_api
client = make_client(backend="agy", model_override="gemini-4-neon-low", agy_effort="low", agy_effort_source="explicit")
out = call_api(client, "Reply concisely.", "Respond with the single word OK.", model="claude-sonnet-4-6", max_tokens=64)
print("OUT:", repr(out))
print("IDENTITY:", client.last_run_identity.as_dict())
'
```

**Expected outcome**:
- Prints `Antigravity run: model=gemini-4-neon-low (explicit); agy_effort=low (explicit); max_tokens=64 IGNORED (agy print mode exposes no output-token limit)`.
- Prints `OUT: 'OK'` (or `'OK\n'`).
- `last_run_identity` truthfully records `backend="agy"`, `model="gemini-4-neon-low"`, `model_source="explicit"`, `agy_effort="low"`, `agy_effort_source="explicit"`, `agy_effort_override=True`, `max_tokens_effect="ignored"`.

---

## 4. Fast-Fail Refusal Smoke Checks

```bash
cd /home/kostadis/src/CampaignGenerator/worktrees/059-agy-backend
# 1. Effort paired with wrong backend -> refused before launch
PYTHONPATH="$PWD" /home/kostadis/.venv/bin/python -m pipelines.summary_native.cli \
  --help | grep -E "agy|agy-effort"
# 2. --batch with --backend agy -> refused before launch
PYTHONPATH="$PWD" /home/kostadis/.venv/bin/python -c '
import argparse
from campaignlib.api.client import add_backend_args, client_from_args
p = argparse.ArgumentParser(); add_backend_args(p)
try:
    client_from_args(p.parse_args(["--backend", "agy", "--batch"]))
except SystemExit as e:
    print("REFUSED:", e)
'
```
