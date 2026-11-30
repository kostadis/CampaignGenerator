"""Helpers shared by the spec 034 party and planning tests (import them; this is not a conftest).

``tests/fixtures/summary_native/party_planning`` is a second campaign root, separate from spec 033's
``state`` fixture so that adding party, thread and planning material to it cannot move any 033 test.
It holds chapters 2-4 and the checked-note set below:

* party notes for two player characters (``Daz``, ``Zalthir``), one companion (``Ront``, a registry
  NPC), one unattributed subject (``Dazz``: not an entity, and a near-spelling of ``Daz`` that must
  never be matched by similarity), ``**Party**`` notes and a joint subject (``Daz and Zalthir``);
* ``[LEVEL] **Party** — 9`` whose cited scene says "the party reaches 9th level", and two ``[LEVEL]``
  rows whose cited text only has a spell level ("a 4th-level slot", "a 9th-level spell scroll"), which
  the code check drops as ``level-not-in-cited-text``;
* thread notes that name one thread differently (``The Carver's march`` / ``Carver march``), plus a
  resolved one (``The signet ring``, which the thread registry also has GM-set to ``resolved``);
* a published dossier whose ``## Secrets`` holds ``SECRET-CANARY-034``.

``checked_results()`` runs the real code check over the canned extraction without a CLI; ``party_campaign``
copies the fixture and builds its 031 corpus; ``fake_party_models`` is spec 033's fake client answering
extraction calls from :data:`CANNED_PARTY`.
"""

from __future__ import annotations

import re
import shutil
from pathlib import Path

from pipelines.summary_native import extract, notes
from tests import conftest_state as cs

PARTY_FIXTURE = Path(__file__).parent / "fixtures" / "summary_native" / "party_planning"
SINCE, UNTIL = 2, 4
RANGE_NAME = "ch002-004"
CANARY = "SECRET-CANARY-034"

