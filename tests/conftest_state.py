"""Helpers shared by the spec 033 chunked-state tests (import them; this is not a conftest).

``state_campaign`` copies ``fixtures/summary_native/state`` and builds the 031 corpus for chapters
2-5. ``fake_models`` replaces the two model seams (``extract.render_part`` and
``synth.render_part``) with canned outputs, so no test reaches a backend.
"""

from __future__ import annotations

import contextlib
import io
import json
import re
import shutil
from pathlib import Path

from pipelines.summary_native import audit, extract, schema, synth
from pipelines.summary_native.cli import main

STATE_FIXTURE = Path(__file__).parent / "fixtures" / "summary_native" / "state"
SINCE, UNTIL = 2, 5
RANGE_NAME = "ch002-005"

#: One canned extraction per chapter (``--chunk-chars 1`` makes each chapter its own chunk).
#: Chapter 3 carries two bad bullets (a citation outside the chunk, an invented quotation) so
#: the drop report has something to say.
CANNED = {
    2: """\
## Events
- The party wakes in the pens of Velkynvelve. [ch 002 / 002.01]
  @support {"assertion":"The party wakes in the pens of Velkynvelve.","chapter":2,"target":"002.01","excerpt":"The party wakes in the pens of Velkynvelve."}
- Ilvara Mizzrym offers a bargain and leaves a signet ring. [ch 002 / 002.02]
  @support {"assertion":"Ilvara Mizzrym offers a bargain and leaves a signet ring.","chapter":2,"target":"002.02","excerpt":"Ilvara Mizzrym offers a bargain and leaves a signet ring."}

## Concluded
- (none)

## Threads
- [OPENED] **The signet ring** — Ilvara leaves a signet ring on the floor. [ch 002 / 002.02]
  @support {"assertion":"Ilvara leaves a signet ring on the floor.","chapter":2,"target":"002.02","excerpt":"Ilvara leaves a signet ring on the floor."}

## NPC Status
- Sarith Kzekarit | Alive | the gate | Hostile [ch 002 / 002.01]
  @support {"assertion":"Sarith Kzekarit is alive","chapter":2,"target":"002.01","excerpt":"Sarith Kzekarit is alive."}
  @support {"assertion":"Sarith Kzekarit is at the gate","chapter":2,"target":"002.01","excerpt":"Sarith Kzekarit is at the gate."}
  @support {"assertion":"Sarith Kzekarit is hostile toward the party","chapter":2,"target":"002.01","excerpt":"Sarith Kzekarit is hostile toward the party."}
- Ilvara | Alive | the pens | Offers a bargain [ch 002 / 002.02]
  @support {"assertion":"Ilvara is alive","chapter":2,"target":"002.02","excerpt":"Ilvara is alive."}
  @support {"assertion":"Ilvara is at the pens","chapter":2,"target":"002.02","excerpt":"Ilvara is at the pens."}
  @support {"assertion":"Ilvara offers a bargain","chapter":2,"target":"002.02","excerpt":"Ilvara offers a bargain."}
- Kalan | Unknown | east stair | — [ch 002 / 002.01]
  @support {"assertion":"Kalan is at east stair","chapter":2,"target":"002.01","excerpt":"Kalan is at the east stair."}

## World
- [LOCATION] **Velkynvelve** — A drow outpost built into the cavern wall. [ch 002 / locations]
  @support {"assertion":"Velkynvelve is A drow outpost built into the cavern wall.","chapter":2,"target":"locations","excerpt":"A drow outpost built into the cavern wall"}
- [NPC] **Ilvara Mizzrym** — A drow priestess who offers the party a bargain. [ch 002 / npcs]
  @support {"assertion":"Ilvara Mizzrym is A drow priestess who offers the party a bargain.","chapter":2,"target":"npcs","excerpt":"A drow priestess who offers the party a bargain"}
- [ITEM] **Signet Ring** — A ring bearing the sigil of House Mizzrym. [ch 002 / items]
  @support {"assertion":"Signet Ring is A ring bearing the sigil of House Mizzrym.","chapter":2,"target":"items","excerpt":"A ring bearing the sigil of House Mizzrym"}
- [FACTION] **House Mizzrym** — Its sigil is on the signet ring. [ch 002 / items]
  @support {"assertion":"House Mizzrym's sigil is on the signet ring.","chapter":2,"target":"items","excerpt":"House Mizzrym's sigil is on the signet ring."}
- [THREAT] **The gate guards** — Sarith watches the party through the bars. [ch 002 / 002.01]
  @support {"assertion":"Sarith watches the party through the bars.","chapter":2,"target":"002.01","excerpt":"Sarith watches the party through the bars."}

## Party
- **Party** — The party is held in the pens of Velkynvelve. [ch 002 / 002.01]
  @support {"assertion":"The party is held in the pens of Velkynvelve.","chapter":2,"target":"002.01","excerpt":"The party is held in the pens of Velkynvelve."}
""",
    3: """\
## Events
- The party breaks out of Velkynvelve and descends the long stair. [ch 003 / 003.01; ch 003 / 003.02]
  @support {"assertion":"The party breaks out of Velkynvelve","chapter":3,"target":"003.01","excerpt":"The party breaks out of Velkynvelve."}
  @support {"assertion":"The party descends the long stair","chapter":3,"target":"003.02","excerpt":"The party descends the long stair."}
- A claim about a later chapter. [ch 004 / 004.01]

## Concluded
- The escape from Velkynvelve ends at the foot of the stair. [ch 003 / 003.02]
  @support {"assertion":"The escape from Velkynvelve ends at the foot of the stair.","chapter":3,"target":"003.02","excerpt":"The escape from Velkynvelve ends at the foot of the stair."}

## Threads
- [ADVANCED] **The signet ring** — Ilvara watches the escape without a word. [ch 003 / 003.01]
  @support {"assertion":"Ilvara watches the escape without a word.","chapter":3,"target":"003.01","excerpt":"Ilvara watches the escape without a word."}
- The thread with no tag. [ch 003 / 003.01]

## NPC Status
- Thorin Giantfriend | Alive | the long stair | Leads the party [ch 003 / NPCs]
  @support {"assertion":"Thorin Giantfriend is alive","chapter":3,"target":"npcs","excerpt":"Thorin Giantfriend is alive."}
  @support {"assertion":"Thorin Giantfriend is at the long stair","chapter":3,"target":"npcs","excerpt":"Thorin Giantfriend is at the long stair."}
  @support {"assertion":"Thorin Giantfriend leads the party","chapter":3,"target":"npcs","excerpt":"Thorin Giantfriend leads the party."}
- Sarith Kzekarit | Alive | the landing | Gave up the chase [ch 003 / 003.02]
  @support {"assertion":"Sarith Kzekarit is alive","chapter":3,"target":"003.02","excerpt":"Sarith Kzekarit is alive."}
  @support {"assertion":"Sarith Kzekarit is at the landing","chapter":3,"target":"003.02","excerpt":"Sarith Kzekarit is at the landing."}
  @support {"assertion":"Sarith Kzekarit gave up the chase","chapter":3,"target":"003.02","excerpt":"Sarith Kzekarit gave up the chase."}

## World
- [LOCATION] **The Long Stair** — A spiral stair cut into the cavern wall. [ch 003 / Locations]
  @support {"assertion":"The Long Stair is A spiral stair cut into the cavern wall.","chapter":3,"target":"locations","excerpt":"A spiral stair cut into the cavern wall"}
- [NPC] **Thorin Giantfriend** — A dwarf who has joined the party. [ch 003 / npcs]
  @support {"assertion":"Thorin Giantfriend is A dwarf who has joined the party.","chapter":3,"target":"npcs","excerpt":"A dwarf who has joined the party"}
- [NPC] **Ilvara** — She said "the web is a lie" and nothing else. [ch 003 / 003.01]

## Party
- **Party** — The party stands at the foot of the long stair. [ch 003 / end]
  @support {"assertion":"The party stands at the foot of the long stair.","chapter":3,"target":"end","excerpt":"The party stands at the foot of the long stair"}
""",
    4: """\
## Events
- Sarith dies at the foot of the stair. [ch 004 / 004.01]
  @support {"assertion":"Sarith dies at the foot of the stair.","chapter":4,"target":"004.01","excerpt":"Sarith dies at the foot of the stair."}
- Ilvara Mizzrym is struck down in the doorway. [ch 004 / 004.02]
  @support {"assertion":"Ilvara Mizzrym is struck down in the doorway.","chapter":4,"target":"004.02","excerpt":"Ilvara Mizzrym was struck down in the doorway"}

## Concluded
- The fight at the gate ends with Sarith's death and Kalan holding the gate. [ch 004 / 004.01]
  @support {"assertion":"The fight at the gate ends with Sarith's death and Kalan holding the gate.","chapter":4,"target":"004.01","excerpt":"The fight at the gate ends with Sarith's death and Kalan holding the gate."}

## Threads
- [RESOLVED] **The signet ring** — Nobody could say what became of the signet ring. [ch 004 / 004.02]
  @support {"assertion":"Nobody could say what became of the signet ring.","chapter":4,"target":"004.02","excerpt":"Nobody could say what became of the signet ring"}

## NPC Status
- Sarith | Dead | the foot of the stair | — [ch 004 / 004.01]
  @support {"assertion":"Sarith is dead","chapter":4,"target":"004.01","excerpt":"Sarith is dead."}
  @support {"assertion":"Sarith is at the foot of the stair","chapter":4,"target":"004.01","excerpt":"Sarith is at the foot of the stair."}
- Ilvara Mizzrym | Dead | the doorway | — [ch 004 / 004.02]
  @support {"assertion":"Ilvara Mizzrym is dead","chapter":4,"target":"004.02","excerpt":"Ilvara Mizzrym is dead"}
  @support {"assertion":"Ilvara Mizzrym is at the doorway","chapter":4,"target":"004.02","excerpt":"Ilvara Mizzrym is at the doorway."}
- Kalan | Alive | the gate | Holds the gate [ch 004 / 004.01]
  @support {"assertion":"Kalan is alive","chapter":4,"target":"004.01","excerpt":"Kalan is alive."}
  @support {"assertion":"Kalan is at the gate","chapter":4,"target":"004.01","excerpt":"Kalan is at the gate."}
  @support {"assertion":"Kalan holds the gate","chapter":4,"target":"004.01","excerpt":"Kalan holds the gate."}

## World
- [NPC] **Kalan** — A drow who now holds the gate. [ch 004 / npcs]
  @support {"assertion":"Kalan is A drow who now holds the gate.","chapter":4,"target":"npcs","excerpt":"A drow who now holds the gate"}
- [THREAT] **Kalan at the gate** — Kalan holds the gate of Velkynvelve. [ch 004 / 004.01]
  @support {"assertion":"Kalan holds the gate of Velkynvelve.","chapter":4,"target":"004.01","excerpt":"Kalan holds the gate of Velkynvelve."}

## Party
- **Party** — The party holds the gate of Velkynvelve. [ch 004 / end]
  @support {"assertion":"The party holds the gate of Velkynvelve.","chapter":4,"target":"end","excerpt":"The party holds the gate of Velkynvelve"}
""",
    5: """\
## Events
- The party rests and speaks of Ilvara Mizzrym's death. [ch 005 / 005.01]
  @support {"assertion":"The party rests and speaks of Ilvara Mizzrym's death.","chapter":5,"target":"005.01","excerpt":"The party rests and speaks of Ilvara Mizzrym's death."}

## Concluded
- (none)

## Threads
- [ADVANCED] **Kalan's intentions** — The party wonders what Kalan might do next. [ch 005 / 005.01]
  @support {"assertion":"The party wonders what Kalan might do next.","chapter":5,"target":"005.01","excerpt":"The party wonders what Kalan might do next."}

## NPC Status
- Kalan | Unknown | — | — [ch 005 / 005.01]
  @support {"assertion":"Kalan","chapter":5,"target":"005.01","excerpt":"Kalan's whereabouts are unknown."}

## World
- [LOCATION] **Velkynvelve** — The party rests at its gate. [ch 005 / end]
  @support {"assertion":"The party rests at Velkynvelve's gate.","chapter":5,"target":"end","excerpt":"The party rests at Velkynvelve's gate."}

## Party
- **Party** — The party rests at the gate of Velkynvelve. [ch 005 / end]
  @support {"assertion":"The party rests at the gate of Velkynvelve.","chapter":5,"target":"end","excerpt":"The party rests at the gate of Velkynvelve"}
""",
}


