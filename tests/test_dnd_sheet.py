"""Tests for dnd_sheet.py's --batch wiring (feature 004-claude-api-batch).

dnd_sheet's docstring says "no vision required": pdf_to_markdown extracts
plain text via PyMuPDF and sends it to Claude as a string, not a multimodal
content-block list (despite stale docs elsewhere describing a vision path).
These tests assert that exact string is what reaches run_single_batch's
`user` param, mirroring what call_api receives on the non-batch path.
extract_text (the actual PyMuPDF call) is monkeypatched out — these tests
are about the --batch routing, not PDF parsing.
"""
import errno
import multiprocessing
import os
import stat
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from pipelines.content_ingest import dnd_sheet  # noqa: E402


class FakeCallAPI:
    def __init__(self):
        self.calls = []

    def __call__(self, client, system, content, model, *args, **kwargs):
        self.calls.append({"system": system, "content": content, "model": model,
                           "kwargs": kwargs})
        return "# Test Character\n"


class FakeRunSingleBatch:
    def __init__(self):
        self.calls = []

    def __call__(self, client, *, system, user, model, max_tokens=8192, **kwargs):
        self.calls.append({"system": system, "user": user, "model": model,
                           "max_tokens": max_tokens})
        return "# Test Character (batched)\n"


class FailingRunSingleBatch:
    def __call__(self, client, *, system, user, model, max_tokens=8192, **kwargs):
        raise RuntimeError("batch item 'single' did not succeed: status=errored error=boom")


@pytest.fixture
def fake_extract_text(monkeypatch):
    monkeypatch.setattr(dnd_sheet, "extract_text", lambda pdf_path: "RAW SHEET TEXT")


@pytest.fixture
def fake_call_api(monkeypatch, fake_extract_text):
    fake = FakeCallAPI()
    monkeypatch.setattr(dnd_sheet, "call_api", fake)
    monkeypatch.setattr(dnd_sheet, "client_from_args", lambda *a, **kw: None)
    return fake


@pytest.fixture
def fake_run_single_batch(monkeypatch, fake_extract_text):
    fake = FakeRunSingleBatch()
    monkeypatch.setattr(dnd_sheet, "run_single_batch", fake)
    monkeypatch.setattr(dnd_sheet, "client_from_args", lambda *a, **kw: None)
    return fake


def _write_pdf_stub(tmp_path: Path) -> Path:
    # extract_text is monkeypatched out, so this file's contents never matter —
    # only its existence (main()'s pre-flight check) does.
    p = tmp_path / "soma.pdf"
    p.write_bytes(b"not a real pdf")
    return p


def test_default_path_uses_call_api_unchanged(monkeypatch, fake_call_api, tmp_path):
    """FR-011: no --batch => call_api called with the plain extracted-text
    string as `content`, no explicit max_tokens (its own 8096 default) —
    exactly as before this feature."""
    pdf = _write_pdf_stub(tmp_path)
    out_dir = tmp_path / "out"
    monkeypatch.setattr(sys, "argv", [
        "dnd_sheet.py", str(pdf), "--output-dir", str(out_dir),
    ])
    dnd_sheet.main()

    assert len(fake_call_api.calls) == 1
    call = fake_call_api.calls[0]
    assert "RAW SHEET TEXT" in call["content"]
    assert isinstance(call["content"], str)
    assert "max_tokens" not in call["kwargs"]
    assert (out_dir / "soma.md").exists()


def test_codex_pdf_ingest_preserves_request_boundary_and_output_path(
    monkeypatch, fake_call_api, tmp_path
):
    """PDF text extraction remains a plain string at the Codex boundary and
    the explicit single-file destination is preserved."""
    pdf = _write_pdf_stub(tmp_path)
    output = tmp_path / "artifacts" / "character.md"
    monkeypatch.setattr(sys, "argv", [
        "dnd_sheet.py", str(pdf),
        "--backend", "codex-cli",
        "--model", "gpt-5-codex",
        "--output", str(output),
    ])
    dnd_sheet.main()

    assert len(fake_call_api.calls) == 1
    call = fake_call_api.calls[0]
    assert call["model"] == "gpt-5-codex"
    assert "RAW SHEET TEXT" in call["content"]
    assert output.read_text(encoding="utf-8") == "# Test Character\n"


def test_batch_flag_passes_same_string_payload_as_user(
    monkeypatch, fake_run_single_batch, tmp_path
):
    """The content-block-or-string payload built for call_api's `content` must
    reach run_single_batch unchanged as `user` — today that payload is a
    plain string (PyMuPDF text extraction), not a vision content-block list."""
    pdf = _write_pdf_stub(tmp_path)
    out_dir = tmp_path / "out"
    monkeypatch.setattr(sys, "argv", [
        "dnd_sheet.py", str(pdf), "--output-dir", str(out_dir), "--batch",
    ])
    dnd_sheet.main()

    assert len(fake_run_single_batch.calls) == 1
    call = fake_run_single_batch.calls[0]
    assert isinstance(call["user"], str)
    assert "RAW SHEET TEXT" in call["user"]
    assert call["max_tokens"] == 8096  # mirrors call_api's own default
    assert (out_dir / "soma.md").read_text(encoding="utf-8").startswith("# Test Character (batched)")


