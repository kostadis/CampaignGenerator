# Quickstart: Epistemic Prep Queries & Live Trial Workflow (`075`)

## Prerequisites

- Lean `v4.37.1` / Lake `5.0.0` installed (`~/.elan/bin/lake`)
- An initialized campaign epistemic ledger (`cg summary_native epistemic init --campaign-dir <campaign-dir>`) with curated `docs/epistemic/secrets.yaml` and one or more approved chapters (`epistemic extract` + `epistemic approve`).

## 1. Verified Session-Prep Queries

```bash
# Who knows a specific secret, who was lied to, and which factions have internal asymmetries?
cg summary_native epistemic query \
  --campaign-dir ~/phandalin/Phandalin \
  --secret temple_funded_by_kaella_blood_money

# What does one PC or NPC know (and what active false beliefs do they hold)?
cg summary_native epistemic query \
  --campaign-dir ~/phandalin/Phandalin \
  --actor Vukradin

# Faction knowledge rollup & internal faction asymmetries (accepts "The Party" or any faction)
cg summary_native epistemic query \
  --campaign-dir ~/phandalin/Phandalin \
  --faction "The Party"

# Full campaign Secret x Faction Markdown prep matrix (or add --json for structured JSON)
cg summary_native epistemic query \
  --campaign-dir ~/phandalin/Phandalin \
  --matrix
```

## 2. Previewing Unapproved Chapter Drafts (`--allow-unapproved`)

After running `epistemic extract --chapter 20` (before running `epistemic approve --chapter 20`), default `epistemic query` refuses with `EPISTEMIC_UNAPPROVED_CHAPTERS` (`exit 1`) so unapproved drafts never masquerade as verified canon. Pass `--allow-unapproved` to inspect a non-mutating preview:

```bash
cg summary_native epistemic query \
  --campaign-dir ~/phandalin/Phandalin \
  --faction "The Party" \
  --allow-unapproved
```

## 3. Automated Test Verification

```bash
PATH="$HOME/.elan/bin:$HOME/.local/bin:$HOME/.cargo/bin:$PATH" \
PYTHONPATH=/home/kostadis/src/CampaignGenerator-075 \
/home/kostadis/.venv/bin/python -m pytest \
  tests/test_summary_native_epistemic.py \
  tests/test_summary_native_epistemic_extract.py \
  tests/test_summary_native_epistemic_query.py \
  tests/test_summary_native_no_llm.py \
  tests/test_cg_cli.py \
  tests/test_architecture_doc.py -q
```