def attached_support(assertion: str, target: str, excerpt: str | None = None) -> str:
    return "  @support " + json.dumps({
        "assertion": assertion, "chapter": int(target.split(".")[0]), "target": target,
        "excerpt": excerpt or assertion,
    })


def run_cli(args: list[str]) -> tuple[int, str, str]:
    """Run ``summary_native.cli.main`` and return ``(exit_code, stdout, stderr)``."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = main(list(args))
    return rc, out.getvalue(), err.getvalue()


def common(root: Path) -> list[str]:
    return [
        "--config", str(root / "config" / "config.yaml"),
        "--summaries-dir", str(root / "docs" / "summaries"),
        "--since", str(SINCE), "--until", str(UNTIL),
    ]


def state_campaign(tmp_path: Path) -> Path:
    """Copy the fixture under ``tmp_path`` and build its corpus; return the campaign root."""
    root = tmp_path / "camp"
    shutil.copytree(STATE_FIXTURE, root)
    rc, out, err = run_cli(["build", *common(root)])
    assert rc == 0, f"fixture build failed ({rc}):\n{out}\n{err}"
    return root


def range_dir(root: Path) -> Path:
    return root / "docs" / "summary_native" / RANGE_NAME


def notes_dir(root: Path) -> Path:
    return range_dir(root) / schema.STATE_DIR / "notes"


def extract_args(root: Path, *extra: str) -> list[str]:
    return [
        "extract", *common(root), "--chunk-chars", "1",
        "--backend", "dgx", "--model", "fake-model", "--endpoint", "http://spark:8001/v1", *extra,
    ]


def audit_args(root: Path, *extra: str) -> list[str]:
    return [
        "audit", *common(root), "--track-file", "docs/tracking/tracking.txt",
        "--backend", "dgx", "--model", "fake-model", "--endpoint", "http://spark:8001/v1", *extra,
    ]


def audit_dir(root: Path) -> Path:
    return range_dir(root) / schema.STATE_DIR / "audit"


class _Anything(list):
    """A /models listing that serves whatever model is asked for."""

    def __contains__(self, item):
        return True


class FakeModels:
    """Records every extraction and prose call and answers from canned text."""

    def __init__(self) -> None:
        self.extract_calls: list[dict] = []
        self.prose_calls: list[dict] = []
        self.fail_chunks: dict[str, int] = {}  # chapter range -> number of calls that raise
        self.prose_override: dict[str, str] = {}  # heading -> full output text
        self.prose_missing: set[str] = set()  # headings the model "forgets"
        self.served: dict[str, list[str]] = {}  # endpoint -> model ids its /models lists (default: any asked)
        self.unreachable: set[str] = set()  # endpoints whose /models raises
        self.preflighted: list[str] = []  # every endpoint asked, in order
        self.audit_calls: list[dict] = []
        self.audit_fail: dict[str, int] = {}  # item id -> number of calls that raise
        self.audit_answers: dict[str, str] = {}  # item id -> the judge's full answer (default: NOT SHOWN)
        self.client_args: list[dict] = []  # (backend, model, effort, endpoint) each client was built with

    def served_models(self, endpoint):
        self.preflighted.append(endpoint)
        if endpoint in self.unreachable:
            raise OSError("connection refused")
        return self.served.get(endpoint) or _Anything()

    def make_client(self, args, **kw):
        self.client_args.append({
            "backend": getattr(args, "backend", None), "model": getattr(args, "model", None),
            "effort": getattr(args, "claude_code_effort", None), "endpoint": kw.get("endpoint"),
        })
        return kw.get("endpoint") or object()

    def extract_render(self, client, system, user, model, max_tokens):
        rng = re.search(r"CHAPTERS IN THIS CHUNK: (\d{3}-\d{3})", user).group(1)
        self.extract_calls.append({"range": rng, "system": system, "user": user, "model": model})
        left = self.fail_chunks.get(rng, 0)
        if left:
            self.fail_chunks[rng] = left - 1
            raise RuntimeError(f"upstream failure for {rng}")
        return CANNED[int(rng[:3])]

    def audit_render(self, client, system, user, model, max_tokens):
        item_id = re.search(r"^TRACKING ITEM .*?: \[(A\d+)\]", user, re.M).group(1)
        self.audit_calls.append({"id": item_id, "system": system, "user": user, "model": model})
        left = self.audit_fail.get(item_id, 0)
        if left:
            self.audit_fail[item_id] = left - 1
            raise RuntimeError(f"upstream failure for {item_id}")
        return self.audit_answers.get(item_id, "NOT SHOWN\nThe candidate chapters do not show it.\n")

    def prose_render(self, client, system, user, model, max_tokens):
        heading = re.search(r"^SECTION: (## .+)$", user, re.M).group(1)
        self.prose_calls.append({"heading": heading, "system": system, "user": user, "model": model})
        if heading in self.prose_missing:
            return "I could not write that section.\n"
        if heading in self.prose_override:
            return self.prose_override[heading]
        return f"{heading}\n\nProse for {heading[3:]} [ch 004 / 004.01].\n"


def fake_models(monkeypatch) -> FakeModels:
    fm = FakeModels()
    monkeypatch.setattr(extract, "render_part", fm.extract_render)
    monkeypatch.setattr(extract, "client_from_args", fm.make_client)
    monkeypatch.setattr(extract, "_served_models", fm.served_models)
    monkeypatch.setattr(audit, "render_part", fm.audit_render)
    monkeypatch.setattr(audit, "client_from_args", fm.make_client)
    monkeypatch.setattr(synth, "render_part", fm.prose_render)
    monkeypatch.setattr(synth, "client_from_args", fm.make_client)
    return fm