def test_batch_failure_exits_nonzero(monkeypatch, fake_extract_text, tmp_path, capsys):
    pdf = _write_pdf_stub(tmp_path)
    out_dir = tmp_path / "out"
    monkeypatch.setattr(dnd_sheet, "run_single_batch", FailingRunSingleBatch())
    monkeypatch.setattr(dnd_sheet, "client_from_args", lambda *a, **kw: None)
    monkeypatch.setattr(sys, "argv", [
        "dnd_sheet.py", str(pdf), "--output-dir", str(out_dir), "--batch",
    ])

    with pytest.raises(SystemExit) as exc_info:
        dnd_sheet.main()

    assert exc_info.value.code == 1
    err = capsys.readouterr().err
    assert "Error: batch item failed:" in err


# ══ Feature 008: roster-named sheets & level archival ══════════════════════
#
# The converter is stubbed out entirely in this block (no API call, no PDF
# parsing) — what is under test is the orchestration around it: attribution,
# where the file lands, what is refused, and what a refusal leaves on disk.

import textwrap  # noqa: E402


def _sheet_markdown(name: str, player: str = "Kostadis",
                    class_level: str = "Druid 6", frontmatter: bool = True) -> str:
    """What the model returns for one character — the two identity channels."""
    body = textwrap.dedent(f"""\
        # {name}

        ## Identity
        - **Class & Level:** {class_level}
        - **Species:** Human
        - **Player:** {player}

        ## Combat
        - **HP:** 40
        """)
    if not frontmatter:
        return body
    return textwrap.dedent(f"""\
        ---
        name: {name}
        player: {player}
        species: Human
        class_level: {class_level}
        subclass: ""
        ---
        """) + body


def _campaign(tmp_path: Path, roster_yaml: str) -> Path:
    """A campaign tree shaped like Phandalin's: config/ beside docs/party/."""
    (tmp_path / "config").mkdir()
    (tmp_path / "docs" / "party").mkdir(parents=True)
    (tmp_path / "config" / "party.yaml").write_text(
        textwrap.dedent(roster_yaml), encoding="utf-8"
    )
    return tmp_path


PHANDALIN_ROSTER = """\
    characters:
    - name: Soma
      sheet: docs/party/Soma.md
      dndbeyond_id: 4271883
    - name: Brewbarry
      sheet: docs/party/Brewbarry.md
      dndbeyond_id: 67390528
    - name: Unmapped
      sheet: docs/party/Unmapped.md
"""


@pytest.fixture
def stub_convert(monkeypatch):
    """Replace the whole API round trip; record which PDFs reached it."""
    seen: list[str] = []

    def _convert(client, pdf_path, model, batch=False):
        seen.append(pdf_path.stem)
        return _sheet_markdown(pdf_path.stem)

    monkeypatch.setattr(dnd_sheet, "pdf_to_markdown", _convert)
    monkeypatch.setattr(dnd_sheet, "client_from_args", lambda *a, **kw: None)
    return seen


def _pdf(tmp_path: Path, stem: str) -> Path:
    p = tmp_path / f"{stem}.pdf"
    p.write_bytes(b"not a real pdf")
    return p


def _run(monkeypatch, campaign: Path, *argv: str) -> None:
    monkeypatch.chdir(campaign)
    monkeypatch.setattr(sys, "argv", ["dnd_sheet.py", *argv])
    dnd_sheet.main()


# ── User story 2: roster naming ────────────────────────────────────────────

def test_roster_mode_writes_to_the_roster_path(monkeypatch, stub_convert,
                                               tmp_path, capsys):
    """FR-005/FR-002b: the roster names the file, and the run says which entry
    it matched."""
    campaign = _campaign(tmp_path, PHANDALIN_ROSTER)
    pdf = _pdf(tmp_path, "downloader_4271883")
    _run(monkeypatch, campaign, str(pdf), "--party-config", "config/party.yaml")

    written = campaign / "docs" / "party" / "Soma.md"
    assert written.read_text(encoding="utf-8").startswith("---")
    assert not (campaign / "doc").exists()  # nothing landed in the legacy dir
    err = capsys.readouterr().err
    assert "Matched roster entry: Soma" in err
    assert str(written) in err


def test_output_filename_ignores_the_pdf_name(monkeypatch, tmp_path):
    """A D&D Beyond export is called downloader_4271883.pdf; the sheet is Soma.md."""
    campaign = _campaign(tmp_path, PHANDALIN_ROSTER)
    pdf = tmp_path / "downloader_4271883.pdf"
    pdf.write_bytes(b"not a real pdf")
    monkeypatch.setattr(dnd_sheet, "pdf_to_markdown",
                        lambda *a, **kw: _sheet_markdown("Brewbarry"))
    monkeypatch.setattr(dnd_sheet, "client_from_args", lambda *a, **kw: None)
    _run(monkeypatch, campaign, str(pdf), "--party-config", "config/party.yaml")

    assert "# Soma\n" in (campaign / "docs/party/Soma.md").read_text()
    assert not (campaign / "docs/party/Brewbarry.md").exists()
    assert not (campaign / "docs" / "party" / "downloader_4271883.md").exists()