CANNED_PARTY = {
    2: """\
## Events
- Daz and Zalthir hold the gate of Brindol. [ch 002 / 002.01]
  @support {"assertion":"Daz and Zalthir hold the gate of Brindol.","chapter":2,"target":"002.01","excerpt":"Daz and Zalthir hold the gate of Brindol."}
- Zalthir wards the camp. [ch 002 / 002.02]
  @support {"assertion":"Zalthir wards the camp.","chapter":2,"target":"002.02","excerpt":"Zalthir wards the camp."}

## Concluded
- (none)

## Threads
- [OPENED] **The Carver's march** — A horde is spoken of in whispers. [ch 002 / 002.02]
  @support {"assertion":"A horde is spoken of in whispers.","chapter":2,"target":"002.02","excerpt":"A horde is spoken of in whispers."}
- [OPENED] **The signet ring** — Ilvara leaves a signet ring at the fire. [ch 002 / 002.02]
  @support {"assertion":"Ilvara leaves a signet ring at the fire.","chapter":2,"target":"002.02","excerpt":"Ilvara leaves a signet ring at the fire."}

## NPC Status
- Ront | Alive | the wall | Friendly [ch 002 / 002.01]
  @support {"assertion":"Ront is alive","chapter":2,"target":"002.01","excerpt":"Ront is alive."}
  @support {"assertion":"Ront is at the wall","chapter":2,"target":"002.01","excerpt":"Ront is at the wall."}
  @support {"assertion":"Ront is friendly toward the party","chapter":2,"target":"002.01","excerpt":"Ront is friendly toward the party."}
- Ilvara Mizzrym | Alive | the camp | Bargaining [ch 002 / 002.02]
  @support {"assertion":"Ilvara Mizzrym is alive","chapter":2,"target":"002.02","excerpt":"Ilvara Mizzrym is alive."}
  @support {"assertion":"Ilvara Mizzrym is at the camp","chapter":2,"target":"002.02","excerpt":"Ilvara Mizzrym is at the camp."}
  @support {"assertion":"Ilvara Mizzrym is bargaining","chapter":2,"target":"002.02","excerpt":"Ilvara Mizzrym is bargaining."}

## World
- [NPC] **Ilvara Mizzrym** — A drow priestess of House Mizzrym who left a signet ring. [ch 002 / npcs]
  @support {"assertion":"Ilvara Mizzrym is A drow priestess of House Mizzrym who left a signet ring.","chapter":2,"target":"npcs","excerpt":"A drow priestess of House Mizzrym who left a signet ring"}
- [FACTION] **House Mizzrym** — Ilvara speaks for it. [ch 002 / npcs]
  @support {"assertion":"Ilvara speaks for House Mizzrym.","chapter":2,"target":"npcs","excerpt":"Ilvara speaks for House Mizzrym."}

## Party
- **Party** — The party holds the gate of Brindol. [ch 002 / 002.01]
  @support {"assertion":"The party holds the gate of Brindol.","chapter":2,"target":"002.01","excerpt":"The party holds the gate of Brindol."}
- [LEVEL] **Party** — 9 [ch 002 / 002.01]
  @support {"assertion":"Party reached level 9","chapter":2,"target":"002.01","excerpt":"Party reached level 9."}
- [LEVEL] **Zalthir** — 4 [ch 002 / 002.02]
- **Zalthir** — Wards the camp. [ch 002 / 002.02]
  @support {"assertion":"Zalthir wards the camp.","chapter":2,"target":"002.02","excerpt":"Zalthir wards the camp."}
- **Daz and Zalthir** — Hold the gate together. [ch 002 / 002.01]
  @support {"assertion":"Daz and Zalthir hold the gate together.","chapter":2,"target":"002.01","excerpt":"Daz and Zalthir hold the gate together."}
- **Ront** — Keeps watch from the wall. [ch 002 / 002.01]
  @support {"assertion":"Ront keeps watch from the wall.","chapter":2,"target":"002.01","excerpt":"Ront keeps watch from the wall."}
- **Dazz** — Offers to carry the packs. [ch 002 / 002.01]
  @support {"assertion":"Dazz offers to carry the packs.","chapter":2,"target":"002.01","excerpt":"Dazz offers to carry the packs."}
- The party camps for the night. [ch 002 / 002.02]
""",
    3: """\
## Events
- Daz counts the banners of the march from the ridge. [ch 003 / 003.01]
  @support {"assertion":"Daz counts the banners of the march from the ridge.","chapter":3,"target":"003.01","excerpt":"Daz counts the banners of the march from the ridge."}
- House Mizzrym sends word that it will stand aside. [ch 003 / 003.02]
  @support {"assertion":"House Mizzrym sends word that it will stand aside.","chapter":3,"target":"003.02","excerpt":"House Mizzrym sends word that it will stand aside."}

## Concluded
- (none)

## Threads
- [ADVANCED] **Carver march** — Daz counts the banners from the ridge. [ch 003 / 003.01]
  @support {"assertion":"Daz counts the banners from the ridge.","chapter":3,"target":"003.01","excerpt":"Daz counts the banners from the ridge."}

## NPC Status
- Ilvara Mizzrym | Alive | the parley | Smiling [ch 003 / 003.02]
  @support {"assertion":"Ilvara Mizzrym is alive","chapter":3,"target":"003.02","excerpt":"Ilvara Mizzrym is alive."}
  @support {"assertion":"Ilvara Mizzrym is at the parley","chapter":3,"target":"003.02","excerpt":"Ilvara Mizzrym is at the parley."}
  @support {"assertion":"Ilvara Mizzrym is smiling","chapter":3,"target":"003.02","excerpt":"Ilvara Mizzrym is smiling."}

## World
- [FACTION] **House Mizzrym** — It will stand aside while the horde passes. [ch 003 / 003.02]
  @support {"assertion":"House Mizzrym will stand aside while the horde passes.","chapter":3,"target":"003.02","excerpt":"House Mizzrym will stand aside while the horde passes."}

## Party
- **Daz** — Counts the march's banners from the ridge. [ch 003 / 003.01]
  @support {"assertion":"Daz counts the march's banners from the ridge.","chapter":3,"target":"003.01","excerpt":"Daz counts the march's banners from the ridge."}
- **Zalthir** — Reads a scroll aloud. [ch 003 / 003.01]
  @support {"assertion":"Zalthir reads a scroll aloud.","chapter":3,"target":"003.01","excerpt":"Zalthir reads a scroll aloud."}
- [LEVEL] **Zalthir** — 9 [ch 003 / 003.01]
- **Ront** — Scouts ahead. [ch 003 / 003.01]
  @support {"assertion":"Ront scouts ahead.","chapter":3,"target":"003.01","excerpt":"Ront scouts ahead."}
""",
    4: """\
## Events
- The march breaks against the gate. [ch 004 / 004.01]
  @support {"assertion":"The march breaks against the gate.","chapter":4,"target":"004.01","excerpt":"The march breaks against the gate"}

## Concluded
- The Carver's march ends at the gate. [ch 004 / 004.01]
  @support {"assertion":"The Carver's march ends at the gate.","chapter":4,"target":"004.01","excerpt":"The Carver's march ends at the gate."}

## Threads
- [ADVANCED] **The Carver's march** — The march breaks against the gate. [ch 004 / 004.01]
  @support {"assertion":"The march breaks against the gate.","chapter":4,"target":"004.01","excerpt":"The march breaks against the gate"}
- [RESOLVED] **The signet ring** — Nobody could say what became of the ring. [ch 004 / 004.02]
  @support {"assertion":"Nobody could say what became of the ring.","chapter":4,"target":"004.02","excerpt":"Nobody could say what became of the ring."}

## NPC Status
- Ront | Unknown | — | — [ch 004 / 004.01]
  @support {"assertion":"Ront","chapter":4,"target":"004.01","excerpt":"Ront's whereabouts are unknown."}

## World
- [THREAT] **The horde** — It has broken against the gate. [ch 004 / 004.01]
  @support {"assertion":"The horde has broken against the gate.","chapter":4,"target":"004.01","excerpt":"The horde has broken against the gate."}

## Party
- **Daz** — Is wounded in the fight. [ch 004 / 004.01]
  @support {"assertion":"Daz is wounded in the fight.","chapter":4,"target":"004.01","excerpt":"Daz is wounded in the fight."}
- **Zalthir** — Carries Daz back from the gate. [ch 004 / 004.01]
  @support {"assertion":"Zalthir carries Daz back from the gate.","chapter":4,"target":"004.01","excerpt":"Zalthir carries Daz back from the gate."}
- **Party** — The party holds the gate of Brindol. [ch 004 / end]
  @support {"assertion":"The party holds the gate of Brindol.","chapter":4,"target":"end","excerpt":"The party holds the gate of Brindol"}
""",
}


