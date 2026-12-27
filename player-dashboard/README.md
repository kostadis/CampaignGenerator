# Player Dashboard (HostGator Static Site)

Builds a self-contained, player-safe static dashboard from `kostadis/campaigns` and `kostadis/campaigns-public`, and deploys it to a HostGator Blank Site over SFTP.

## What It Publishes (Player-Safe Only)
For each campaign (`toee`, `Phandalin`, `out-of-the-abyss`, `obelisk`, `Hillsfar`):
1. **Summary** — latest session summary + chapter archive (`campaigns-public/<campaign>/summaries/`)
2. **Quest Log** — in-character player logs (`notes/handouts/*-log*.md`, excluding `*-gm-notes.md`, critiques, and drafts)
3. **Comic Strip** — comic strips (`*comic*.png`), web-optimized JPEG with click-to-zoom lightbox
4. **Player Maps** — player-safe maps only (`*player*.png`, `*map*.png`, strictly excluding `*_gm.*` and `*preview*`)
5. **NPC Sidekicks** — interactive HTML sheets (`notes/companions/*.html`, `notes/handouts/*/index.html`) and Markdown sidekick handouts (`*sidekick*.md`, `*companion*.md`)
6. **Treasure** — party purse & loot ledger from `docs/treasure/ledger.json` / `ledger.md` (`gm-treasure` format)
7. **Quick Links** — `player_calendar.html`, World Anvil, and Kanka

## Build & Deploy Commands

### 1. Build the static site
```bash
./player-dashboard/build-dashboard.py \
  --campaigns-repo /path/to/campaigns \
  --public-repo /path/to/campaigns-public \
  --out ./dist
```

### 2. Deploy to HostGator via FTPS (default, port 21) or SFTP (port 2222)
```bash
export HOSTGATOR_HOST="adventures.kostadis.com"
export HOSTGATOR_USER="your_ftp_user"
export HOSTGATOR_PASSWORD="your_ftp_password"

# Optional: preview what will upload first
./player-dashboard/deploy-hostgator.py --dist ./dist --dry-run

# Upload over FTPS (default, port 21, remote dir "/")
./player-dashboard/deploy-hostgator.py --dist ./dist

# Or upload over SFTP (main cPanel SSH account, port 2222)
# HOSTGATOR_PROTOCOL=sftp HOSTGATOR_REMOTE_DIR="/home/user/public_html/players" \
#   ./player-dashboard/deploy-hostgator.py --dist ./dist
```