def test_roster_filename_mismatch_prints_the_replacement_line(monkeypatch,
                                                              stub_convert,
                                                              tmp_path, capsys):
    """FR-006/D6: refuse, and hand back a line that can be pasted into the
    roster — never edit party.yaml on the GM's behalf."""
    campaign = _campaign(tmp_path, """\
        characters:
        - name: Soma
          sheet: docs/party/soma.md
          dndbeyond_id: 4271883
    """)
    original = (campaign / "config" / "party.yaml").read_text(encoding="utf-8")
    pdf = _pdf(tmp_path, "downloader_4271883")

    with pytest.raises(SystemExit):
        _run(monkeypatch, campaign, str(pdf), "--party-config", "config/party.yaml")

    err = capsys.readouterr().err
    assert "sheet: docs/party/soma.md" in err
    assert "sheet: docs/party/Soma.md" in err
    assert list((campaign / "docs" / "party").iterdir()) == []
    # The roster is hand-authored; this tool never writes to it.
    assert (campaign / "config" / "party.yaml").read_text(encoding="utf-8") == original


def test_missing_sheet_directory_refuses_instead_of_creating_it(monkeypatch,
                                                                stub_convert,
                                                                tmp_path, capsys):
    """Rosters are campaign-root-relative, so running from anywhere else
    resolves the sheet directory outside the campaign. Refuse rather than
    create a stray tree and write a character sheet into it."""
    campaign = _campaign(tmp_path, """\
        characters:
        - name: Soma
          sheet: ../docs/party/Soma.md
          dndbeyond_id: 4271883
    """)
    pdf = _pdf(tmp_path, "downloader_4271883")

    with pytest.raises(SystemExit):
        _run(monkeypatch, campaign, str(pdf), "--party-config", "config/party.yaml")

    assert not (tmp_path.parent / "docs").exists()
    assert "does not exist" in capsys.readouterr().err
    assert stub_convert == []


def test_one_refusal_does_not_stop_the_other_pdfs(monkeypatch, tmp_path, capsys):
    """FR-004: three PDFs, one unattributable — the other two still land."""
    campaign = _campaign(tmp_path, PHANDALIN_ROSTER)
    pdfs = [_pdf(tmp_path, s) for s in ("example_4271883", "Nobody", "example_67390528")]
    monkeypatch.setattr(dnd_sheet, "pdf_to_markdown",
                        lambda client, pdf_path, model, batch=False:
                        _sheet_markdown(pdf_path.stem))
    monkeypatch.setattr(dnd_sheet, "client_from_args", lambda *a, **kw: None)

    with pytest.raises(SystemExit) as exc:
        _run(monkeypatch, campaign, *[str(p) for p in pdfs],
             "--party-config", "config/party.yaml",
             "--players-config", _players(campaign, PLAYERS_YAML.replace("[Soma]", "[Soma, Brewbarry]")))

    assert exc.value.code == 1
    party = campaign / "docs" / "party"
    assert sorted(p.name for p in party.iterdir()) == ["Brewbarry.md", "Soma.md"]
    for name in ("Soma", "Brewbarry"):
        assert "player: Wade" in (party / f"{name}.md").read_text()
    assert "REFUSED Nobody.pdf" in capsys.readouterr().err


# ── User story 1: archival ─────────────────────────────────────────────────

def _existing_sheet(campaign: Path, name: str, class_level: str) -> Path:
    p = campaign / "docs" / "party" / f"{name}.md"
    p.write_text(_sheet_markdown(name, class_level=class_level, frontmatter=False),
                 encoding="utf-8")
    return p


def test_level_up_round_trip(monkeypatch, stub_convert, tmp_path, capsys):
    """FR-011/FR-012/FR-016: the level-5 sheet is retrievable at its archive
    path, the new one is at the roster's path, and the run says both."""
    campaign = _campaign(tmp_path, PHANDALIN_ROSTER)
    old = _existing_sheet(campaign, "Soma", "Druid 5")
    old_text = old.read_text(encoding="utf-8")
    pdf = _pdf(tmp_path, "downloader_4271883")

    _run(monkeypatch, campaign, str(pdf), "--party-config", "config/party.yaml")

    archived = campaign / "docs" / "party" / "old" / "level" / "5" / "Soma.md"
    assert archived.read_text(encoding="utf-8") == old_text
    assert old.exists()                                   # the new sheet is here
    assert old.read_text(encoding="utf-8") != old_text     # and it is the new one
    err = capsys.readouterr().err
    assert f"Archived: {old} -> {archived}  (level 5)" in err


def test_failed_sheet_install_preserves_the_live_sheet_and_allows_retry(
    monkeypatch, stub_convert, tmp_path
):
    campaign = _campaign(tmp_path, PHANDALIN_ROSTER)
    live = _existing_sheet(campaign, "Soma", "Druid 5")
    original = live.read_bytes()
    archived = live.parent / "old" / "level" / "5" / live.name
    pdf = _pdf(tmp_path, "downloader_4271883")
    replace = os.replace
    write_text = Path.write_text

    def fail_install(source, destination):
        if destination == live:
            raise OSError("cannot install sheet")
        return replace(source, destination)

    def fail_in_place_write(path, *args, **kwargs):
        if path == live:
            raise OSError("cannot install sheet")
        return write_text(path, *args, **kwargs)

    with monkeypatch.context() as failure:
        failure.setattr(os, "replace", fail_install)
        failure.setattr(Path, "write_text", fail_in_place_write)
        with pytest.raises(SystemExit, match="1"):
            _run(monkeypatch, campaign, str(pdf), "--party-config", "config/party.yaml")

    assert live.read_bytes() == original
    assert not archived.exists()

    _run(monkeypatch, campaign, str(pdf), "--party-config", "config/party.yaml")
    assert archived.read_bytes() == original
    assert "Druid 6" in live.read_text(encoding="utf-8")