def checked_results() -> list[notes.CheckedChunk]:
    """The code check run over :data:`CANNED_PARTY`, one chunk per chapter (no CLI, no model)."""
    chapters = notes.load_chapters(PARTY_FIXTURE / "docs" / "summaries", SINCE, UNTIL)
    return [notes.check_chunk(CANNED_PARTY[c.number], [c]) for c in chapters]


def common(root: Path) -> list[str]:
    return [
        "--config", str(root / "config" / "config.yaml"),
        "--summaries-dir", str(root / "docs" / "summaries"),
        "--since", str(SINCE), "--until", str(UNTIL),
    ]


def extract_args(root: Path, *extra: str) -> list[str]:
    return [
        "extract", *common(root), "--chunk-chars", "1",
        "--backend", "dgx", "--model", "fake-model", "--endpoint", "http://spark:8001/v1", *extra,
    ]


def party_campaign(tmp_path: Path, *, extra_scene_evidence: dict[str, list[str]] | None = None) -> Path:
    """Copy the fixture under ``tmp_path`` and build its 031 corpus; return the campaign root."""
    root = tmp_path / "camp"
    shutil.copytree(PARTY_FIXTURE, root)
    for target, excerpts in (extra_scene_evidence or {}).items():
        summary = next((root / "docs" / "summaries").glob(target.split(".")[0] + "-*.md"))
        text = summary.read_text()
        after_heading = text.index("\n", text.index(f"### {target} "))
        next_heading = re.search(r"^#{2,4} ", text[after_heading + 1:], re.M)
        offset = after_heading + 1 + next_heading.start() if next_heading else len(text)
        text = text[:offset] + "\n".join(excerpts) + "\n\n" + text[offset:]
        summary.write_text(text)
    rc, out, err = cs.run_cli(["build", *common(root)])
    assert rc == 0, f"fixture build failed ({rc}):\n{out}\n{err}"
    return root


def range_dir(root: Path) -> Path:
    return root / "docs" / "summary_native" / RANGE_NAME


def fake_party_models(monkeypatch) -> cs.FakeModels:
    """Spec 033's fake models, with extraction answering from :data:`CANNED_PARTY`."""

    class PartyModels(cs.FakeModels):
        def __init__(self) -> None:
            super().__init__()
            self.party_calls: list[dict] = []  # every party prose call: heading, character (or None), prompts
            self.character_override: dict[str, str] = {}  # character -> the model's full output ("" = nothing)
            self.arc_calls: list[dict] = []  # every arc-score call (spec 034 US4): subject, prompts
            self.arc_override: dict[str, object] = {}  # subject -> the model's output (str, or callable(user) -> str)

        def prose_render(self, client, system, user, model, max_tokens):
            heading = re.search(r"^SECTION: (## .+)$", user, re.M).group(1)
            if heading == "## Candidate Arc Score Events":
                subject = re.search(r"^SUBJECT: (.+)$", user, re.M).group(1)
                self.arc_calls.append({"subject": subject, "system": system, "user": user})
                self.prose_calls.append({"heading": heading, "system": system, "user": user, "model": model})
                out = self.arc_override.get(subject, "- (none)\n")
                return out(user) if callable(out) else out
            m = re.search(r"^CHARACTER: (.+)$", user, re.M)
            character = m.group(1) if m else None
            self.party_calls.append({"heading": heading, "character": character, "system": system, "user": user})
            self.prose_calls.append({"heading": heading, "system": system, "user": user, "model": model})
            if character in self.character_override:
                return self.character_override[character]
            return f"Body for {character or heading[3:]} [ch 004 / 004.01].\n"

        def extract_render(self, client, system, user, model, max_tokens):
            rng = re.search(r"CHAPTERS IN THIS CHUNK: (\d{3}-\d{3})", user).group(1)
            self.extract_calls.append({"range": rng, "system": system, "user": user, "model": model})
            return CANNED_PARTY[int(rng[:3])]

    fm = PartyModels()
    monkeypatch.setattr(extract, "render_part", fm.extract_render)
    monkeypatch.setattr(extract, "client_from_args", fm.make_client)
    monkeypatch.setattr(extract, "_served_models", fm.served_models)
    monkeypatch.setattr(cs.audit, "render_part", fm.audit_render)
    monkeypatch.setattr(cs.audit, "client_from_args", fm.make_client)
    monkeypatch.setattr(cs.synth, "render_part", fm.prose_render)
    monkeypatch.setattr(cs.synth, "client_from_args", fm.make_client)
    return fm
