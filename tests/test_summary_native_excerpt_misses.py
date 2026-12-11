"""The excerpt-miss diagnostic (spec 060, SC-002): every kind of miss is named, and it only reads."""
import json
from pathlib import Path

from pipelines.summary_native import excerpt_misses

SCENES = {
    "002.01": "Mira says “Open the gate” to the guard.\nShe waits at the *iron* gate\nuntil dawn. The Keeper — a priest — nods.",
    "002.02": "Borin hauls the cart up the hill.",
    "002.03": "The dragon circles above the abandoned fortress, wings blotting out the pale sun.",
}


def _campaign(tmp_path: Path, excerpts: list[tuple[str, str, dict]]) -> Path:
    summaries = tmp_path / "docs" / "summaries"
    summaries.mkdir(parents=True)
    body = "".join(f"### {t} Scene\n\n{text}\n\n" for t, text in SCENES.items())
    (summaries / "002-x.md").write_text(f"# Chapter 2\n\n## Scenes\n\n{body}")
    nd = tmp_path / "docs" / "summary_native" / "ch002-002" / "state" / "notes"
    nd.mkdir(parents=True)
    (nd / "manifest.json").write_text(json.dumps({"kind": "state_notes", "range": {"since": 2, "until": 2}}))
    lines = ["## Events"]
    for target, excerpt, extra in excerpts:
        ref = {"assertion": "x", "chapter": 2, "target": target, "excerpt": excerpt, **extra}
        lines += [f"- A note. [ch 002 / {target}]", "  @support " + json.dumps(ref, ensure_ascii=False)]
    (nd / "chunk01.002-002.out.md").write_text("\n".join(lines) + "\n")
    return tmp_path / "docs" / "summary_native" / "ch002-002"


def test_every_kind_of_miss_is_named(tmp_path):
    rng = _campaign(tmp_path, [
        ("002.01", 'Mira says "Open the gate" to the guard.', {}),                  # located after folding: not a miss
        ("002.01", "Zzyzx quarrels with Qwerty", {}),                                                # absent from the source
        ("002.01", "The Keeper - a priest - nods", {}),                              # a dash
        ("002.01", "She waits at the iron gate\nuntil dawn", {}),                    # emphasis
        ("002.01", "She waits at the *iron* gate until dawn", {}),                   # whitespace (a line wrap)
        ("002.01", "SHE WAITS AT THE *IRON* GATE\nUNTIL DAWN", {}),                  # case (the last step needed)
        ("002.01", "She waits at the *iron* gate\nuntil dawn.", {"offset": 0}),      # wrong offset: it is elsewhere
        ("002.01", "Borin hauls the cart up the hill.", {}),                         # in another target
        ("002.03", "The dragon circles above the abandoned fortress, wings blotting out the pale moon.", {}),
        ("002.03", "A kobold sells maps outside the market square.", {}),            # absent
    ])
    read, misses = excerpt_misses.scan(rng, rng.parents[1] / "summaries")
    assert read == 10
    assert dict(misses) == {"dash": 1, "emphasis": 1, "whitespace": 1, "case": 1, "wrong-offset": 1, "other-target": 1,
                            "near-copy": 1, "absent": 2}
    assert misses["quote-only"] == 0


def test_the_cli_prints_every_category_and_writes_nothing(tmp_path, capsys):
    rng = _campaign(tmp_path, [("002.01", "Zzyzx quarrels with Qwerty", {})])
    before = sorted(p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*"))
    assert excerpt_misses.main(["--range", str(rng)]) == 0
    out = capsys.readouterr().out
    assert "1 support lines read; 1 do not occur" in out
    for name in excerpt_misses.CATEGORIES:
        assert f"  {name}: " in out
    assert "  quote-only: 0" in out and "  absent: 1" in out
    assert sorted(p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*")) == before


def test_an_unreadable_range_exits_2(tmp_path, capsys):
    assert excerpt_misses.main(["--range", str(tmp_path / "docs" / "summary_native" / "ch002-009")]) == 2
    assert "cannot read" in capsys.readouterr().err