def test_level_up_preserves_access_without_hard_links(monkeypatch, stub_convert, tmp_path):
    campaign = _campaign(tmp_path, PHANDALIN_ROSTER)
    live = _existing_sheet(campaign, "Soma", "Druid 5")
    live.chmod(0o640)
    original = live.read_bytes()
    archived = live.parent / "old" / "level" / "5" / live.name
    pdf = _pdf(tmp_path, "downloader_4271883")

    def link_unavailable(*args, **kwargs):
        raise OSError(errno.EXDEV, "archive is on another filesystem")

    monkeypatch.setattr(os, "link", link_unavailable)
    _run(monkeypatch, campaign, str(pdf), "--party-config", "config/party.yaml")

    assert archived.read_bytes() == original
    assert stat.S_IMODE(archived.stat().st_mode) == 0o640
    assert stat.S_IMODE(live.stat().st_mode) == 0o640


def test_concurrent_first_writes_archive_the_first_installed_sheet(
    monkeypatch, stub_convert, tmp_path,
):
    campaign = _campaign(tmp_path, PHANDALIN_ROSTER)
    pdf = _pdf(tmp_path, "downloader_4271883")
    context = multiprocessing.get_context("fork")
    first_planned = context.Event()
    second_started = context.Event()
    second_planned = context.Event()
    plan_archive = dnd_sheet.plan_archive

    def coordinate_planning(*args):
        plan = plan_archive(*args)
        if multiprocessing.current_process().name == "first-sheet-write":
            first_planned.set()
            assert second_started.wait(5)
            # A converter that can plan before this write has finished will
            # observe an empty slot, so its replacement must be synchronized.
            second_planned.wait(1)
        else:
            second_planned.set()
        return plan

    def convert(level):
        dnd_sheet.pdf_to_markdown = lambda *args, **kwargs: _sheet_markdown(
            "Soma", class_level=f"Druid {level}",
        )
        if level == 7:
            second_started.set()
        _run(monkeypatch, campaign, str(pdf), "--party-config", "config/party.yaml")

    monkeypatch.setattr(dnd_sheet, "plan_archive", coordinate_planning)
    first = context.Process(name="first-sheet-write", target=convert, args=(6,))
    second = context.Process(name="second-sheet-write", target=convert, args=(7,))
    first.start()
    try:
        assert first_planned.wait(5)
        second.start()
        first.join(10)
        second.join(10)
        assert first.exitcode == second.exitcode == 0
    finally:
        for process in (first, second):
            if process.is_alive():
                process.terminate()
                process.join()

    live = campaign / "docs" / "party" / "Soma.md"
    archived = live.parent / "old" / "level" / "6" / live.name
    assert "Druid 6" in archived.read_text(encoding="utf-8")
    assert "Druid 7" in live.read_text(encoding="utf-8")


def test_an_archive_claimed_after_planning_is_preserved(monkeypatch, stub_convert, tmp_path):
    campaign = _campaign(tmp_path, PHANDALIN_ROSTER)
    live = _existing_sheet(campaign, "Soma", "Druid 5")
    original = live.read_bytes()
    pdf = _pdf(tmp_path, "downloader_4271883")
    plan_archive = dnd_sheet.plan_archive
    archived = live.parent / "old" / "level" / "5" / live.name

    def claim_archive_after_planning(*args):
        plan = plan_archive(*args)
        archived.parent.mkdir(parents=True)
        archived.write_bytes(b"another conversion's archive")
        return plan

    monkeypatch.setattr(dnd_sheet, "plan_archive", claim_archive_after_planning)
    with pytest.raises(SystemExit) as exc:
        _run(monkeypatch, campaign, str(pdf), "--party-config", "config/party.yaml")

    assert exc.value.code == 1
    assert live.read_bytes() == original
    assert archived.read_bytes() == b"another conversion's archive"


def test_rerunning_the_same_conversion_refuses_rather_than_overwriting(
    monkeypatch, stub_convert, tmp_path, capsys
):
    """FR-014. The second run must not quietly destroy what the first archived."""
    campaign = _campaign(tmp_path, PHANDALIN_ROSTER)
    _existing_sheet(campaign, "Soma", "Druid 5")
    pdf = _pdf(tmp_path, "downloader_4271883")
    _run(monkeypatch, campaign, str(pdf), "--party-config", "config/party.yaml")

    archived = campaign / "docs" / "party" / "old" / "level" / "5" / "Soma.md"
    # The sheet just written records Druid 6, so a re-run wants level 6 — force
    # the collision by putting the level back where it was.
    _existing_sheet(campaign, "Soma", "Druid 5")
    kept = archived.read_text(encoding="utf-8")
    capsys.readouterr()

    with pytest.raises(SystemExit) as exc:
        _run(monkeypatch, campaign, str(pdf), "--party-config", "config/party.yaml")

    assert exc.value.code == 1
    assert archived.read_text(encoding="utf-8") == kept
    assert "already exists" in capsys.readouterr().err


