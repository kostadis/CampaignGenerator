# World Anvil Sync Tooling (`Boromir v2 API`)

Scripts for syncing published D&D campaign summaries, NPCs, portraits, and timelines from `campaigns-public` + `campaigns` to **World Anvil** using the **Boromir v2** API (`https://www.worldanvil.com/api/external/boromir/`).

## Authentication

World Anvil's Boromir API requires **two** headers on every request:
- `x-application-key` — read from `WORLDANVIL_RAW_APP_KEY` (or `WORLDANVIL_APP_KEY`)
- `x-auth-token` — read from `WORLDANVIL_RAW_AUTH_TOKEN` (or `WORLDANVIL_AUTH_TOKEN`)

## Usage

Always invoke the script directly (it uses `#!/usr/bin/env -S uv run --script`):

```bash
# Smoke test (3 chapters, 3 NPCs, 3 timeline events)
/home/antigravity/kostadis/CampaignGenerator/worldanvil/sync-to-worldanvil.py \
  --world-id 028f1709-b199-4d8b-a1c9-fd8a8b295d76 \
  --campaigns todq \
  --config /home/antigravity/kostadis/campaigns/kanka/kanka-world.yaml \
  --limit-chapters 3 \
  --only-npcs leosin-erlanthar,ontharr-frume,rezmir \
  --limit-events 3
```

## Known Boromir API Limitation: Image Uploads (`PUT /image`)

World Anvil's Boromir v2 API currently marks `PUT /image` as **NYI (Not Yet Implemented)** — calling it returns HTTP 200 with a 0-byte placeholder record (`size: 0, extension: null`).

**Recommended Portrait Workflow:**
1. Bulk drag-and-drop your existing optimized portraits from `kostadis/campaigns/<camp>/notes/art/portraits/*.jpg` into your World Anvil world's **Images** manager in the web UI.
2. Re-run `sync-to-worldanvil.py`: it automatically indexes every image in `POST /world/images` by filename stem (`<slug>`) and attaches the matching image ID to each NPC article's official `portrait` field!
