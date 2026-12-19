# Kanka Publisher & Portrait Tooling

Reusable scripts for mirroring published campaign summaries, NPC dossiers, calendars, and portraits into **one interconnected Kanka world** (shared recurring cast, nested campaign books, cross-campaign `@mentions`, and Harptos calendars).

> For the full operator manual (world config schema, portrait canon rules, Kanka Free-tier 150 MB storage compaction, and troubleshooting), see [`docs/cli/kanka_publishing_howto.md`](../docs/cli/kanka_publishing_howto.md).

## Repository Split

- **Code & tooling** live here in `CampaignGenerator/kanka/`:
  - `sync-to-kanka.py` — Syncs Campaign Tags, nested Parent Journals + chapter summaries, unified Players/NPCs (with portrait uploads and per-campaign Posts on recurring figures), and Campaign Hub Notes.
  - `sync-calendar-to-kanka.py` — Syncs Harptos `player_calendar.json` / `dated_events.json` files onto a shared Kanka Calendar of Harptos as Events + multi-day Reminders.
  - `npc_wave_helper.py` — Batch research & portrait pipeline (`inspect`, `upload`, `compact`): scans dossier & summary visual cues, optimizes portraits to crisp `512×512` progressive JPEGs (~55 KB, fitting 1,000+ NPCs inside Kanka's 150 MB Free tier), logs verbatim generation prompts, commits/pushes to `campaigns`, and uploads to Kanka.
  - `kanka-world.example.yaml` — Schema template for `kanka-world.yaml`.
- **Campaign-specific data, images, and prompts** live in `kostadis/campaigns`:
  - `kanka/kanka-world.yaml` — Live world configuration (campaign list, tag colors, chronology, player rosters, cross-campaign disambiguations).
  - `kanka/npcgen_pool.md` — Art-direction pool collected from `npcgenerator.com` for physically unspecified humanoids.
  - `<campaign>/notes/art/portraits/<slug>.jpg` — Optimized `512×512` NPC portraits.
  - `<campaign>/notes/art/prompts/kanka_npc_portraits.{yaml,md}` — Portrait index and verbatim generation prompts.
  - `<campaign>/notes/handouts/player_calendar.json` (or `dated_events.json`) — Harptos calendar feeds.
- **Published public text** lives in `kostadis/campaigns-public` (`<campaign>/summaries/`, `<campaign>/npcs/`).

## Setup

Create a Personal Access Token in Kanka (**Profile → API**) and export it (or save it to `~/.config/kanka/token` with `chmod 600`):

```bash
export KANKA_TOKEN="..."
kanka/sync-to-kanka.py --list-campaigns
```

All scripts use `uv run --script` with PEP 723 inline dependencies—no manual virtualenv setup required.

## Usage

### 1. Full Kanka World Sync

```bash
# Dry-run preview (auto-discovers sibling ../campaigns-public and ../campaigns)
kanka/sync-to-kanka.py \
  --campaign-id 443045 \
  --campaigns todq,stormgiants \
  --public-repo ../campaigns-public \
  --campaigns-repo ../campaigns \
  --scenes-as-post --link-mentions --dry-run

# Live sync (idempotent; safe to resume)
kanka/sync-to-kanka.py \
  --campaign-id 443045 \
  --campaigns todq,stormgiants \
  --public-repo ../campaigns-public \
  --campaigns-repo ../campaigns \
  --scenes-as-post --link-mentions
```

### 2. Calendar Sync

```bash
kanka/sync-calendar-to-kanka.py \
  --campaign-id 443045 --calendar-id 36825 \
  --campaign stormgiants --campaign-title "Storm Giants" \
  --calendar-json ../campaigns/stormgiants/notes/handouts/player_calendar.json

kanka/sync-calendar-to-kanka.py \
  --campaign-id 443045 --calendar-id 36825 \
  --campaign todq --campaign-title "Tyranny of Dragons" \
  --calendar-json ../campaigns/todq/notes/handouts/dated_events.json
```

### 3. Batch NPC Portrait Pipeline

```bash
# Inspect next unillustrated NPCs with Identity + dossier/summary visual cues
kanka/npc_wave_helper.py inspect --limit 12

# Optimize, stage into campaigns/<camp>/notes/art/portraits/, log prompts, commit & upload
kanka/npc_wave_helper.py upload --new-only \
  --wave "Wave 14" \
  --stage "worug=/path/to/raw_worug.jpg" \
  --prompts-json /path/to/wave14_prompts.json \
  --commit "Add Wave 14 Kanka NPC portraits"

# Shrink any >150 KB portraits and clean up superseded >200 KB gallery originals on Kanka
kanka/npc_wave_helper.py compact --limit 0
```

## Notes

- **Idempotent & crash-safe:** Local sync state lives outside git at `~/.local/state/campaigns-public/kanka-world-<id>.json` and `~/.local/state/campaigns-public/kanka-calendar-<id>.json`.
- **Rate limits:** Kanka allows **30 req/min** on Free accounts and **90 req/min** on paid tiers. Scripts auto-pace and retry on HTTP 429.
- **Storage budget:** Kanka Free tier caps gallery storage at **150 MB**. Optimizing portraits to `512×512` progressive JPEG (`q=82`, ~55 KB each) keeps 387 NPCs around ~21 MB total.