def test_a_multiclass_sheet_archives_at_its_total_level(monkeypatch, stub_convert,
                                                       tmp_path, capsys):
    """FR-013, reversing D4. Daein's real value: Fighter 9 / Bard 2 is a level
    11 character by the game's own definition, so the archive has a key."""
    campaign = _campaign(tmp_path, PHANDALIN_ROSTER)
    old = _existing_sheet(campaign, "Soma", "Fighter 9 / Bard 2")
    old_text = old.read_text(encoding="utf-8")
    pdf = _pdf(tmp_path, "downloader_4271883")

    _run(monkeypatch, campaign, str(pdf), "--party-config", "config/party.yaml")

    archived = campaign / "docs" / "party" / "old" / "level" / "11" / "Soma.md"
    assert archived.read_text(encoding="utf-8") == old_text
    assert old.read_text(encoding="utf-8") != old_text
    assert "(level 11)" in capsys.readouterr().err


def test_a_class_recorded_without_a_level_still_refuses(monkeypatch, stub_convert,
                                                        tmp_path, capsys):
    """The readable half is not a total. Summing 9 and nothing would file the
    sheet under a level the character is not."""
    campaign = _campaign(tmp_path, PHANDALIN_ROSTER)
    old = _existing_sheet(campaign, "Soma", "Fighter 9 / Bard")
    old_text = old.read_text(encoding="utf-8")
    pdf = _pdf(tmp_path, "downloader_4271883")

    with pytest.raises(SystemExit):
        _run(monkeypatch, campaign, str(pdf), "--party-config", "config/party.yaml")

    assert old.read_text(encoding="utf-8") == old_text
    assert not (campaign / "docs" / "party" / "old").exists()
    assert '"Fighter 9 / Bard"' in capsys.readouterr().err


def test_nothing_is_touched_before_the_api_call_returns(monkeypatch, tmp_path):
    """FR-015/D7 — the crash-safety guarantee, stated as a test: with the
    converter failing, the character must still have their sheet and no
    archive directory may exist. This is why no rollback path is needed."""
    campaign = _campaign(tmp_path, PHANDALIN_ROSTER)
    old = _existing_sheet(campaign, "Soma", "Druid 5")
    old_text = old.read_text(encoding="utf-8")
    pdf = _pdf(tmp_path, "downloader_4271883")

    def _boom(*a, **kw):
        raise RuntimeError("the API call died mid-run")

    monkeypatch.setattr(dnd_sheet, "pdf_to_markdown", _boom)
    monkeypatch.setattr(dnd_sheet, "client_from_args", lambda *a, **kw: None)

    with pytest.raises(SystemExit, match="1"):
        _run(monkeypatch, campaign, str(pdf), "--party-config", "config/party.yaml")

    assert old.read_text(encoding="utf-8") == old_text
    assert not (campaign / "docs" / "party" / "old").exists()


# ── User story 3: the player behind the character ──────────────────────────

PLAYERS_YAML = """\
    players:
    - id: wade
      name: Wade
      display_names: [Wade]
      plays: [Soma]
"""


def _players(campaign: Path, body: str = PLAYERS_YAML) -> str:
    """Write config/players.yaml; return the argv path.

    Feature 009 moved the player out of the roster: ``party.yaml`` describes a
    character and its files, ``players.yaml`` describes the human. What
    ``dnd_sheet`` stamps into a converted sheet is a **rendered copy** of that
    person's name — nothing reads it back, so re-running the conversion is what
    refreshes it.
    """
    (campaign / "config" / "players.yaml").write_text(
        textwrap.dedent(body), encoding="utf-8"
    )
    return "config/players.yaml"


def test_roster_player_replaces_the_downloaders_name(monkeypatch, stub_convert,
                                                     tmp_path, capsys):
    """FR-008: the stub converter stamps 'Kostadis' into every sheet, exactly
    as a D&D Beyond download does — that is the GM, not the player."""
    campaign = _campaign(tmp_path, PHANDALIN_ROSTER)
    players = _players(campaign)
    pdf = _pdf(tmp_path, "downloader_4271883")
    _run(monkeypatch, campaign, str(pdf), "--party-config", "config/party.yaml",
         "--players-config", players)

    written = (campaign / "docs" / "party" / "Soma.md").read_text(encoding="utf-8")
    assert "player: Wade" in written
    assert "- **Player:** Wade" in written
    assert "Kostadis" not in written
    assert "Player: Kostadis -> Wade  (from players.yaml)" in capsys.readouterr().err


def test_the_substitution_does_not_revert_on_a_second_conversion(monkeypatch,
                                                                 stub_convert,
                                                                 tmp_path):
    campaign = _campaign(tmp_path, PHANDALIN_ROSTER)
    players = _players(campaign)
    pdf = _pdf(tmp_path, "downloader_4271883")
    _run(monkeypatch, campaign, str(pdf), "--party-config", "config/party.yaml",
         "--players-config", players)
    # Bump the level so the second run has a free archive slot.
    sheet = campaign / "docs" / "party" / "Soma.md"
    sheet.write_text(sheet.read_text(encoding="utf-8").replace("Druid 6", "Druid 5"),
                     encoding="utf-8")
    _run(monkeypatch, campaign, str(pdf), "--party-config", "config/party.yaml",
         "--players-config", players)

    assert "Kostadis" not in sheet.read_text(encoding="utf-8")
    archived = campaign / "docs" / "party" / "old" / "level" / "5" / "Soma.md"
    assert "player: Wade" in archived.read_text(encoding="utf-8")


