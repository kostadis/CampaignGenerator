"""Unit tests for Key NPC dossier carryover via unchanged attestations (spec 061 / issue #754)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from pipelines.summary_native import key_npcs, notes, npc_publish, schema, select, state_sections
from pipelines.summary_native.delta import npc_baseline


def _render_dossier(
    name: str,
    identity: str,
    state: str,
    *,
    rng: str = "ch002-079",
    verify: str = "pass",
) -> tuple[str, str]:
    """Render a real published dossier with matching header and body SHA-256."""
    body = f"# {name}\n\n## Identity\n\n{identity}\n\n## Last Observed State\n\n{state}\n"
    facts = npc_publish.PublishFacts(
        source="summary_native",
        npc=name,
        range=rng,
        run="fixture",
        draft_sha="0" * 64,
        authored_sha="none",
        verify=verify,
    )
    text = npc_publish.render_published("summary_native", body, facts)
    body_sha, header_sha = npc_publish.published_body_sha(text)
    assert body_sha is not None and body_sha == header_sha
    return text, body_sha


def _write_published(
    root: Path,
    slug: str,
    name: str,
    *,
    rng: str = "ch002-079",
    verify: str = "pass",
    identity: str = "A Zhentarim contact. [ch 002 / npcs]",
    state: str = "Operating out of Menzoberranzan. [ch 079 / 079.02]",
) -> tuple[Path, str]:
    npcs_dir = root / schema.NPCS_DIR
    npcs_dir.mkdir(parents=True, exist_ok=True)
    text, body_sha = _render_dossier(name, identity, state, rng=rng, verify=verify)
    path = npcs_dir / f"{slug}.md"
    path.write_text(text, encoding="utf-8")
    return path, body_sha


def _write_attestation(
    root: Path,
    att_id: str,
    *,
    slug: str,
    subject: str,
    publication_sha256: str,
    added_sources: list[dict],
    reason: str = "Incidental possessive mention only; NPC state unchanged.",
    scope: str = "unchanged_through_added_sources",
    horizon: int = 79,
) -> Path:
    att_dir = root / npc_baseline.ATTESTATIONS_REL
    att_dir.mkdir(parents=True, exist_ok=True)
    rec = {
        "id": att_id,
        "slug": slug,
        "subject": subject,
        "publication_sha256": publication_sha256,
        "horizon": horizon,
        "added_sources": added_sources,
        "added_evidence": [],
        "links": [],
        "rulings": {},
        "reason": reason,
        "scope": scope,
        "plan_id": "plan-080",
        "created_at": "2026-12-14T00:00:00+00:00",
    }
    path = att_dir / f"{att_id}.json"
    path.write_text(json.dumps(rec, indent=2) + "\n", encoding="utf-8")
    return path


def _note(chapter: int, text: str, subject: str | None = None) -> notes.CheckedChunk:
    return notes.CheckedChunk(
        f"{chapter:03d}-{chapter:03d}",
        [notes.Note("world", text, chapter, f"{chapter:03d}-{chapter:03d}", subject=subject)],
    )


def _corpus_dossier(subject: str, last_chapter: int) -> select.Dossier:
    slug = subject.lower().replace(" ", "_")
    return select.Dossier(f"npc_{slug}", subject, "npc", 3, 2, last_chapter, Path("x"))


def _sha(label: str) -> str:
    return hashlib.sha256(label.encode("utf-8")).hexdigest()


# ── US1: Attested carryover ─────────────────────────────────────────────────


class TestUs1AttestedCarryover:
    def test_touched_chapters_tracks_all_added_citations(self):
        forms, _, _ = state_sections.build_identity([("Davra Jassur", ["Davra"])], [])
        chunks = [
            _note(80, "- [NPC] **Rainaldus** — Davra's Zhentarim guide joins the party. [ch 080 / npcs]", "Rainaldus"),
            _note(81, "- Unrelated tavern talk. [ch 081 / 081.01]"),
            _note(82, "- A rumor reaches camp [ch 079 / 079.02; ch 082 / 082.03] naming Davra Jassur."),
        ]
        assert key_npcs._touched_chapters("Davra Jassur", 79, 82, chunks, forms) == {80, 82}
        assert key_npcs._touched("Davra Jassur", 79, 82, chunks, forms) is True
        assert key_npcs._touched_chapters("Davra Jassur", 80, 81, chunks, forms) == set()

    def test_single_chapter_incidental_mention_carries_over_when_attested(self, tmp_path):
        dossier_path, body_sha = _write_published(tmp_path, "davra-jassur", "Davra Jassur", rng="ch002-079")
        original_bytes = dossier_path.read_bytes()
        ch80_sha = _sha("chapter-80-summary")
        _write_attestation(
            tmp_path,
            "att-davra-jassur-1",
            slug="davra-jassur",
            subject="Davra Jassur",
            publication_sha256=body_sha,
            added_sources=[{"path": "summaries/080-chapter.md", "sha256": ch80_sha}],
        )
        forms, _, _ = state_sections.build_identity([("Davra Jassur", ["Davra"])], [])
        results = [
            _note(80, "- [NPC] **Rainaldus** — Davra's Zhentarim guide. [ch 080 / npcs]", "Rainaldus"),
        ]
        plan = key_npcs.plan_key_npcs(
            [(_corpus_dossier("Davra Jassur", 79), "recurring")],
            tmp_path,
            npc_root=tmp_path / schema.DEFAULT_NPC_ROOT,
            rng="ch002-080",
            results=results,
            forms=forms,
            chapter_sources={80: ("summaries/080-chapter.md", ch80_sha)},
        )
        assert plan[0].view is not None
        assert plan[0].missing is None
        assert plan[0].carried_from == "ch002-079"
        assert plan[0].carried_attestations == ("att-davra-jassur-1",)
        assert dossier_path.read_bytes() == original_bytes  # FR-010: dossier bytes untouched

    def test_alias_matched_mention_accepts_canonical_attestation(self, tmp_path):
        _, body_sha = _write_published(tmp_path, "davra-jassur", "Davra Jassur", rng="ch002-079")
        ch80_sha = _sha("chapter-80-alias")
        _write_attestation(
            tmp_path,
            "att-davra-alias-1",
            slug="davra-jassur",
            subject="Davra Jassur",
            publication_sha256=body_sha,
            added_sources=[{"path": "summaries/080-chapter.md", "sha256": ch80_sha}],
        )
        forms, _, _ = state_sections.build_identity([("Davra Jassur", ["Lady Jassur"])], [])
        results = [_note(80, "- Octavia mentions Lady Jassur in passing. [ch 080 / 080.01]")]
        usable, unusable = key_npcs.published_dossiers(
            tmp_path,
            "ch002-080",
            results=results,
            forms=forms,
            chapter_sources={80: ("summaries/080-chapter.md", ch80_sha)},
        )
        assert "davra jassur" in usable and not unusable

    def test_multi_chapter_mixed_attested_and_untouched_carries_over(self, tmp_path):
        _, body_sha = _write_published(tmp_path, "davra-jassur", "Davra Jassur", rng="ch002-079")
        ch80_sha = _sha("ch80")
        ch81_sha = _sha("ch81")
        _write_attestation(
            tmp_path,
            "att-davra-ch80",
            slug="davra-jassur",
            subject="Davra Jassur",
            publication_sha256=body_sha,
            added_sources=[{"path": "summaries/080-chapter.md", "sha256": ch80_sha}],
        )
        forms, _, _ = state_sections.build_identity([("Davra Jassur", ["Davra"])], [])
        results = [
            _note(80, "- [NPC] **Rainaldus** — Davra's guide. [ch 080 / npcs]", "Rainaldus"),
            _note(81, "- The party camps in the tunnel. [ch 081 / 081.01]"),
        ]
        plan = key_npcs.plan_key_npcs(
            [(_corpus_dossier("Davra Jassur", 79), "recurring")],
            tmp_path,
            npc_root=tmp_path / schema.DEFAULT_NPC_ROOT,
            rng="ch002-081",
            results=results,
            forms=forms,
            chapter_sources={
                80: ("summaries/080-chapter.md", ch80_sha),
                81: ("summaries/081-chapter.md", ch81_sha),
            },
        )
        assert plan[0].view is not None
        assert plan[0].carried_from == "ch002-079"
        assert plan[0].carried_attestations == ("att-davra-ch80",)

    def test_cumulative_multi_attestations_cover_multiple_mentioned_chapters(self, tmp_path):
        _, body_sha = _write_published(tmp_path, "davra-jassur", "Davra Jassur", rng="ch002-079")
        ch80_sha = _sha("ch80")
        ch81_sha = _sha("ch81")
        _write_attestation(
            tmp_path,
            "att-davra-1",
            slug="davra-jassur",
            subject="Davra Jassur",
            publication_sha256=body_sha,
            added_sources=[{"path": "summaries/080-chapter.md", "sha256": ch80_sha}],
        )
        _write_attestation(
            tmp_path,
            "att-davra-2",
            slug="davra-jassur",
            subject="Davra Jassur",
            publication_sha256=body_sha,
            added_sources=[{"path": "summaries/081-chapter.md", "sha256": ch81_sha}],
        )
        forms, _, _ = state_sections.build_identity([("Davra Jassur", ["Davra"])], [])
        results = [
            _note(80, "- Rainaldus recalls Davra. [ch 080 / 080.01]"),
            _note(81, "- Octavia echoes Davra's warning. [ch 081 / 081.02]"),
        ]
        plan = key_npcs.plan_key_npcs(
            [(_corpus_dossier("Davra Jassur", 79), "recurring")],
            tmp_path,
            npc_root=tmp_path / schema.DEFAULT_NPC_ROOT,
            rng="ch002-081",
            results=results,
            forms=forms,
            chapter_sources={
                80: ("summaries/080-chapter.md", ch80_sha),
                81: ("summaries/081-chapter.md", ch81_sha),
            },
        )
        assert plan[0].view is not None
        assert plan[0].carried_from == "ch002-079"
        assert plan[0].carried_attestations == ("att-davra-1", "att-davra-2")


# ── US2: Fail-closed diagnostics & refusal guidance ─────────────────────────


class TestUs2FailClosedAndDiagnostics:
    def _forms(self):
        forms, _, _ = state_sections.build_identity([("Davra Jassur", ["Davra"])], [])
        return forms

    def _plan_davra(self, root: Path, results, *, rng: str = "ch002-080", chapter_sources=None, reader=None,
                    dossier_paths=None, attestation_paths=None):
        return key_npcs.plan_key_npcs(
            [(_corpus_dossier("Davra Jassur", 79), "recurring")],
            root,
            npc_root=root / schema.DEFAULT_NPC_ROOT,
            rng=rng,
            results=results,
            forms=self._forms(),
            dossier_paths=dossier_paths,
            reader=reader,
            chapter_sources=chapter_sources,
            attestation_paths=attestation_paths,
        )

    def test_incidental_mention_without_attestation_refuses_with_explicit_diagnostic(self, tmp_path):
        _, body_sha = _write_published(tmp_path, "davra-jassur", "Davra Jassur", rng="ch002-079")
        ch80_sha = _sha("ch80")
        results = [_note(80, "- [NPC] **Rainaldus** — Davra's Zhentarim guide. [ch 080 / npcs]", "Rainaldus")]
        plan = self._plan_davra(tmp_path, results, chapter_sources={80: ("summaries/080-chapter.md", ch80_sha)})
        assert plan[0].view is None
        assert plan[0].missing == (
            "published for ch002-079, not ch002-080; "
            "checked notes name this NPC in the added chapters (no covering unchanged attestation)"
        )
        assert plan[0].published_sha == body_sha
        msg = key_npcs.refusal_message(plan, 2, 80)
        assert msg is not None
        assert f'summary_native delta npc attest --plan <plan-id> "Davra Jassur" --publication {body_sha} --reason "<why unchanged>"' in msg

    def test_hand_edited_dossier_refuses_as_stale_dossier_with_placeholder_sha(self, tmp_path):
        dossier_path, body_sha = _write_published(tmp_path, "davra-jassur", "Davra Jassur", rng="ch002-079")
        ch80_sha = _sha("ch80")
        _write_attestation(
            tmp_path, "att-davra-1", slug="davra-jassur", subject="Davra Jassur",
            publication_sha256=body_sha, added_sources=[{"path": "summaries/080-chapter.md", "sha256": ch80_sha}],
        )
        dossier_path.write_text(dossier_path.read_text(encoding="utf-8") + "\nHand edit.\n", encoding="utf-8")
        results = [_note(80, "- Davra mentioned. [ch 080 / 080.01]")]
        plan = self._plan_davra(tmp_path, results, chapter_sources={80: ("summaries/080-chapter.md", ch80_sha)})
        assert plan[0].view is None
        assert plan[0].missing == (
            "published for ch002-079, not ch002-080; "
            "checked notes name this NPC in the added chapters; unchanged attestation is stale (published dossier changed)"
        )
        assert plan[0].published_sha is None
        msg = key_npcs.refusal_message(plan, 2, 80)
        assert '--publication <published-sha256>' in msg

    def test_republished_dossier_invalidates_prior_attestation(self, tmp_path):
        _, old_sha = _write_published(tmp_path, "davra-jassur", "Davra Jassur", rng="ch002-079")
        ch80_sha = _sha("ch80")
        _write_attestation(
            tmp_path, "att-davra-old", slug="davra-jassur", subject="Davra Jassur",
            publication_sha256=old_sha, added_sources=[{"path": "summaries/080-chapter.md", "sha256": ch80_sha}],
        )
        _, new_sha = _write_published(
            tmp_path, "davra-jassur", "Davra Jassur", rng="ch002-079",
            state="Republished wording. [ch 079 / 079.02]",
        )
        assert new_sha != old_sha
        results = [_note(80, "- Davra mentioned. [ch 080 / 080.01]")]
        plan = self._plan_davra(tmp_path, results, chapter_sources={80: ("summaries/080-chapter.md", ch80_sha)})
        assert plan[0].view is None
        assert "unchanged attestation is stale (published dossier changed)" in plan[0].missing
        assert plan[0].published_sha == new_sha

    def test_publish_log_mismatch_fails_closed_as_stale_dossier(self, tmp_path):
        _, body_sha = _write_published(tmp_path, "davra-jassur", "Davra Jassur", rng="ch002-079")
        ch80_sha = _sha("ch80")
        _write_attestation(
            tmp_path, "att-davra-1", slug="davra-jassur", subject="Davra Jassur",
            publication_sha256=body_sha, added_sources=[{"path": "summaries/080-chapter.md", "sha256": ch80_sha}],
        )
        log_path = tmp_path / schema.DEFAULT_NPC_ROOT / "publish_log.json"
        log_path.parent.mkdir(parents=True, exist_ok=True)
        log_path.write_text(json.dumps({
            "davra-jassur": {"range": "ch002-079", "published_sha256": "f" * 64},
        }), encoding="utf-8")
        results = [_note(80, "- Davra mentioned. [ch 080 / 080.01]")]
        plan = self._plan_davra(tmp_path, results, chapter_sources={80: ("summaries/080-chapter.md", ch80_sha)})
        assert plan[0].view is None
        assert "unchanged attestation is stale (published dossier changed)" in plan[0].missing

    def test_edited_added_chapter_summary_refuses_as_stale_summary(self, tmp_path):
        _, body_sha = _write_published(tmp_path, "davra-jassur", "Davra Jassur", rng="ch002-079")
        old_ch80_sha = _sha("ch80-v1")
        new_ch80_sha = _sha("ch80-v2")
        _write_attestation(
            tmp_path, "att-davra-1", slug="davra-jassur", subject="Davra Jassur",
            publication_sha256=body_sha, added_sources=[{"path": "summaries/080-chapter.md", "sha256": old_ch80_sha}],
        )
        results = [_note(80, "- Davra mentioned. [ch 080 / 080.01]")]
        plan = self._plan_davra(tmp_path, results, chapter_sources={80: ("summaries/080-chapter.md", new_ch80_sha)})
        assert plan[0].view is None
        assert plan[0].missing == (
            "published for ch002-079, not ch002-080; "
            "checked notes name this NPC in the added chapters; "
            "unchanged attestation is stale (added chapter summary changed: ch 080)"
        )

    def test_incomplete_multi_chapter_coverage_refuses_naming_uncovered_chapter(self, tmp_path):
        _, body_sha = _write_published(tmp_path, "davra-jassur", "Davra Jassur", rng="ch002-079")
        ch80_sha = _sha("ch80")
        ch81_sha = _sha("ch81")
        _write_attestation(
            tmp_path, "att-davra-ch80", slug="davra-jassur", subject="Davra Jassur",
            publication_sha256=body_sha, added_sources=[{"path": "summaries/080-chapter.md", "sha256": ch80_sha}],
        )
        results = [
            _note(80, "- Davra mentioned in 80. [ch 080 / 080.01]"),
            _note(81, "- Davra mentioned in 81. [ch 081 / 081.02]"),
        ]
        plan = self._plan_davra(
            tmp_path, results, rng="ch002-081",
            chapter_sources={80: ("summaries/080-chapter.md", ch80_sha), 81: ("summaries/081-chapter.md", ch81_sha)},
        )
        assert plan[0].view is None
        assert plan[0].missing == (
            "published for ch002-079, not ch002-081; "
            "checked notes name this NPC in the added chapters; "
            "unchanged attestation is incomplete (uncovered added chapters: ch 081)"
        )

    def test_failed_verification_wrong_start_and_future_end_never_bypassed_by_attestation(self, tmp_path):
        ch80_sha = _sha("ch80")
        results = [_note(80, "- Davra mentioned. [ch 080 / 080.01]")]
        cases = [
            ("ch002-079", "fail", "failed verification"),
            ("ch005-079", "pass", "published for ch005-079, not ch002-080"),
            ("ch002-085", "pass", "published for ch002-085, not ch002-080"),
        ]
        for idx, (rng, verify, expected) in enumerate(cases):
            sub = tmp_path / f"case-{idx}"
            _, body_sha = _write_published(sub, "davra-jassur", "Davra Jassur", rng=rng, verify=verify)
            _write_attestation(
                sub, f"att-{idx}", slug="davra-jassur", subject="Davra Jassur",
                publication_sha256=body_sha, added_sources=[{"path": "summaries/080-chapter.md", "sha256": ch80_sha}],
            )
            plan = self._plan_davra(sub, results, chapter_sources={80: ("summaries/080-chapter.md", ch80_sha)})
            assert plan[0].view is None and expected in plan[0].missing

    def test_malformed_json_and_wrong_scope_ignored_and_fail_closed(self, tmp_path):
        _, body_sha = _write_published(tmp_path, "davra-jassur", "Davra Jassur", rng="ch002-079")
        ch80_sha = _sha("ch80")
        att_dir = tmp_path / npc_baseline.ATTESTATIONS_REL
        att_dir.mkdir(parents=True, exist_ok=True)
        (att_dir / "01-corrupt.json").write_text("{not valid json", encoding="utf-8")
        (att_dir / "02-list.json").write_text("[]", encoding="utf-8")
        _write_attestation(
            tmp_path, "03-wrong-scope", slug="davra-jassur", subject="Davra Jassur",
            publication_sha256=body_sha, added_sources=[{"path": "summaries/080-chapter.md", "sha256": ch80_sha}],
            scope="draft",
        )
        _write_attestation(
            tmp_path, "04-blank-reason", slug="davra-jassur", subject="Davra Jassur",
            publication_sha256=body_sha, added_sources=[{"path": "summaries/080-chapter.md", "sha256": ch80_sha}],
            reason="   ",
        )
        results = [_note(80, "- Davra mentioned. [ch 080 / 080.01]")]
        plan = self._plan_davra(tmp_path, results, chapter_sources={80: ("summaries/080-chapter.md", ch80_sha)})
        assert plan[0].view is None
        assert "(no covering unchanged attestation)" in plan[0].missing

    def test_restricted_audience_never_reads_raw_disk_attestations_or_leaks_reason(self, tmp_path):
        dossier_path, body_sha = _write_published(tmp_path, "davra-jassur", "Davra Jassur", rng="ch002-079")
        ch80_sha = _sha("ch80")
        secret_reason = "GM-SECRET-PLOT-REASON-061"
        _write_attestation(
            tmp_path, "att-davra-gm-only", slug="davra-jassur", subject="Davra Jassur",
            publication_sha256=body_sha, added_sources=[{"path": "summaries/080-chapter.md", "sha256": ch80_sha}],
            reason=secret_reason,
        )
        read_paths: list[Path] = []

        def fake_reader(p: Path) -> bytes:
            read_paths.append(p)
            return p.read_bytes()

        results = [_note(80, "- Davra mentioned. [ch 080 / 080.01]")]
        plan = self._plan_davra(
            tmp_path, results,
            chapter_sources={80: ("summaries/080-chapter.md", ch80_sha)},
            dossier_paths=[dossier_path],
            reader=fake_reader,
            attestation_paths=(),
        )
        assert plan[0].view is None
        assert "(no covering unchanged attestation)" in plan[0].missing
        assert all("attestations" not in str(p) and "publish_log" not in str(p) for p in read_paths)
        msg = key_npcs.refusal_message(plan, 2, 80) or ""
        assert secret_reason not in msg and secret_reason not in (plan[0].missing or "")


# ── US3: Carryover provenance in build reports ──────────────────────────────


class TestUs3CarryoverReportProvenance:
    def test_report_md_and_planning_report_md_distinguish_untouched_and_attested_carryover(self):
        view_a = key_npcs.PublishedView("Ront", "ront", "ch002-079", "pass", "An orc. [ch 002 / npcs]", "Waiting. [ch 079 / 079.01]")
        view_b = key_npcs.PublishedView("Davra Jassur", "davra-jassur", "ch002-079", "pass", "A Zhent. [ch 002 / npcs]", "Active. [ch 079 / 079.02]")
        plan = [
            key_npcs.KeyNpc("Ront", "npc_ront", "ront", "recurring", 79, view_a, None, "ch002-079", ()),
            key_npcs.KeyNpc(
                "Davra Jassur", "npc_davra_jassur", "davra-jassur", "recurring", 79, view_b, None,
                "ch002-079", ("att-davra-1", "att-davra-2"),
            ),
        ]
        assembled = key_npcs.Assembled([], [], 2, 0, 0)
        ws_report = key_npcs.report_md(plan, assembled, 50, 40, 100)
        assert "- Ront: carried over from ch002-079\n" in ws_report
        assert "- Davra Jassur: carried over from ch002-079 (unchanged attestation: att-davra-1, att-davra-2)\n" in ws_report

        pplan = key_npcs.PlanningPlan(plan, {})
        passembled = key_npcs.PlanningAssembled([], [], 2, 0, 0, "")
        pl_report = key_npcs.planning_report_md(pplan, passembled, 50, 40, 100)
        assert "- Ront: carried over from ch002-079\n" in pl_report
        assert "- Davra Jassur: carried over from ch002-079 (unchanged attestation: att-davra-1, att-davra-2)\n" in pl_report


# ── Delta-debut (later-start) dossier carryover ─────────────────────────────


class TestDeltaDebutLaterStartCarryover:
    @staticmethod
    def _chunk(lo: int, hi: int, text: str, subject: str | None = None) -> notes.CheckedChunk:
        return notes.CheckedChunk(
            f"{lo:03d}-{hi:03d}",
            [notes.Note("world", text, lo, f"{lo:03d}-{hi:03d}", subject=subject)],
        )

    @staticmethod
    def _sources(chapters: list[int]) -> dict[int, tuple[str, str]]:
        return {ch: (f"docs/summaries/{ch:03d}-chapter.md", _sha(f"ch{ch}")) for ch in chapters}

    def _forms(self) -> dict[str, str]:
        forms, _, _ = state_sections.build_identity([("Mormesk the Wraith", ["Mormesk"])], [])
        return forms

    def _plan_mormesk(
        self, root: Path, results, *, rng: str = "ch001-019", chapter_sources=None, last_chapter: int = 19,
    ):
        return key_npcs.plan_key_npcs(
            [(_corpus_dossier("Mormesk the Wraith", last_chapter), "recent")],
            root,
            npc_root=root / schema.DEFAULT_NPC_ROOT,
            rng=rng,
            results=results,
            forms=self._forms(),
            chapter_sources=chapter_sources,
        )

    def test_delta_debut_dossier_accepted_for_full_range_when_prior_chapters_covered_and_untouched(self, tmp_path):
        _write_published(
            tmp_path,
            "mormesk-the-wraith",
            "Mormesk the Wraith",
            rng="ch019-019",
            identity="A wraith claiming Wave Echo Cave. [ch 019 / 019.04]",
            state="Remains in the mine under a truce. [ch 019 / entry; ch 019 / 019.06]",
        )
        results = [
            self._chunk(1, 10, "- The party travels to Phandalin. [ch 001 / 001.01]"),
            self._chunk(11, 18, "- The party clears Cragmaw Castle. [ch 015 / 015.01]"),
            self._chunk(19, 19, "- [NPC] **Mormesk the Wraith** — Bargains with the party. [ch 019 / 019.04]", "Mormesk the Wraith"),
        ]
        plan = self._plan_mormesk(tmp_path, results, rng="ch001-019", chapter_sources=self._sources(list(range(1, 20))))
        assert plan[0].view is not None
        assert plan[0].missing is None
        assert plan[0].carried_from == "ch019-019"
        assert plan[0].carried_attestations == ()

    def test_delta_debut_dossier_with_chapter_numbering_gap_in_prior_window_passes(self, tmp_path):
        _write_published(
            tmp_path,
            "mormesk-the-wraith",
            "Mormesk the Wraith",
            rng="ch005-005",
            identity="A wraith. [ch 005 / 005.01]",
            state="Remains in the mine. [ch 005 / 005.01]",
        )
        # Campaign has chapters 1, 2, 4, 5 (no ch 3).
        results = [
            self._chunk(1, 2, "- Early travel. [ch 001 / 001.01]"),
            self._chunk(4, 4, "- Dungeon approach. [ch 004 / 004.01]"),
            self._chunk(5, 5, "- Mormesk appears. [ch 005 / 005.01]", "Mormesk the Wraith"),
        ]
        plan = self._plan_mormesk(
            tmp_path, results, rng="ch001-005", chapter_sources=self._sources([1, 2, 4, 5]), last_chapter=5,
        )
        assert plan[0].view is not None
        assert plan[0].carried_from == "ch005-005"

    def test_delta_debut_dossier_carries_forward_through_untouched_and_attested_later_chapters(self, tmp_path):
        _, body_sha = _write_published(
            tmp_path,
            "mormesk-the-wraith",
            "Mormesk the Wraith",
            rng="ch019-019",
            identity="A wraith. [ch 019 / 019.04]",
            state="Remains in the mine. [ch 019 / 019.06]",
        )
        sources = self._sources(list(range(1, 21)))

        # Untouched in ch 20 -> carries over cleanly
        untouched_results = [
            self._chunk(1, 18, "- Earlier adventures. [ch 001 / 001.01]"),
            self._chunk(19, 19, "- Mormesk makes a truce. [ch 019 / 019.06]", "Mormesk the Wraith"),
            self._chunk(20, 20, "- The party fights the Spider. [ch 020 / 020.01]"),
        ]
        plan = self._plan_mormesk(tmp_path, untouched_results, rng="ch001-020", chapter_sources=sources)
        assert plan[0].view is not None
        assert plan[0].carried_from == "ch019-019"
        assert plan[0].carried_attestations == ()

        # Mentioned in ch 20 without attestation -> refuses with attest guidance
        mentioned_results = [
            self._chunk(1, 18, "- Earlier adventures. [ch 001 / 001.01]"),
            self._chunk(19, 19, "- Mormesk makes a truce. [ch 019 / 019.06]", "Mormesk the Wraith"),
            self._chunk(20, 20, "- The party recalls Mormesk's warning. [ch 020 / 020.01]"),
        ]
        plan = self._plan_mormesk(tmp_path, mentioned_results, rng="ch001-020", chapter_sources=sources)
        assert plan[0].view is None
        assert "(no covering unchanged attestation)" in (plan[0].missing or "")
        assert plan[0].published_sha == body_sha

        # Valid unchanged attestation for ch 20 -> carries over with attestation ID
        _write_attestation(
            tmp_path,
            "att-mormesk-ch20",
            slug="mormesk-the-wraith",
            subject="Mormesk the Wraith",
            publication_sha256=body_sha,
            added_sources=[{"path": "docs/summaries/020-chapter.md", "sha256": sources[20][1]}],
            horizon=19,
        )
        plan = self._plan_mormesk(tmp_path, mentioned_results, rng="ch001-020", chapter_sources=sources)
        assert plan[0].view is not None
        assert plan[0].carried_from == "ch019-019"
        assert plan[0].carried_attestations == ("att-mormesk-ch20",)

    def test_later_start_dossier_refused_when_prior_chapter_mentions_npc_even_with_trailing_attestation(self, tmp_path):
        _, body_sha = _write_published(
            tmp_path,
            "mormesk-the-wraith",
            "Mormesk the Wraith",
            rng="ch005-007",
            identity="A wraith. [ch 005 / 005.01]",
            state="Active in the mine. [ch 007 / 007.01]",
        )
        sources = self._sources(list(range(2, 9)))
        _write_attestation(
            tmp_path,
            "att-mormesk-ch08",
            slug="mormesk-the-wraith",
            subject="Mormesk the Wraith",
            publication_sha256=body_sha,
            added_sources=[{"path": "docs/summaries/008-chapter.md", "sha256": sources[8][1]}],
            horizon=7,
        )
        results = [
            self._chunk(2, 4, "- A miner whispers about Mormesk in the dark. [ch 003 / 003.02]"),
            self._chunk(5, 7, "- Mormesk bargains with the party. [ch 005 / 005.01]"),
            self._chunk(8, 8, "- Mormesk mentioned again. [ch 008 / 008.01]"),
        ]
        plan = self._plan_mormesk(tmp_path, results, rng="ch002-008", chapter_sources=sources, last_chapter=8)
        assert plan[0].view is None
        assert "published for ch005-007, not ch002-008" in (plan[0].missing or "")
        assert "ch 003" in (plan[0].missing or "")

    def test_later_start_dossier_fails_closed_when_prior_chapters_missing_from_results_or_sources(self, tmp_path):
        _write_published(
            tmp_path,
            "mormesk-the-wraith",
            "Mormesk the Wraith",
            rng="ch019-019",
            identity="A wraith. [ch 019 / 019.04]",
            state="Remains in the mine. [ch 019 / 019.06]",
        )
        full_sources = self._sources(list(range(1, 20)))

        # Missing ch 1..9 from results -> refused
        partial_results = [
            self._chunk(10, 18, "- Later travel. [ch 010 / 010.01]"),
            self._chunk(19, 19, "- Mormesk appears. [ch 019 / 019.04]"),
        ]
        plan = self._plan_mormesk(tmp_path, partial_results, rng="ch001-019", chapter_sources=full_sources)
        assert plan[0].view is None
        assert plan[0].missing == "published for ch019-019, not ch001-019"

        # Sparse chapter_sources omitting prior chapters -> refused
        full_results = [
            self._chunk(1, 18, "- Early travel. [ch 001 / 001.01]"),
            self._chunk(19, 19, "- Mormesk appears. [ch 019 / 019.04]"),
        ]
        plan = self._plan_mormesk(tmp_path, full_results, rng="ch001-019", chapter_sources=self._sources([19]))
        assert plan[0].view is None
        assert plan[0].missing == "published for ch019-019, not ch001-019"

        # chapter_sources=None with partial results -> refused; with full 1..18 results -> accepted
        plan = self._plan_mormesk(tmp_path, partial_results, rng="ch001-019", chapter_sources=None)
        assert plan[0].view is None
        plan = self._plan_mormesk(tmp_path, full_results, rng="ch001-019", chapter_sources=None)
        assert plan[0].view is not None
        assert plan[0].carried_from == "ch019-019"

    def test_earlier_start_and_inconsistent_pre_range_citation_refused(self, tmp_path):
        # Subcase A: earlier start (ch001-019 for ch005-019 build) -> refused
        sub_a = tmp_path / "earlier-start"
        _write_published(
            sub_a,
            "mormesk-the-wraith",
            "Mormesk the Wraith",
            rng="ch001-019",
            identity="A wraith. [ch 005 / 005.01]",
            state="Remains in the mine. [ch 019 / 019.06]",
        )
        results_a = [self._chunk(5, 19, "- Mormesk appears. [ch 019 / 019.04]")]
        plan_a = self._plan_mormesk(sub_a, results_a, rng="ch005-019", chapter_sources=self._sources(list(range(5, 20))))
        assert plan_a[0].view is None
        assert plan_a[0].missing == "published for ch001-019, not ch005-019"

        # Subcase B: dossier claims ch005-005 but cites [ch 002 / npcs] -> refused
        sub_b = tmp_path / "inconsistent-cite"
        _write_published(
            sub_b,
            "mormesk-the-wraith",
            "Mormesk the Wraith",
            rng="ch005-005",
            identity="A wraith first seen early. [ch 002 / npcs]",
            state="Remains in the mine. [ch 005 / 005.01]",
        )
        results_b = [
            self._chunk(1, 4, "- Unrelated travel. [ch 001 / 001.01]"),
            self._chunk(5, 5, "- Mormesk appears. [ch 005 / 005.01]"),
        ]
        plan_b = self._plan_mormesk(
            sub_b, results_b, rng="ch001-005", chapter_sources=self._sources([1, 2, 3, 4, 5]), last_chapter=5,
        )
        assert plan_b[0].view is None
        assert plan_b[0].missing == "published for ch005-005, not ch001-005"
