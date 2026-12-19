# Kanka Publishing & NPC Portraits How-To

**Start here to publish finished campaigns to a unified [Kanka](https://app.kanka.io) world**—including nested chapter Journals, cross-campaign Characters and Players with `@mentions`, Harptos Calendars, and batch-generated NPC portraits.

> **Two Kanka toolsets live in CampaignGenerator—pick the right one:**
>
> | Toolset | Path | Target | Direction & Purpose |
> |---|---|---|---|
> | **Multi-campaign Publisher & Portraits** *(this doc)* | `kanka/` | Hosted `app.kanka.io` (or any Kanka API v1) | One-way publish of `campaigns-public` summaries/dossiers + `campaigns` portraits/calendars into **one unified multi-campaign Kanka world** |
> | **Kanka CE Grounding Bridge** | `pipelines/integrations/kanka/` | Self-hosted Kanka CE (`localhost:8081`) | Two-way `world_state.md` ↔ Kanka sync (`kanka_sync`, `kanka_push`, `kanka_mcp`) for single-campaign GM grounding |

---

## 1. Three-Repository Ownership Model

Code, private campaign assets, and public text are deliberately separated across three sibling repositories:

```text
../
├── CampaignGenerator/kanka/                    # CODE & TOOLING (this repo)
│   ├── sync-to-kanka.py                        # Full world sync (tags, journals, characters, hubs)
│   ├── sync-calendar-to-kanka.py               # Harptos calendar events + multi-day reminders
│   ├── npc_wave_helper.py                      # Batch NPC visual research, portrait optimization, prompt logging, upload & gallery compaction
│   ├── kanka-world.example.yaml                # Sanitized world-config schema reference
│   └── README.md                               # Quickstart
│
├── campaigns/                                  # PRIVATE CAMPAIGN CONFIG, ART & PROMPTS
│   ├── kanka/
│   │   ├── kanka-world.yaml                    # Live unified world config (campaigns, rosters, disambiguations)
│   │   └── npcgen_pool.md                      # Art-direction appearance pool from npcgenerator.com
│   └── <campaign>/notes/
│       ├── art/
│       │   ├── portraits/<slug>.jpg            # Kanka-optimized 512x512 progressive JPEG portraits (~55 KB)
│       │   └── prompts/
│       │       ├── kanka_npc_portraits.yaml    # Machine-readable portrait index + verbatim prompts + MD5s
│       │       └── kanka_npc_portraits.md      # Human-readable prompt log rendered from the YAML
│       └── handouts/
│           ├── player_calendar.json            # Reviewed Harptos player calendar (e.g. stormgiants)
│           └── dated_events.json               # Dated-chapter Harptos feed (e.g. todq)
│
└── campaigns-public/                           # PUBLISHED PUBLIC TEXT (read-only input to Kanka)
    └── <campaign>/
        ├── summaries/*.md                      # Chapter summaries -> Kanka nested Journals
        └── npcs/*.md                           # Public NPC dossiers -> Kanka Characters
```

**Sync state lives outside git** at `~/.local/state/campaigns-public/`:
- `kanka-world-<campaign_id>.json` — Entity IDs, MD5 hashes (bodies, posts, portraits), tags, parent journals, and hubs.
- `kanka-calendar-<campaign_id>.json` — Calendar event & reminder IDs and content signatures.

Every write updates the state JSON immediately, so interrupted runs resume cleanly and re-runs skip unchanged entities via MD5.

---

## 2. Setup & Authentication

All three scripts use PEP 723 inline dependencies via `uv run --script`—no virtualenv activation or manual `pip install` needed.

1. In Kanka, open **Profile → API** and create a Personal Access Token.
2. Export it in your shell or store it in `~/.config/kanka/token` (`chmod 600`):
   ```bash
   export KANKA_TOKEN="eyJ0eXAiOiJKV1Qi..."
   ```
3. Verify auth and look up your numeric Kanka world (`--campaign-id`):
   ```bash
   kanka/sync-to-kanka.py --list-campaigns
   ```

### Path Auto-Detection & Environment Overrides

When `CampaignGenerator`, `campaigns`, and `campaigns-public` sit side-by-side under the same parent folder, every script auto-discovers all three repos. You can override any path via CLI flags or environment variables:

| Setting | CLI Flag | Environment Variable | Default Auto-Detection |
|---|---|---|---|
| Public text repo | `--public-repo` | `CAMPAIGNS_PUBLIC_DIR` | `../campaigns-public` |
| Private campaigns repo | `--campaigns-repo` | `CAMPAIGNS_DIR` | `../campaigns` |
| World config YAML | `--config` | `KANKA_WORLD_CONFIG` | `<campaigns-repo>/kanka/kanka-world.yaml` |
| Kanka world ID | `--campaign-id` | `KANKA_CAMPAIGN_ID` | Required (or `443045` in `npc_wave_helper.py`) |

---

## 3. World Configuration (`campaigns/kanka/kanka-world.yaml`)

One YAML file defines how multiple campaigns merge into a single interconnected Kanka world. See [`kanka/kanka-world.example.yaml`](../../kanka/kanka-world.example.yaml) for a minimal template.

Key sections:

- **`campaigns.<slug>`**:
  - `title`, `order` (chronological sort order for cross-campaign character posts), `color` (Kanka Tag color), `status`, `hub_description`.
  - `player_npc_slugs`: Slugs in `<campaign>/npcs/` that represent Player Characters rather than NPCs (excluded from NPC collection so they aren't duplicated beside `players:`).
  - `players`: Explicit PC roster (`name`, `slug`, `aliases`, `title`, `entry`) published with `type: Player Character`.
- **`disambiguate`**: Maps `"<campaign>/<slug>"` → `"Canonical Display Name"` when two different characters in different campaigns happen to share a name (so they stay separate Kanka entities), whereas recurring figures who share the same canonical name automatically merge into one Kanka Character with per-campaign tags and chronological campaign Posts.

---

## 4. Publishing Campaigns, Chapters & Cast (`sync-to-kanka.py`)

`sync-to-kanka.py` creates or updates four entity groups in order:

1. **Campaign Tags** — One color-coded Kanka Tag per campaign.
2. **Parent Journals & Chapter Summaries** — One parent Journal per campaign, with each `<campaign>/summaries/*.md` nested underneath. With `--scenes-as-post`, `## Summary` goes in the Journal body and `## Scenes` goes into a separate Post on that Journal.
3. **Unified Characters (PCs + NPCs)** — Merges recurring characters across selected campaigns into one Kanka Character, attaches all relevant campaign Tags, uploads portraits matched by `<slug>.{webp,png,jpg}`, and adds per-campaign dossier Posts when a character appears in multiple campaigns. With `--link-mentions`, character names across entries and summaries are auto-linked using Kanka `[entity:ID|text]` syntax.
4. **Campaign Hub Notes** — One landing Note per campaign linking to its Parent Journal, Player Characters, and NPC index.

### Common Commands

```bash
# Always preview first (no API writes)
kanka/sync-to-kanka.py \
  --campaign-id 443045 \
  --campaigns todq,stormgiants \
  --public-repo ../campaigns-public \
  --campaigns-repo ../campaigns \
  --scenes-as-post --link-mentions --dry-run

# Live sync (auto-detects your Kanka account rate limit from /profile)
kanka/sync-to-kanka.py \
  --campaign-id 443045 \
  --campaigns todq,stormgiants \
  --public-repo ../campaigns-public \
  --campaigns-repo ../campaigns \
  --scenes-as-post --link-mentions

# Sync portraits only without touching chapter summaries
kanka/sync-to-kanka.py \
  --campaign-id 443045 \
  --campaigns todq,stormgiants \
  --summaries "todq:__none__;stormgiants:__none__" \
  --public-repo ../campaigns-public \
  --campaigns-repo ../campaigns \
  --scenes-as-post --link-mentions
```

When `--campaigns-repo` is provided, `sync-to-kanka.py` automatically searches `<campaigns-repo>/<camp>/notes/art/portraits/` for every selected campaign. You can also pass extra directories via repeatable `--images-dir <path>` flags (for example, `../campaigns/toee/notes/art/tokens`).

> **Watch out for `--npcs <subset>` on Hub Notes:** Passing `--npcs` filters the character list used to build Campaign Hub Notes, which makes `sync_campaign_hubs` want to drop unfiltered characters from the hub index. For portrait-only updates, omit `--npcs` (or use `npc_wave_helper.py upload`, which updates only character portraits and leaves Hubs untouched).

---

## 5. Syncing Harptos Calendars (`sync-calendar-to-kanka.py`)

Publishes Harptos campaign timelines (`player_calendar.json` or `dated_events.json`) onto a shared Kanka Calendar of Harptos as Events + multi-day Reminders, tagged by campaign and linked back to the corresponding chapter Journals when present in `kanka-world-<id>.json`.

```bash
# Preview Storm Giants calendar sync
kanka/sync-calendar-to-kanka.py \
  --campaign-id 443045 --calendar-id 36825 \
  --campaign stormgiants --campaign-title "Storm Giants" \
  --calendar-json ../campaigns/stormgiants/notes/handouts/player_calendar.json \
  --dry-run

# Live sync (Storm Giants + Tyranny of Dragons dated chapters)
kanka/sync-calendar-to-kanka.py \
  --campaign-id 443045 --calendar-id 36825 \
  --campaign stormgiants --campaign-title "Storm Giants" \
  --calendar-json ../campaigns/stormgiants/notes/handouts/player_calendar.json

kanka/sync-calendar-to-kanka.py \
  --campaign-id 443045 --calendar-id 36825 \
  --campaign todq --campaign-title "Tyranny of Dragons" \
  --calendar-json ../campaigns/todq/notes/handouts/dated_events.json
```

Currently targets **Calendar of Harptos** feeds; it refuses files declaring `system` as `greyhawk`, `days`, or `realms`.

---

## 6. Batch NPC Portrait Pipeline (`npc_wave_helper.py`)

`npc_wave_helper.py` drives large-scale NPC portrait generation across campaigns without hitting Kanka's rate limits or Free-tier storage cap.

### Visual Canon Priority & Prompt Rules

Follow this hierarchy whenever authoring portrait prompts (matching `gm-token-art` conventions):

1. **Campaign summaries & NPC dossiers first** — `npc_wave_helper.py inspect` scans each NPC's `## Identity` block plus appearance sentences from both its dossier and the specific chapter summaries it appears in. Always honor campaign-specific twists (gender, scars, outfits, prosthetic eyes, unusual species) over published defaults.
2. **Official 5e module / Forgotten Realms canon second** — For canonical NPCs (e.g., *Hoard of the Dragon Queen*, *Rise of Tiamat*, *Storm King's Thunder*, *DDEX1: Tyranny in Phlan*), draw physical traits from official module lore.
3. **`campaigns/kanka/npcgen_pool.md` third** — For campaign-original humanoids with no physical description in canon, pull varied physical traits from the `npcgenerator.com` pool as **art direction only** (never write invented physical traits back into NPC dossier Markdown).

**Shared prompt constraints:**
- `1:1` square painterly oil-painting RPG character portrait, centered head-and-shoulders with generous headroom above the head.
- **No proper character names** inside prompts (describe age, ancestry, clothing, gear, expression, and setting instead).
- **No borders, frames, text, or watermarks.**
- **Reuse alias portraits** when the same person has two Kanka entries (e.g., `imperator-uthor` reuses `the-imperator.jpg`; `lord-taern-hornblade` reuses `taern-hornblade.jpg`) for visual continuity.

### Wave Workflow (`inspect` → generate → `upload`)

1. **Inspect the next unillustrated NPCs** (sorted by chapter count, scene count, and name descending; skips PCs, already-uploaded NPCs, and portraits already staged on disk):
   ```bash
   kanka/npc_wave_helper.py inspect --limit 12
   ```
   Keep `--limit` around `12`–`14` so dossier/summary lines don't truncate in terminal output.

2. **Generate portraits** in small parallel batches (e.g. 4–6 at a time) and save a JSON map of `{slug: exact_prompt}` for the wave (e.g. `/tmp/wave14_prompts.json`).

3. **Optimize, stage, log prompts, commit/push, and upload in one command:**
   ```bash
   kanka/npc_wave_helper.py upload --new-only --pacing 2.2 \
     --wave "Wave 14" \
     --stage "worug=/tmp/raw_worug.jpg" \
     --stage "wald=/tmp/raw_wald.jpg" \
     --prompts-json /tmp/wave14_prompts.json \
     --commit "Add Wave 14 Kanka NPC portraits (16 NPCs)"
   ```
   What this does atomically per portrait:
   - Resizes and re-encodes each source image to **`512×512` progressive JPEG (quality 82, ~55 KB)** into `<campaigns-repo>/<camp>/notes/art/portraits/<slug>.jpg` (copying to every campaign that owns that slug for crossover NPCs).
   - Appends metadata (`name`, `entity_id`, `image`, `md5`, `wave`, verbatim `prompt`, `generated_at`) to `<campaigns-repo>/<camp>/notes/art/prompts/kanka_npc_portraits.yaml` and re-renders `kanka_npc_portraits.md`.
   - Commits and pushes those files to `campaigns` (pass `--no-push` to commit locally only).
   - Uploads each changed portrait to Kanka via `client.characters.set_image(eid, path)` (1 API call per portrait, auto-retrying on HTTP 429) and persists `image_md5` to `kanka-world-<id>.json` after every upload.

### Kanka Storage Budget & `compact`

Kanka's **Free tier caps campaign gallery storage at 150 MB (153,600 KB)**:

- Raw `1024×1024` generator JPEGs average **~863 KB** each — hitting 150 MB at only **~171 portraits**.
- `npc_wave_helper.py` optimizes every staged portrait to **`512×512` progressive JPEG (`quality=82`)**, averaging **~55 KB** — fitting **~2,700 portraits** inside 150 MB (~21 MB for 387 NPCs) while staying sharp at Kanka's 40px/250px/300px portrait sizes.
- **Important Kanka API quirk:** Calling `characters.set_image()` uploads a **new** gallery asset and leaves the previous gallery asset behind—it does **not** reclaim storage automatically.

If you ever need to shrink oversized local portraits or reclaim Kanka gallery space from older uploads, run `compact`:

```bash
# Re-encode any >150 KB local portraits, re-upload to Kanka, and delete superseded >200 KB gallery files
kanka/npc_wave_helper.py compact --limit 30 --commit "Optimize NPC portraits to 512x512 web JPEG"

# Run with --limit 0 to process all remaining oversized portraits (takes ~2 API calls per portrait)
kanka/npc_wave_helper.py compact --limit 0 --pacing 2.15
```

---

## 7. Verification & Troubleshooting

### Verify Zero Drift Against Kanka

After finishing a portrait wave or reorganizing files, confirm `sync-to-kanka.py` sees zero pending changes:

```bash
kanka/sync-to-kanka.py \
  --campaign-id 443045 \
  --campaigns todq,stormgiants \
  --public-repo ../campaigns-public \
  --campaigns-repo ../campaigns \
  --summaries "todq:__none__;stormgiants:__none__" \
  --scenes-as-post --link-mentions --dry-run
```

Expected output when completely in sync:
```text
[dry run] Characters: 0 created, 0 updated, 396 unchanged, 0 portrait(s), 0 campaign post(s)
[dry run] Hubs:       0 created, 0 updated, 2 unchanged
```

### Common Errors Decoded

| Error / Symptom | Cause | Fix |
|---|---|---|
| `ValidationError (422): There is not enough storage space ... (storage_full)` | Kanka Free-tier gallery reached 150 MB (usually from >500 KB images or uncleaned replaced images) | Run `kanka/npc_wave_helper.py compact --limit 30` to replace oversized images with ~55 KB 512×512 JPEGs and delete old >200 KB gallery entries |
| `RateLimitError (429)` | Exceeded Kanka's 30 req/min (Free) or 90 req/min (paid) limit | Scripts auto-retry with backoff; keep `--pacing 2.15`–`2.2` on Free tier and avoid running two upload scripts concurrently |
| `Missing KANKA_TOKEN` | Token not exported or not in `~/.config/kanka/token` | Create a Personal Access Token in Kanka (**Profile → API**) and export `KANKA_TOKEN` |
| `Unknown NPC slug` in `npc_wave_helper.py upload` | Slug missing from `--campaigns` or `--public-repo` | Verify `--campaigns` includes the owning campaign and `--public-repo` points to `campaigns-public` |
| Campaign Hub Notes show unexpected updates when testing `--npcs` | `--npcs` narrows the character set passed to `sync_campaign_hubs` | Use `npc_wave_helper.py upload` for portrait-only pushes, or run `sync-to-kanka.py` without `--npcs` |