def test_a_ragged_model_response_still_rewrites_both_channels(monkeypatch,
                                                              tmp_path):
    """Real model output is not guaranteed to start exactly at `---`. If the
    leading whitespace reached the substitution, the frontmatter would keep the
    downloader's name while the prose showed the recorded player's — a document
    that contradicts itself, which is why `apply_roster_player` writes both
    channels together."""
    campaign = _campaign(tmp_path, PHANDALIN_ROSTER)
    players = _players(campaign)
    pdf = _pdf(tmp_path, "downloader_4271883")
    monkeypatch.setattr(dnd_sheet, "pdf_to_markdown",
                        lambda *a, **kw: "\n\n  " + _sheet_markdown("Soma"))
    monkeypatch.setattr(dnd_sheet, "client_from_args", lambda *a, **kw: None)
    _run(monkeypatch, campaign, str(pdf), "--party-config", "config/party.yaml",
         "--players-config", players)

    written = (campaign / "docs" / "party" / "Soma.md").read_text(encoding="utf-8")
    assert written.startswith("---")
    assert "player: Wade" in written
    assert "- **Player:** Wade" in written
    assert "Kostadis" not in written


def test_nobody_playing_this_character_empties_the_field_and_says_why(
    monkeypatch, stub_convert, tmp_path, capsys,
):
    """FR-009: never carry the downloaded value forward as a fallback. It names
    the downloader, not the player, so keeping it would record the GM as every
    character's player."""
    campaign = _campaign(tmp_path, PHANDALIN_ROSTER)
    players = _players(campaign, "players: []\n")
    pdf = _pdf(tmp_path, "downloader_4271883")
    _run(monkeypatch, campaign, str(pdf), "--party-config", "config/party.yaml",
         "--players-config", players)

    written = (campaign / "docs" / "party" / "Soma.md").read_text(encoding="utf-8")
    assert "Kostadis" not in written
    assert "nobody in players.yaml plays this character" in capsys.readouterr().err


def test_no_players_config_at_all_also_empties_the_field(monkeypatch,
                                                         stub_convert,
                                                         tmp_path, capsys):
    """A campaign that has not been adopted yet still must not have the
    downloader's name stamped into its sheets."""
    campaign = _campaign(tmp_path, PHANDALIN_ROSTER)
    pdf = _pdf(tmp_path, "downloader_4271883")
    _run(monkeypatch, campaign, str(pdf), "--party-config", "config/party.yaml")

    written = (campaign / "docs" / "party" / "Soma.md").read_text(encoding="utf-8")
    assert "Kostadis" not in written


# ── Legacy modes (FR-017, FR-018) ──────────────────────────────────────────

def test_no_party_config_writes_the_pdf_stem_into_doc(monkeypatch, stub_convert,
                                                      tmp_path, capsys):
    """FR-018 and the --output-dir default flip (D11): with no flags at all the
    tool must still write into doc/, exactly as before."""
    campaign = _campaign(tmp_path, PHANDALIN_ROSTER)
    pdf = _pdf(tmp_path, "Soma")
    _run(monkeypatch, campaign, str(pdf))

    assert (campaign / "doc" / "Soma.md").exists()
    assert "roster naming and archival were not applied" in capsys.readouterr().err


def test_explicit_output_suppresses_roster_naming_and_says_so(monkeypatch,
                                                             stub_convert,
                                                             tmp_path, capsys):
    """FR-017: an explicit path wins, and the run states what it skipped."""
    campaign = _campaign(tmp_path, PHANDALIN_ROSTER)
    pdf = _pdf(tmp_path, "Soma")
    out = tmp_path / "elsewhere" / "soma.md"
    _run(monkeypatch, campaign, str(pdf), "--party-config", "config/party.yaml",
         "--output", str(out))

    assert out.exists()
    assert not (campaign / "docs" / "party" / "Soma.md").exists()
    assert "roster naming and archival were skipped" in capsys.readouterr().err


def test_explicit_output_dir_also_suppresses_roster_naming(monkeypatch,
                                                           stub_convert,
                                                           tmp_path, capsys):
    campaign = _campaign(tmp_path, PHANDALIN_ROSTER)
    pdf = _pdf(tmp_path, "Soma")
    _run(monkeypatch, campaign, str(pdf), "--party-config", "config/party.yaml",
         "--output-dir", str(tmp_path / "out"))

    assert (tmp_path / "out" / "Soma.md").exists()
    assert not (campaign / "docs" / "party" / "Soma.md").exists()
    assert "roster naming and archival were skipped" in capsys.readouterr().err


