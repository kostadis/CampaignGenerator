# Quickstart & Validation Guide: `summary_native epistemic extract` (Slice 2, `#826`)

## 1. Inspect Prompt & Pre-Chapter Verified State Offline (`--dump-only`, `US3`)

```bash
cg summary_native epistemic extract \
  --chapter 20 \
  --campaign-dir /path/to/campaign \
  --dump-only \
  --json
```

Expected result (exit `0`):
- Zero model calls made.
- Writes `system_prompt.txt`, `user_prompt.txt`, and `run.json` under `docs/epistemic/runs/ch020-.../`.
- `docs/epistemic/chapters/ch020.json` is not created, and `cg summary_native epistemic check` exits `0`.

## 2. Extract Candidate Events on Local DGX Spark (`US1`)

```bash
cg summary_native epistemic extract \
  --chapter 20 \
  --campaign-dir /path/to/campaign \
  --backend dgx \
  --endpoint http://192.168.1.147:8001/v1 \
  --model qwen4-35b-a3b-basalt
```

Expected result:
- Writes unlocked `docs/epistemic/chapters/ch020.json` and prints the compact human review sheet.
- `cg summary_native epistemic check --campaign-dir /path/to/campaign` still exits `0` (locked Lean workspace untouched).
- Running `cg summary_native epistemic approve --chapter 20 --campaign-dir /path/to/campaign` locks Chapter 20 cleanly when 0 violations were reported.

## 3. Run Automated Test Suite

```bash
cd /home/kostadis/src/CampaignGenerator-074 && \
PATH="$HOME/.elan/bin:$HOME/.local/bin:$HOME/.cargo/bin:$PATH" \
PYTHONPATH=/home/kostadis/src/CampaignGenerator-074 \
/home/kostadis/.venv/bin/python -m pytest -q \
  tests/test_summary_native_epistemic.py \
  tests/test_summary_native_epistemic_extract.py \
  tests/test_summary_native_no_llm.py \
  tests/test_backend_seam_guardrails.py \
  tests/test_codex_cli_family.py \
  tests/test_retrieve_render_isolation.py \
  tests/test_cg_cli.py \
  tests/test_architecture_doc.py
```
