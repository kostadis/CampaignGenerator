#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = [
#     "httpx>=0.27",
#     "markdown>=3.7",
#     "python-kanka>=2.6",
#     "PyYAML>=6.0",
# ]
# ///
"""Mirror campaigns from campaigns-public into ONE interconnected Kanka world.

Architecture (all 10 campaigns inside a single Kanka campaign):
  - 1 color-coded Kanka Tag per campaign (defined in kanka/kanka-world.yaml)
  - 1 Parent Journal per campaign, with chapter summaries nested under it via
    parent_id (so Kanka's Nested view shows clean campaign books, not 568 rows)
  - Unified Characters across campaigns:
      * Single-campaign NPCs/PCs keep their dossier in the main entry
      * Multi-campaign recurring figures (e.g. Blagothkus, Sandesyl Morgia,
        Rezmir across ToDQ + Storm Giants) become ONE Character carrying every
        campaign's Tag, one portrait, a cross-campaign overview, and one Kanka
        Post per campaign in chronological order
      * Same-name different individuals (e.g. Ezra in Hillsfar vs. ToDQ) stay
        separate via disambiguate in kanka/kanka-world.yaml
  - 1 Campaign Hub Note per campaign linking to its Parent Journal, filtered
    Cast, Party, and shared crossover figures (ready to pin on the Dashboard)
  - Automatic [entity:ID|text] mentions across summaries and Character posts

Auth:
  Set KANKA_TOKEN in your environment (Profile > API in Kanka), or save it to
  ~/.config/kanka/token (chmod 600).

Usage:
  kanka/sync-to-kanka.py --list-campaigns
  kanka/sync-to-kanka.py --campaign-id 443045 --campaigns stormgiants,todq --dry-run
  kanka/sync-to-kanka.py --campaign-id 443045 --campaigns stormgiants,todq \\
      --scenes-as-post --link-mentions
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

import httpx
import markdown
import yaml
from kanka import KankaClient

def _default_public_repo() -> Path:
    env = os.environ.get("CAMPAIGNS_PUBLIC_DIR")
    if env:
        return Path(env).expanduser()
    here = Path(__file__).resolve().parent.parent
    # If running from CampaignGenerator/kanka, prefer sibling ../campaigns-public
    if (here.parent / "campaigns-public").is_dir():
        return here.parent / "campaigns-public"
    return here


def _default_campaigns_repo() -> Path | None:
    env = os.environ.get("CAMPAIGNS_DIR")
    if env:
        return Path(env).expanduser()
    here = Path(__file__).resolve().parent.parent
    if (here.parent / "campaigns").is_dir():
        return here.parent / "campaigns"
    return None


def _default_config(campaigns_repo: Path | None, public_repo: Path) -> Path:
    env = os.environ.get("KANKA_WORLD_CONFIG")
    if env:
        return Path(env).expanduser()
    candidates = []
    if campaigns_repo:
        candidates.append(campaigns_repo / "kanka" / "kanka-world.yaml")
    candidates.extend([
        public_repo / "kanka" / "kanka-world.yaml",
        Path(__file__).resolve().parent / "kanka-world.yaml",
    ])
    for cand in candidates:
        if cand.exists():
            return cand
    return candidates[0]


REPO = _default_public_repo()
DEFAULT_CAMPAIGNS_REPO = _default_campaigns_repo()
DEFAULT_CONFIG = _default_config(DEFAULT_CAMPAIGNS_REPO, REPO)
STATE_DIR = Path.home() / ".local" / "state" / "campaigns-public"
TOKEN_FILE = Path.home() / ".config" / "kanka" / "token"
IMAGE_EXTS = (".webp", ".png", ".jpg", ".jpeg")

ISO_DATE_RE = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")
PROVENANCE_PAREN_RE = re.compile(r"\s*\(from `docs/arcs/calendar\.md`[^)]*\)\s*$")
LEADING_COMMENT_RE = re.compile(r"^\s*<!--.*?-->\s*", re.DOTALL)


def load_token() -> str:
    token = os.environ.get("KANKA_TOKEN", "").strip()
    if not token and TOKEN_FILE.exists():
        token = TOKEN_FILE.read_text().strip()
    if not token:
        sys.exit(
            "Missing KANKA_TOKEN.\n"
            "Create a Personal Access Token in Kanka (Profile > API) and either:\n"
            "  export KANKA_TOKEN='...'\n"
            f"  or save it to {TOKEN_FILE}"
        )
    return token


def list_kanka_campaigns(token: str) -> None:
    headers = {"Accept": "application/json", "Authorization": f"Bearer {token}"}
    resp = httpx.get(f"{KankaClient.BASE_URL}/campaigns", headers=headers, timeout=30.0)
    resp.raise_for_status()
    campaigns = resp.json().get("data", [])
    if not campaigns:
        print("No Kanka campaigns found for this token.")
        return
    print(f"Found {len(campaigns)} Kanka campaign(s):")
    for c in campaigns:
        print(f"  {c['id']:>8}  {c['name']}  ({c.get('visibility', 'unknown')})")


def md_to_html(text: str) -> str:
    return markdown.markdown(text.strip(), extensions=["extra", "sane_lists"])


def md5_bytes(data: bytes) -> str:
    return hashlib.md5(data).hexdigest()


def slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def parse_selector(spec: str | None) -> dict[str, list[str]]:
    """Parse 'campA:item1,item2;campB:item3' into {camp: [items]}."""
    out: dict[str, list[str]] = {}
    if not spec:
        return out
    for part in spec.split(";"):
        part = part.strip()
        if not part:
            continue
        if ":" not in part:
            sys.exit(f"Invalid selector segment (expected campaign:a,b): {part!r}")
        camp, items = part.split(":", 1)
        out[camp.strip()] = [x.strip() for x in items.split(",") if x.strip()]
    return out


def parse_summary(path: Path) -> dict[str, Any]:
    raw = path.read_text(encoding="utf-8")
    lines = raw.splitlines()

    title = path.stem
    body_start = 0
    for i, line in enumerate(lines):
        if line.startswith("# "):
            title = line[2:].strip()
            body_start = i + 1
            break

    rest = lines[body_start:]
    date_display: str | None = None
    iso_date: str | None = None
    cleaned_rest: list[str] = []
    date_found = False
    for line in rest:
        if not date_found and line.startswith("Date:"):
            raw_date = line[len("Date:") :].strip()
            date_found = True
            if raw_date.lower() != "not stated":
                m = ISO_DATE_RE.search(raw_date)
                if m:
                    iso_date = m.group(1)
                date_display = PROVENANCE_PAREN_RE.sub("", raw_date).strip()
            continue
        cleaned_rest.append(line)

    body_md = "\n".join(cleaned_rest).strip()
    summary_md = body_md
    scenes_md: str | None = None
    scenes_match = re.search(r"^##\s+Scenes\s*$", body_md, flags=re.MULTILINE)
    if scenes_match:
        summary_md = body_md[: scenes_match.start()].strip()
        scenes_md = body_md[scenes_match.end() :].strip()

    summary_prose = re.sub(r"^##\s+Summary\s*\n+", "", summary_md).strip()
    header_html = f"<p><em>Date: {date_display}</em></p>\n" if date_display else ""
    summary_html = header_html + md_to_html(summary_prose)
    scenes_html = md_to_html(scenes_md) if scenes_md else None
    combined_html = summary_html
    if scenes_html:
        combined_html += "\n<hr>\n<h2>Scenes</h2>\n" + scenes_html

    return {
        "name": title,
        "iso_date": iso_date,
        "date_display": date_display,
        "summary_html": summary_html,
        "scenes_html": scenes_html,
        "combined_html": combined_html,
        "md5": md5_bytes(raw.encode("utf-8")),
    }


def parse_npc(path: Path, *, canonical_name_override: str | None = None) -> dict[str, Any]:
    raw = path.read_text(encoding="utf-8")
    text = LEADING_COMMENT_RE.sub("", raw, count=1)

    meta: dict[str, Any] = {}
    body = text
    if text.startswith("---\n"):
        end = text.find("\n---\n", 4)
        if end != -1:
            meta = yaml.safe_load(text[4:end]) or {}
            body = text[end + 5 :].strip()

    name = canonical_name_override or str(meta.get("subject") or path.stem.replace("-", " ").title())
    aliases = [
        str(a).strip()
        for a in (meta.get("aliases_used") or [])
        if str(a).strip() and str(a).strip().lower() != name.lower()
    ]

    bits: list[str] = []
    if meta.get("first_seen") is not None:
        bits.append(f"First seen: Ch. {meta['first_seen']}")
    if meta.get("last_seen") is not None:
        bits.append(f"Last seen: Ch. {meta['last_seen']}")
    chapters = meta.get("chapters") or []
    if chapters:
        bits.append("Chapters: " + ", ".join(str(c) for c in chapters))

    banner = f"<p><em>{' · '.join(bits)}</em></p>\n" if bits else ""
    html = banner + md_to_html(body)

    # First sentence of ## Identity for cross-campaign overview snippets.
    m_id = re.search(r"##\s+Identity\s*\n+([^\n]+)", body)
    blurb = m_id.group(1).lstrip("-* ").strip() if m_id else ""
    blurb = re.sub(r"\s*\[[^\]]+\]", "", blurb).strip()

    return {
        "slug": path.stem,
        "name": name,
        "aliases": aliases,
        "chapters": chapters,
        "first_seen": meta.get("first_seen"),
        "last_seen": meta.get("last_seen"),
        "blurb": blurb,
        "html": html,
        "md5": md5_bytes(raw.encode("utf-8")),
    }


def find_image(slugs: list[str], images_dirs: list[Path]) -> Path | None:
    if not images_dirs:
        return None
    stems: list[str] = []
    for s in slugs:
        for variant in (s, s.replace("-", "_"), s.replace("_", "-")):
            if variant not in stems:
                stems.append(variant)
    for d in images_dirs:
        if not d.is_dir():
            continue
        for stem in stems:
            for ext in IMAGE_EXTS:
                p = d / f"{stem}{ext}"
                if p.is_file():
                    return p
    return None


def load_state(path: Path) -> dict[str, Any]:
    if path.exists():
        data = json.loads(path.read_text(encoding="utf-8"))
        for k in ("tags", "parent_journals", "hubs", "characters", "summaries"):
            data.setdefault(k, {})
        return data
    return {"tags": {}, "parent_journals": {}, "hubs": {}, "characters": {}, "summaries": {}}


def save_state(path: Path, state: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def list_all(manager) -> list[Any]:
    items: list[Any] = []
    page = 1
    while True:
        batch = manager.list(page=page, limit=100)
        items.extend(batch)
        if not manager.has_next_page:
            break
        page += 1
    return items


class Pacer:
    def __init__(self, delay: float):
        self.delay = max(0.0, delay)
        self.last = 0.0

    def wait(self) -> None:
        if self.delay <= 0:
            return
        now = time.monotonic()
        remaining = self.delay - (now - self.last)
        if remaining > 0:
            time.sleep(remaining)
        self.last = time.monotonic()


def link_mentions(html: str, mention_map: dict[str, int], *, skip_entity_id: int | None = None) -> str:
    """Replace unambiguous character names in HTML text nodes with [entity:ID|text]."""
    if not mention_map:
        return html
    terms = [
        (term, eid)
        for term, eid in mention_map.items()
        if eid != skip_entity_id and len(term) >= 3
    ]
    if not terms:
        return html
    terms.sort(key=lambda t: len(t[0]), reverse=True)
    lookup = {term.lower(): eid for term, eid in terms}
    pattern = re.compile(
        r"(?<!\w)(" + "|".join(re.escape(term) for term, _ in terms) + r")(?!\w)",
        flags=re.IGNORECASE,
    )

    def repl(m: re.Match[str]) -> str:
        text = m.group(1)
        eid = lookup.get(text.lower())
        return f"[entity:{eid}|{text}]" if eid else text

    parts = re.split(r"(<[^>]+>)", html)
    for i in range(0, len(parts), 2):
        sub = re.split(r"(\[entity:[^\]]+\])", parts[i])
        for j in range(0, len(sub), 2):
            sub[j] = pattern.sub(repl, sub[j])
        parts[i] = "".join(sub)
    return "".join(parts)


def ensure_campaign_tags(
    selected: list[str],
    cfg: dict[str, Any],
    client: KankaClient | None,
    state: dict[str, Any],
    state_path: Path,
    *,
    dry_run: bool,
    pacer: Pacer,
) -> dict[str, int]:
    """Ensure every selected campaign has a color-coded Tag in Kanka."""
    existing: dict[str, Any] = {}
    if client and not dry_run:
        for t in list_all(client.tags):
            existing[t.name.lower()] = t

    tag_ids: dict[str, int] = {}
    t_state = state["tags"]
    for camp in selected:
        ccfg = cfg["campaigns"][camp]
        tag_name = ccfg.get("tag") or ccfg.get("title") or camp
        colour = ccfg.get("colour") or ""
        rec = t_state.get(camp) or {}
        if dry_run:
            tag_ids[camp] = rec.get("id", 0)
            continue

        assert client is not None
        found = existing.get(tag_name.lower())
        if found:
            tid = found.id
            if colour and getattr(found, "colour", None) != colour:
                pacer.wait()
                client.tags.update(tid, name=tag_name, colour=colour, type="Campaign")
                print(f"  update  tag      {tag_name} ({colour})")
        else:
            pacer.wait()
            created = client.tags.create(name=tag_name, colour=colour, type="Campaign")
            tid = created.id
            print(f"  create  tag      {tag_name} ({colour}, id={tid})")

        t_state[camp] = {"id": tid, "name": tag_name, "colour": colour}
        save_state(state_path, state)
        tag_ids[camp] = tid

    return tag_ids


def ensure_parent_journals(
    selected: list[str],
    cfg: dict[str, Any],
    tag_ids: dict[str, int],
    client: KankaClient | None,
    state: dict[str, Any],
    state_path: Path,
    *,
    dry_run: bool,
    pacer: Pacer,
) -> dict[str, dict[str, Any]]:
    """Ensure every selected campaign has a top-level Parent Journal."""
    existing_by_name: dict[str, Any] = {}
    if client and not dry_run:
        for j in list_all(client.journals):
            existing_by_name[j.name] = j

    pj_state = state["parent_journals"]
    out: dict[str, dict[str, Any]] = {}
    for camp in selected:
        ccfg = cfg["campaigns"][camp]
        title = ccfg.get("title") or camp
        blurb = ccfg.get("blurb") or ""
        entry_html = f"<p>{blurb}</p>" if blurb else ""
        rec = pj_state.get(camp) or {}

        if dry_run:
            out[camp] = rec or {"id": 0, "entity_id": 0, "name": title}
            continue

        assert client is not None
        tid = rec.get("id")
        eid = rec.get("entity_id")
        if tid is None and title in existing_by_name:
            adopted = existing_by_name[title]
            tid = adopted.id
            eid = adopted.entity_id

        payload = {
            "name": title,
            "entry": entry_html,
            "type": "Campaign",
            "is_private": False,
            "tags": [tag_ids[camp]],
        }
        digest = md5_bytes(json.dumps(payload, sort_keys=True).encode("utf-8"))
        if tid is not None:
            if rec.get("md5") != digest:
                pacer.wait()
                j = client.journals.update(tid, **payload)
                eid = j.entity_id
                print(f"  update  book     {title}")
        else:
            pacer.wait()
            j = client.journals.create(**payload)
            tid = j.id
            eid = j.entity_id
            print(f"  create  book     {title} (entity_id={eid})")

        pj_state[camp] = {"id": tid, "entity_id": eid, "name": title, "md5": digest}
        save_state(state_path, state)
        out[camp] = pj_state[camp]

    return out


def collect_characters(
    selected: list[str],
    cfg: dict[str, Any],
    npc_selector: dict[str, list[str]],
    *,
    limit: int | None,
    synced_campaigns: list[str] | None = None,
) -> dict[str, dict[str, Any]]:
    """Collect and merge Players & NPCs across selected campaigns in config order.

    If ``synced_campaigns`` is supplied (campaigns already synced into this Kanka
    world), any character present in ``selected`` is automatically expanded with
    its entries from those other already-synced campaigns so a partial-campaign
    sync never clobbers a recurring character's main entry or skips its posts.
    """
    disambiguate: dict[str, str] = cfg.get("disambiguate") or {}
    camp_order = list(cfg["campaigns"].keys())
    ordered_selected = sorted(selected, key=lambda c: camp_order.index(c) if c in camp_order else 999)

    # canonical_key -> unified character spec
    unified: dict[str, dict[str, Any]] = {}

    def add_entry(
        *,
        canonical_name: str,
        camp: str,
        char_type: str,
        slug: str,
        aliases: list[str],
        html: str,
        md5: str,
        title: str | None = None,
        blurb: str = "",
        chapters: list[int] | None = None,
        source_rel: str = "",
        only_if_present: bool = False,
    ) -> None:
        key = canonical_name.lower()
        if only_if_present and key not in unified:
            return
        if key not in unified:
            unified[key] = {
                "key": key,
                "name": canonical_name,
                "type": char_type,
                "title": title,
                "slugs": [],
                "aliases": [],
                "campaigns": [],  # list of dicts in chronological order
            }
        rec = unified[key]
        if any(c["campaign"] == camp for c in rec["campaigns"]):
            return
        # Player Character takes precedence if a PC appears as an NPC reference elsewhere.
        if char_type == "Player Character":
            rec["type"] = "Player Character"
        if title and not rec["title"]:
            rec["title"] = title
        if slug not in rec["slugs"]:
            rec["slugs"].append(slug)
        for a in aliases:
            if a.lower() != canonical_name.lower() and a not in rec["aliases"]:
                rec["aliases"].append(a)
        rec["campaigns"].append({
            "campaign": camp,
            "campaign_title": cfg["campaigns"][camp].get("title") or camp,
            "html": html,
            "md5": md5,
            "blurb": blurb,
            "chapters": chapters or [],
            "source_rel": source_rel,
        })

    def scan_campaign(camp: str, *, only_if_present: bool, apply_filters: bool) -> None:
        ccfg = cfg["campaigns"][camp]
        player_npc_slugs = set(ccfg.get("player_npc_slugs") or [])

        # 1. Explicit players defined in kanka-world.yaml
        for p in ccfg.get("players") or []:
            name = str(p["name"]).strip()
            slug = str(p.get("slug") or slugify(name))
            aliases = [str(a).strip() for a in (p.get("aliases") or []) if str(a).strip()]
            entry_md = str(p.get("entry") or "").strip()
            html = md_to_html(entry_md) if entry_md else ""
            add_entry(
                canonical_name=name,
                camp=camp,
                char_type="Player Character",
                slug=slug,
                aliases=aliases,
                html=html,
                md5=md5_bytes(json.dumps(p, sort_keys=True).encode("utf-8")),
                title=p.get("title"),
                blurb=entry_md.splitlines()[0] if entry_md else "",
                source_rel=f"{camp}:player:{slug}",
                only_if_present=only_if_present,
            )

        # 2. NPC dossiers (and player_npc_slugs) from <campaign>/npcs/*.md
        npcs_dir = REPO / camp / "npcs"
        if not npcs_dir.is_dir():
            return

        if apply_filters and camp in npc_selector:
            files = [npcs_dir / f"{s}.md" for s in npc_selector[camp] if (npcs_dir / f"{s}.md").is_file()]
        else:
            files = sorted(npcs_dir.glob("*.md"))
            if apply_filters and limit is not None:
                files = files[:limit]

        for path in files:
            slug = path.stem
            override = disambiguate.get(f"{camp}/{slug}")
            parsed = parse_npc(path, canonical_name_override=override)
            char_type = "Player Character" if slug in player_npc_slugs else "NPC"
            add_entry(
                canonical_name=parsed["name"],
                camp=camp,
                char_type=char_type,
                slug=slug,
                aliases=parsed["aliases"],
                html=parsed["html"],
                md5=parsed["md5"],
                blurb=parsed["blurb"],
                chapters=parsed["chapters"],
                source_rel=path.relative_to(REPO).as_posix(),
                only_if_present=only_if_present,
            )

    for camp in ordered_selected:
        scan_campaign(camp, only_if_present=False, apply_filters=True)

    # Expand recurring characters with entries from other already-synced campaigns.
    if synced_campaigns:
        extra_camps = [c for c in synced_campaigns if c in cfg["campaigns"] and c not in selected]
        extra_camps.sort(key=lambda c: camp_order.index(c) if c in camp_order else 999)
        for camp in extra_camps:
            scan_campaign(camp, only_if_present=True, apply_filters=False)
        for rec in unified.values():
            if len(rec["campaigns"]) > 1:
                rec["campaigns"].sort(
                    key=lambda c: camp_order.index(c["campaign"]) if c["campaign"] in camp_order else 999
                )

    return unified


def build_overview_html(spec: dict[str, Any]) -> str:
    """Build a crisp cross-campaign overview for a recurring Character."""
    camp_list = ", ".join(c["campaign_title"] for c in spec["campaigns"])
    lines = [f"<p><strong>Recurring figure across:</strong> {camp_list}.</p>"]
    items = []
    for c in spec["campaigns"]:
        ch_span = ""
        if c["chapters"]:
            ch_span = f" (Ch. {c['chapters'][0]}–{c['chapters'][-1]})" if len(c["chapters"]) > 1 else f" (Ch. {c['chapters'][0]})"
        blurb = f" — {c['blurb']}" if c["blurb"] else ""
        items.append(f"<li><strong>{c['campaign_title']}</strong>{ch_span}{blurb}</li>")
    lines.append("<ul>\n" + "\n".join(items) + "\n</ul>")
    lines.append("<p><em>See each campaign post below for the full chronicle.</em></p>")
    return "\n".join(lines)


def sync_characters(
    unified: dict[str, dict[str, Any]],
    tag_ids: dict[str, int],
    client: KankaClient | None,
    state: dict[str, Any],
    state_path: Path,
    *,
    dry_run: bool,
    images_dirs: list[Path],
    link_mentions_flag: bool,
    pacer: Pacer,
) -> tuple[dict[str, int], dict[str, int]]:
    counts = {"created": 0, "updated": 0, "unchanged": 0, "images": 0, "posts": 0}
    c_state = state["characters"]

    existing_by_name: dict[str, Any] = {}
    if client and not dry_run:
        for ch in list_all(client.characters):
            existing_by_name[ch.name] = ch

    # Pass 1: create/update Characters + portraits so we have every entity_id.
    for key, spec in unified.items():
        rec = c_state.get(key) or {}
        char_tag_ids = sorted({tag_ids[c["campaign"]] for c in spec["campaigns"] if c["campaign"] in tag_ids})
        # Merge with any previously synced campaign tags for this character in state.
        prev_tags = set(rec.get("tag_ids") or [])
        all_tag_ids = sorted(prev_tags | set(char_tag_ids))
        known_multi = len(rec.get("posts") or {}) > 1 or len(all_tag_ids) > 1
        is_multi = len(spec["campaigns"]) > 1 or known_multi

        img_path = find_image(spec["slugs"], images_dirs)
        img_md5 = md5_bytes(img_path.read_bytes()) if img_path else None
        img_changed = img_path is not None and rec.get("image_md5") != img_md5

        # If this character already spans multiple campaigns in state and this run only
        # passed a subset of its campaigns, preserve its existing overview entry.
        if len(spec["campaigns"]) > 1:
            base_entry = build_overview_html(spec)
        elif known_multi:
            base_entry = None
        else:
            base_entry = spec["campaigns"][0]["html"]
        entry_sig = (
            rec.get("md5")
            if base_entry is None
            else md5_bytes(
                json.dumps({
                    "name": spec["name"],
                    "type": spec["type"],
                    "title": spec["title"],
                    "tags": all_tag_ids,
                    "entry": base_entry,
                }, sort_keys=True).encode("utf-8")
            )
        )

        target_id = rec.get("id")
        target_entity_id = rec.get("entity_id")
        if target_id is None and spec["name"] in existing_by_name:
            adopted = existing_by_name[spec["name"]]
            target_id = adopted.id
            target_entity_id = adopted.entity_id

        text_changed = rec.get("md5") != entry_sig
        camp_note = "+".join(c["campaign"] for c in spec["campaigns"])
        img_note = f"  [+image: {img_path.name}]" if img_changed and img_path else ""
        kind = "player" if spec["type"] == "Player Character" else "npc"

        if not text_changed and not img_changed and target_entity_id:
            counts["unchanged"] += 1
        else:
            payload: dict[str, Any] = {
                "name": spec["name"],
                "entry": base_entry,
                "type": spec["type"],
                "is_private": False,
                "tags": all_tag_ids,
            }
            if spec["title"]:
                payload["title"] = spec["title"]

            if target_id is not None:
                if text_changed:
                    print(f"  update  {kind:<7} {spec['name']}  ({camp_note}){img_note}")
                    counts["updated"] += 1
                    if not dry_run and client:
                        pacer.wait()
                        ch = client.characters.update(target_id, **payload)
                        target_entity_id = ch.entity_id
                elif img_changed:
                    print(f"  image   {kind:<7} {spec['name']}  ({camp_note}){img_note}")
            else:
                print(f"  create  {kind:<7} {spec['name']}  ({camp_note}){img_note}")
                counts["created"] += 1
                if not dry_run and client:
                    pacer.wait()
                    ch = client.characters.create(**payload)
                    target_id = ch.id
                    target_entity_id = ch.entity_id
                    for alias in spec["aliases"][:2]:
                        try:
                            pacer.wait()
                            client.characters.create_alias_asset(target_entity_id, name=alias)
                        except Exception as exc:
                            print(f"    warn  alias '{alias}' skipped: {exc}")

            if img_changed and img_path:
                counts["images"] += 1
                if not dry_run and client and target_entity_id:
                    pacer.wait()
                    client.characters.set_image(target_entity_id, img_path)

            if not dry_run and target_id is not None:
                c_state[key] = {
                    "id": target_id,
                    "entity_id": target_entity_id,
                    "name": spec["name"],
                    "type": spec["type"],
                    "aliases": spec["aliases"],
                    "tag_ids": all_tag_ids,
                    "md5": entry_sig,
                    "image_md5": img_md5 if img_path else rec.get("image_md5"),
                    "posts": rec.get("posts") or {},
                }
                save_state(state_path, state)

    # Build unambiguous mention map from all characters in state.
    term_owners: dict[str, set[int]] = defaultdict(set)
    term_case: dict[str, str] = {}
    for rec in c_state.values():
        eid = rec.get("entity_id")
        if not eid:
            continue
        for term in [rec["name"], *(rec.get("aliases") or [])]:
            low = term.lower()
            term_owners[low].add(eid)
            term_case.setdefault(low, term)
    mention_map = {
        term_case[low]: next(iter(eids))
        for low, eids in term_owners.items()
        if len(eids) == 1
    }

    # Pass 2: sync per-campaign Posts on multi-campaign Characters (with cross-links!).
    mention_sig = md5_bytes(json.dumps(mention_map, sort_keys=True).encode("utf-8"))[:8] if link_mentions_flag else "none"
    for key, spec in unified.items():
        if len(spec["campaigns"]) <= 1:
            continue
        rec = c_state.get(key) or {}
        eid = rec.get("entity_id")
        posts_state = rec.setdefault("posts", {})
        existing_posts_by_name: dict[str, Any] | None = None
        for pos, c in enumerate(spec["campaigns"], start=1):
            post_name = c["campaign_title"]
            post_html = link_mentions(c["html"], mention_map, skip_entity_id=eid) if link_mentions_flag else c["html"]
            post_sig = f"{c['md5']}:{mention_sig}:pos{pos}"
            p_rec = posts_state.get(c["campaign"]) or {}
            if not p_rec.get("id") and not dry_run and client and eid:
                if existing_posts_by_name is None:
                    pacer.wait()
                    existing_posts_by_name = {p.name: p for p in client.characters.list_posts(eid)}
                if post_name in existing_posts_by_name:
                    p_rec = {"id": existing_posts_by_name[post_name].id}
                    posts_state[c["campaign"]] = p_rec
            if p_rec.get("md5") == post_sig and p_rec.get("id"):
                continue
            counts["posts"] += 1
            if p_rec.get("id"):
                print(f"  update  post     {spec['name']} / {post_name}")
                if not dry_run and client and eid:
                    pacer.wait()
                    client.characters.update_post(
                        eid, p_rec["id"], name=post_name, entry=post_html, visibility_id=1, position=pos
                    )
                    posts_state[c["campaign"]] = {"id": p_rec["id"], "md5": post_sig}
                    save_state(state_path, state)
            else:
                print(f"  create  post     {spec['name']} / {post_name}")
                if not dry_run and client and eid:
                    pacer.wait()
                    post = client.characters.create_post(
                        eid, name=post_name, entry=post_html, visibility_id=1, position=pos
                    )
                    posts_state[c["campaign"]] = {"id": post.id, "md5": post_sig}
                    save_state(state_path, state)

    return counts, mention_map


def select_summary_files(camp: str, summary_selector: dict[str, list[str]], limit: int | None) -> list[Path]:
    summaries_dir = REPO / camp / "summaries"
    if not summaries_dir.is_dir():
        return []
    all_files = sorted(summaries_dir.glob("*.md"))
    if camp in summary_selector:
        wanted = summary_selector[camp]
        chosen: list[Path] = []
        for token in wanted:
            for p in all_files:
                if p.stem == token or p.name.startswith(f"{token}-") or p.name.startswith(f"{token.zfill(3)}-"):
                    if p not in chosen:
                        chosen.append(p)
        return chosen
    return all_files[:limit] if limit is not None else all_files


def sync_summaries(
    selected: list[str],
    summary_selector: dict[str, list[str]],
    tag_ids: dict[str, int],
    parent_journals: dict[str, dict[str, Any]],
    mention_map: dict[str, int],
    client: KankaClient | None,
    state: dict[str, Any],
    state_path: Path,
    *,
    dry_run: bool,
    scenes_as_post: bool,
    limit: int | None,
    pacer: Pacer,
) -> dict[str, int]:
    counts = {"created": 0, "updated": 0, "unchanged": 0}
    existing_by_name: dict[str, Any] = {}
    if client and not dry_run:
        for j in list_all(client.journals):
            existing_by_name[j.name] = j

    s_state = state["summaries"]
    mode_tag = "post" if scenes_as_post else "inline"
    mention_sig = md5_bytes(json.dumps(mention_map, sort_keys=True).encode("utf-8"))[:8] if mention_map else "none"

    for camp in selected:
        parent_eid = parent_journals[camp].get("entity_id")
        tid = tag_ids.get(camp)
        for path in select_summary_files(camp, summary_selector, limit):
            rel = path.relative_to(REPO).as_posix()
            parsed = parse_summary(path)
            rec = s_state.get(rel) or {}
            digest = f"{parsed['md5']}:{mode_tag}:{mention_sig}:{parent_eid}:{tid}"
            if rec.get("md5") == digest and rec.get("id"):
                counts["unchanged"] += 1
                continue

            entry_html = parsed["summary_html"] if scenes_as_post else parsed["combined_html"]
            scenes_html = parsed["scenes_html"]
            if mention_map:
                entry_html = link_mentions(entry_html, mention_map)
                if scenes_html:
                    scenes_html = link_mentions(scenes_html, mention_map)

            payload: dict[str, Any] = {
                "name": parsed["name"][:190],
                "entry": entry_html,
                "type": "Session Summary",
                "is_private": False,
            }
            if parsed["iso_date"]:
                payload["date"] = parsed["iso_date"]
            if tid:
                payload["tags"] = [tid]
            if parent_eid:
                payload["parent_id"] = parent_eid

            target_id = rec.get("id")
            target_entity_id = rec.get("entity_id")
            was_created = False
            if target_id is None and payload["name"] in existing_by_name:
                adopted = existing_by_name[payload["name"]]
                target_id = adopted.id
                target_entity_id = adopted.entity_id

            if target_id is not None:
                print(f"  update  journal  {rel}  -> {payload['name']}")
                counts["updated"] += 1
                if not dry_run and client:
                    pacer.wait()
                    j = client.journals.update(target_id, **payload)
                    target_entity_id = j.entity_id
            else:
                print(f"  create  journal  {rel}  -> {payload['name']}")
                counts["created"] += 1
                was_created = True
                if not dry_run and client:
                    pacer.wait()
                    j = client.journals.create(**payload)
                    target_id = j.id
                    target_entity_id = j.entity_id

            scenes_post_id = rec.get("scenes_post_id")
            if scenes_as_post and scenes_html and not dry_run and client and target_entity_id:
                # Only look up existing "Scenes" post if we adopted a pre-existing Journal.
                if not scenes_post_id and not was_created:
                    pacer.wait()
                    for existing_post in client.journals.list_posts(target_entity_id):
                        if existing_post.name == "Scenes":
                            scenes_post_id = existing_post.id
                            break
                if scenes_post_id:
                    pacer.wait()
                    client.journals.update_post(
                        target_entity_id, scenes_post_id, name="Scenes", entry=scenes_html, visibility_id=1
                    )
                else:
                    pacer.wait()
                    post = client.journals.create_post(
                        target_entity_id, name="Scenes", entry=scenes_html, visibility_id=1
                    )
                    scenes_post_id = post.id

            if not dry_run and target_id is not None:
                s_state[rel] = {
                    "id": target_id,
                    "entity_id": target_entity_id,
                    "campaign": camp,
                    "name": parsed["name"],
                    "md5": digest,
                    "scenes_post_id": scenes_post_id,
                }
                save_state(state_path, state)

    return counts


def sync_campaign_hubs(
    selected: list[str],
    cfg: dict[str, Any],
    campaign_id: int | None,
    tag_ids: dict[str, int],
    parent_journals: dict[str, dict[str, Any]],
    unified: dict[str, dict[str, Any]],
    client: KankaClient | None,
    state: dict[str, Any],
    state_path: Path,
    *,
    dry_run: bool,
    pacer: Pacer,
) -> dict[str, int]:
    """Create/update a Campaign Hub Note per campaign (ready to pin on the Dashboard)."""
    counts = {"created": 0, "updated": 0, "unchanged": 0}
    existing_by_name: dict[str, Any] = {}
    if client and not dry_run:
        for n in list_all(client.notes):
            existing_by_name[n.name] = n

    h_state = state["hubs"]
    c_state = state["characters"]
    base_web = f"https://app.kanka.io/w/{campaign_id}" if campaign_id else "https://app.kanka.io"

    for camp in selected:
        ccfg = cfg["campaigns"][camp]
        title = ccfg.get("title") or camp
        blurb = ccfg.get("blurb") or ""
        tid = tag_ids.get(camp)
        pj = parent_journals.get(camp) or {}

        players_links: list[str] = []
        shared_links: list[str] = []
        for key, spec in unified.items():
            if not any(c["campaign"] == camp for c in spec["campaigns"]):
                continue
            eid = (c_state.get(key) or {}).get("entity_id")
            label = f"[entity:{eid}|{spec['name']}]" if eid else spec["name"]
            if spec["type"] == "Player Character":
                players_links.append(label)
            elif len(spec["campaigns"]) > 1:
                others = ", ".join(c["campaign_title"] for c in spec["campaigns"] if c["campaign"] != camp)
                shared_links.append(f"{label} <em>(also in {others})</em>")

        parts = [f"<p>{blurb}</p>"]
        nav_items = []
        if pj.get("entity_id"):
            nav_items.append(f"<li><strong>Session Chronicle:</strong> [entity:{pj['entity_id']}|{title} Summaries]</li>")
        if tid:
            nav_items.append(
                f'<li><strong>Full Cast:</strong> <a href="{base_web}/characters?tags[]={tid}">Browse all {title} characters</a></li>'
            )
            nav_items.append(
                f'<li><strong>All Tagged Entries:</strong> <a href="{base_web}/tags/{tid}">{title} tag index</a></li>'
            )
        if nav_items:
            parts.append("<h3>Quick Links</h3><ul>" + "".join(nav_items) + "</ul>")
        if players_links:
            parts.append("<h3>The Party</h3><p>" + " · ".join(players_links) + "</p>")
        if shared_links:
            parts.append("<h3>Crossover Characters</h3><ul>" + "".join(f"<li>{x}</li>" for x in shared_links) + "</ul>")

        entry_html = "\n".join(parts)
        payload = {
            "name": f"{title} — Campaign Hub",
            "entry": entry_html,
            "type": "Campaign Hub",
            "is_private": False,
            "tags": [tid] if tid else [],
        }
        digest = md5_bytes(json.dumps(payload, sort_keys=True).encode("utf-8"))
        rec = h_state.get(camp) or {}
        if rec.get("md5") == digest and rec.get("id"):
            counts["unchanged"] += 1
            continue

        target_id = rec.get("id")
        target_entity_id = rec.get("entity_id")
        if target_id is None and payload["name"] in existing_by_name:
            adopted = existing_by_name[payload["name"]]
            target_id = adopted.id
            target_entity_id = adopted.entity_id

        if target_id is not None:
            print(f"  update  hub      {payload['name']}")
            counts["updated"] += 1
            if not dry_run and client:
                pacer.wait()
                n = client.notes.update(target_id, **payload)
                target_entity_id = n.entity_id
        else:
            print(f"  create  hub      {payload['name']}")
            counts["created"] += 1
            if not dry_run and client:
                pacer.wait()
                n = client.notes.create(**payload)
                target_id = n.id
                target_entity_id = n.entity_id

        if not dry_run and target_id is not None:
            h_state[camp] = {"id": target_id, "entity_id": target_entity_id, "name": payload["name"], "md5": digest}
            save_state(state_path, state)

    return counts


def main() -> None:
    global REPO
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--public-repo", type=Path, default=REPO,
                    help=f"path to campaigns-public repo containing published summaries & NPCs (default: {REPO})")
    ap.add_argument("--campaigns-repo", type=Path, default=DEFAULT_CAMPAIGNS_REPO,
                    help="optional path to private campaigns repo (auto-discovers kanka/kanka-world.yaml and <camp>/notes/art/portraits)")
    ap.add_argument("--config", type=Path, default=None,
                    help=f"path to kanka-world.yaml (default: {DEFAULT_CONFIG})")
    ap.add_argument("--campaign-id", type=int, default=os.environ.get("KANKA_CAMPAIGN_ID"),
                    help="numeric Kanka campaign ID (or set KANKA_CAMPAIGN_ID)")
    ap.add_argument("--campaigns", help="comma-separated campaign dirs to sync, or 'all'")
    ap.add_argument("--list-campaigns", action="store_true",
                    help="list your Kanka campaigns and their numeric IDs, then exit")
    ap.add_argument("--dry-run", action="store_true", help="preview changes without calling write APIs")
    ap.add_argument("--limit", type=int, help="cap summaries & NPCs per campaign when no explicit selector is given")
    ap.add_argument("--summaries", help="explicit summary prefixes per campaign, e.g. 'todq:050,051,052;stormgiants:001,056'")
    ap.add_argument("--npcs", help="explicit NPC slugs per campaign, e.g. 'todq:blagothkus;stormgiants:blagothkus,aunt-nonnie'")
    ap.add_argument("--images-dir", type=Path, action="append", default=[],
                    help="directory of character portraits matched by <slug>.{webp,png,jpg} (repeatable)")
    ap.add_argument("--scenes-as-post", action="store_true",
                    help="put '## Summary' in the Journal body and '## Scenes' in a separate Post")
    ap.add_argument("--link-mentions", action="store_true",
                    help="auto-link synced Characters using Kanka [entity:ID|text]")
    ap.add_argument("--state", type=Path,
                    help=f"state JSON path (default: {STATE_DIR}/kanka-world-<id>.json)")
    ap.add_argument("--pacing", type=float, default=None,
                    help="seconds between requests (auto-detected from /profile if omitted: ~2.1s free, ~0.7s paid)")
    args = ap.parse_args()
    sys.stdout.reconfigure(line_buffering=True)

    if args.list_campaigns:
        list_kanka_campaigns(load_token())
        return

    REPO = args.public_repo.expanduser().resolve()
    campaigns_repo = args.campaigns_repo.expanduser().resolve() if args.campaigns_repo else None
    config_path = args.config.expanduser().resolve() if args.config else _default_config(campaigns_repo, REPO)

    cfg = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    all_camps = list(cfg["campaigns"].keys())
    if not args.campaigns:
        ap.error("--campaigns is required (e.g. --campaigns stormgiants,todq or --campaigns all)")
    selected = all_camps if args.campaigns == "all" else [c.strip() for c in args.campaigns.split(",") if c.strip()]
    for c in selected:
        if c not in cfg["campaigns"]:
            sys.exit(f"Unknown campaign in --campaigns: {c!r} (valid: {', '.join(all_camps)})")

    images_dirs = [d.expanduser().resolve() for d in args.images_dir]
    if campaigns_repo:
        for c in selected:
            cand = campaigns_repo / c / "notes" / "art" / "portraits"
            if cand.is_dir() and cand not in images_dirs:
                images_dirs.append(cand)

    client: KankaClient | None = None
    pacing = args.pacing if args.pacing is not None else 2.1
    if not args.dry_run:
        if not args.campaign_id:
            sys.exit("Missing --campaign-id (or KANKA_CAMPAIGN_ID). Run --list-campaigns to find it.")
        token = load_token()
        if args.pacing is None:
            try:
                prof = httpx.get(
                    f"{KankaClient.BASE_URL}/profile",
                    headers={"Accept": "application/json", "Authorization": f"Bearer {token}"},
                    timeout=15.0,
                ).json().get("data", {})
                rl = int(prof.get("rate_limit") or 30)
                pacing = round(60.0 / max(1, rl - 1), 2)
                print(f"Detected Kanka rate limit: {rl} req/min (pacing={pacing}s)")
            except Exception:
                pacing = 2.1
        client = KankaClient(token, args.campaign_id, enable_rate_limit_retry=True)

    cid_label = str(args.campaign_id or "dry-run")
    state_path = args.state or STATE_DIR / f"kanka-world-{cid_label}.json"
    state = load_state(state_path)
    pacer = Pacer(pacing)

    prefix = "[dry run] " if args.dry_run else ""
    print(f"{prefix}Syncing [{', '.join(selected)}] -> Kanka world {cid_label}")

    tag_ids = ensure_campaign_tags(selected, cfg, client, state, state_path, dry_run=args.dry_run, pacer=pacer)
    parent_journals = ensure_parent_journals(
        selected, cfg, tag_ids, client, state, state_path, dry_run=args.dry_run, pacer=pacer
    )

    npc_selector = parse_selector(args.npcs)
    summary_selector = parse_selector(args.summaries)

    synced_campaigns = list(state.get("tags", {}).keys())
    all_tag_ids = {c: v["id"] for c, v in state.get("tags", {}).items() if isinstance(v, dict) and v.get("id")}
    all_tag_ids.update(tag_ids)

    unified = collect_characters(
        selected, cfg, npc_selector, limit=args.limit, synced_campaigns=synced_campaigns
    )
    c_counts, mention_map = sync_characters(
        unified, all_tag_ids, client, state, state_path,
        dry_run=args.dry_run, images_dirs=images_dirs,
        link_mentions_flag=args.link_mentions, pacer=pacer,
    )
    s_counts = sync_summaries(
        selected, summary_selector, tag_ids, parent_journals,
        mention_map if args.link_mentions else {},
        client, state, state_path,
        dry_run=args.dry_run, scenes_as_post=args.scenes_as_post,
        limit=args.limit, pacer=pacer,
    )
    if npc_selector or args.limit is not None:
        h_counts = {"created": 0, "updated": 0, "unchanged": 0}
    else:
        h_counts = sync_campaign_hubs(
            selected, cfg, args.campaign_id, tag_ids, parent_journals, unified,
            client, state, state_path, dry_run=args.dry_run, pacer=pacer,
        )

    print(
        f"\n{prefix}Characters: {c_counts['created']} created, {c_counts['updated']} updated, "
        f"{c_counts['unchanged']} unchanged, {c_counts['images']} portrait(s), {c_counts['posts']} campaign post(s)"
    )
    print(
        f"{prefix}Summaries:  {s_counts['created']} created, {s_counts['updated']} updated, {s_counts['unchanged']} unchanged"
    )
    print(
        f"{prefix}Hubs:       {h_counts['created']} created, {h_counts['updated']} updated, {h_counts['unchanged']} unchanged"
    )
    if not args.dry_run:
        print(f"State saved: {state_path}")


if __name__ == "__main__":
    main()