@pytest.mark.parametrize("roster_contents", [None, "characters: [", ""])
def test_unusable_party_config_refuses_without_fallback(
    monkeypatch, tmp_path, capsys, roster_contents,
):
    campaign = _campaign(tmp_path, PHANDALIN_ROSTER)
    roster = tmp_path / "config/broken.yaml"
    if roster_contents is not None:
        roster.write_text(roster_contents)
    pdf = _pdf(tmp_path, "downloader_4271883")
    monkeypatch.setattr(dnd_sheet, "client_from_args", lambda *a: pytest.fail("client created"))

    with pytest.raises(SystemExit, match="1"):
        _run(monkeypatch, campaign, str(pdf), "--party-config", str(roster))

    assert not (campaign / "doc").exists()
    assert f"REFUSED {pdf.name}: cannot use {roster}" in capsys.readouterr().err


def test_aliased_pdf_is_written_with_roster_identity(monkeypatch, stub_convert, tmp_path):
    roster = PHANDALIN_ROSTER.replace("sheet: docs/party/Soma.md", 'sheet: docs/party/Soma.md\n      sheet_name: Somma')
    campaign = _campaign(tmp_path, roster)
    pdf = _pdf(tmp_path, "Somma_4271883")
    _run(monkeypatch, campaign, str(pdf), "--party-config", "config/party.yaml")
    written = (campaign / "docs/party/Soma.md").read_text()
    assert "# Soma\n" in written
    assert "name: Soma\n" in written
    assert "Somma" not in written


def test_renamed_export_is_refused_before_creating_client(monkeypatch, tmp_path, capsys):
    campaign = _campaign(tmp_path, PHANDALIN_ROSTER)
    pdf = _pdf(tmp_path, "Soma")
    monkeypatch.setattr(
        dnd_sheet, "client_from_args", lambda *a: pytest.fail("client created for renamed export")
    )

    with pytest.raises(SystemExit, match="1"):
        _run(monkeypatch, campaign, str(pdf), "--party-config", "config/party.yaml")

    assert "original D&D Beyond export filename" in capsys.readouterr().err
    assert not list((campaign / "docs/party").iterdir())


def test_mixed_batch_reports_every_input_before_converting_independent_sheet(
    monkeypatch, tmp_path, capsys,
):
    campaign = _campaign(tmp_path, PHANDALIN_ROSTER)
    soma = _existing_sheet(campaign, "Soma", "Druid 5")
    brewbarry = _existing_sheet(campaign, "Brewbarry", "Fighter 4")
    prior_soma = soma.read_bytes()
    prior_brewbarry = brewbarry.read_bytes()
    filenames = [
        "prefix_changed_4271883", "Brewbarry", "account_919191",
        "first_67390528", "second_00067390528",
    ]
    paths = [_pdf(tmp_path, stem) for stem in filenames]
    clients = []
    converted = []

    def make_client(*args):
        report = capsys.readouterr().err
        assert "Matched roster entry: Soma" in report
        for path in paths[1:]:
            assert f"REFUSED {path.name}" in report
        assert "no mapping" in report
        assert "multiple inputs compete" in report
        clients.append(True)

    def convert(client, path, model, batch=False):
        converted.append(path.name)
        return _sheet_markdown("Brewbarry")

    monkeypatch.setattr(dnd_sheet, "client_from_args", make_client)
    monkeypatch.setattr(dnd_sheet, "pdf_to_markdown", convert)
    with pytest.raises(SystemExit, match="1"):
        _run(
            monkeypatch, campaign, *map(str, paths),
            "--party-config", "config/party.yaml",
            "--players-config", _players(campaign, PLAYERS_YAML.replace("[Soma]", "[Soma, Brewbarry]")),
        )
    assert clients == [True]
    assert converted == [paths[0].name]
    assert brewbarry.read_bytes() == prior_brewbarry
    assert (soma.parent / "old/level/5/Soma.md").read_bytes() == prior_soma
    assert "# Soma\n" in soma.read_text()
    assert "player: Wade" in soma.read_text()
    assert f"Saved to: {soma}" in capsys.readouterr().err


def test_hand_edited_duplicate_id_refuses_only_the_ambiguous_mapping(
    monkeypatch, tmp_path, capsys, stub_convert,
):
    roster = PHANDALIN_ROSTER.replace(
        "sheet: docs/party/Unmapped.md", "sheet: docs/party/Unmapped.md\n      dndbeyond_id: '04271883'",
    )
    campaign = _campaign(tmp_path, roster)
    ambiguous = _pdf(tmp_path, "account_4271883")
    valid = _pdf(tmp_path, "account_67390528")

    with pytest.raises(SystemExit, match="1"):
        _run(monkeypatch, campaign, str(ambiguous), str(valid), "--party-config", "config/party.yaml")

    assert stub_convert == [valid.stem]
    assert "4271883 is ambiguous in config/party.yaml (Soma, Unmapped)" in capsys.readouterr().err
    assert (campaign / "docs/party/Brewbarry.md").exists()
    assert not (campaign / "docs/party/Soma.md").exists()


def test_missing_unreadable_repeated_and_renamed_symlink_paths_are_refused(
    monkeypatch, tmp_path, capsys,
):
    campaign = _campaign(tmp_path, PHANDALIN_ROSTER)
    valid = _pdf(tmp_path, "account_4271883")
    renamed = tmp_path / "Soma.pdf"
    renamed.symlink_to(valid)
    unreadable = _pdf(tmp_path, "account_67390528")
    missing = tmp_path / "missing_4271883.pdf"
    original_open = Path.open

    def open_file(path, *args, **kwargs):
        if path == unreadable:
            raise PermissionError(f"Permission denied: {path}")
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", open_file)
    monkeypatch.setattr(dnd_sheet, "client_from_args", lambda *a: pytest.fail("client created"))
    with pytest.raises(SystemExit, match="1"):
        _run(
            monkeypatch, campaign, str(valid), str(valid), str(renamed), str(unreadable),
            str(missing), "--party-config", "config/party.yaml",
        )
    report = capsys.readouterr().err
    assert report.count(f"REFUSED {valid.name}: multiple inputs") == 2
    assert f"REFUSED {renamed.name}: use the original" in report
    assert f"REFUSED {unreadable.name}: Permission denied" in report
    assert f"REFUSED {missing.name}:" in report
    assert list((campaign / "docs/party").iterdir()) == []


def test_distinct_mappings_with_a_shared_destination_are_refused(monkeypatch, tmp_path, capsys):
    campaign = _campaign(tmp_path, PHANDALIN_ROSTER)
    target = tmp_path / "docs/party/shared.md"
    target.touch()
    for name in ("Soma", "Brewbarry"):
        (target.parent / f"{name}.md").symlink_to(target)
    pdfs = [_pdf(tmp_path, stem) for stem in ("account_4271883", "account_67390528")]
    monkeypatch.setattr(dnd_sheet, "client_from_args", lambda *a: pytest.fail("client created"))

    with pytest.raises(SystemExit, match="1"):
        _run(monkeypatch, campaign, *map(str, pdfs), "--party-config", "config/party.yaml")

    report = capsys.readouterr().err
    assert report.count("multiple inputs compete") == 2
    assert target.read_bytes() == b""


@pytest.mark.parametrize("failure", ["conversion", "no-title", "mapping", "write"])
def test_failed_item_preserves_sheet_and_archive_and_other_items_continue(
    monkeypatch, tmp_path, capsys, failure,
):
    campaign = _campaign(tmp_path, PHANDALIN_ROSTER)
    live = _existing_sheet(campaign, "Soma", "Druid 5")
    prior = live.read_bytes()
    original = os.replace
    soma = _pdf(tmp_path, "account_4271883")
    brewbarry = _pdf(tmp_path, "account_67390528")
    seen = []

    def move(source, destination):
        if destination == live and failure == "write":
            raise OSError("cannot install sheet")
        return original(source, destination)

    def convert(client, path, model, batch=False):
        seen.append(path)
        if path == soma:
            if failure == "conversion":
                raise RuntimeError("conversion broke")
            if failure == "no-title":
                return "The PDF could not be read."
            if failure == "mapping":
                (campaign / "config/party.yaml").write_text(textwrap.dedent(
                    PHANDALIN_ROSTER.replace("dndbeyond_id: 4271883", "dndbeyond_id: 91234")
                ))
        return _sheet_markdown("Other")

    monkeypatch.setattr(dnd_sheet, "client_from_args", lambda *a: None)
    monkeypatch.setattr(dnd_sheet, "pdf_to_markdown", convert)
    monkeypatch.setattr(os, "replace", move)
    with pytest.raises(SystemExit, match="1"):
        _run(monkeypatch, campaign, str(soma), str(brewbarry), "--party-config", "config/party.yaml")

    assert seen == [soma, brewbarry]
    assert live.read_bytes() == prior
    assert not (live.parent / "old/level/5/Soma.md").exists()
    assert (live.parent / "Brewbarry.md").exists()
    message = {
        "conversion": "conversion failed",
        "no-title": "without a Markdown title",
        "mapping": "roster attribution changed during conversion",
        "write": "could not write sheet",
    }[failure]
    assert message in capsys.readouterr().err


@pytest.mark.parametrize("pdfs, expected", [
    ([], "required"),
    (["a.pdf", "--party-config", ""], "--party-config requires a path"),
    (["a.pdf", "b.pdf", "--output", "sheet.md"], "--output requires exactly one PDF"),
])
def test_invalid_selection_stops_before_creating_client(monkeypatch, tmp_path, capsys, pdfs, expected):
    monkeypatch.setattr(dnd_sheet, "client_from_args", lambda *a: pytest.fail("client created"))
    with pytest.raises(SystemExit, match="2"):
        _run(monkeypatch, tmp_path, *pdfs)
    assert expected in capsys.readouterr().err


def test_roster_rename_keeps_export_id_and_current_sheet_custody(monkeypatch, tmp_path):
    roster = PHANDALIN_ROSTER.replace("Soma", "Soma Vale")
    campaign = _campaign(tmp_path, roster)
    live = _existing_sheet(campaign, "Soma Vale", "Druid 5")
    prior = live.read_bytes()
    pdf = _pdf(tmp_path, "account_4271883")
    monkeypatch.setattr(dnd_sheet, "client_from_args", lambda *a: None)
    monkeypatch.setattr(dnd_sheet, "pdf_to_markdown", lambda *a, **kw: _sheet_markdown("Soma"))

    _run(monkeypatch, campaign, str(pdf), "--party-config", "config/party.yaml")

    assert "# Soma Vale\n" in live.read_text()
    assert (live.parent / "old/level/5/Soma Vale.md").read_bytes() == prior
    assert not (live.parent / "Soma.md").exists()
