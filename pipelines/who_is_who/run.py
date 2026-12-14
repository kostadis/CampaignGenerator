"""Multi-arm LLM runner for who_is_who (Constitution Principles III & V).

Reads ONLY the frozen ``payload.json`` on disk and calls models exclusively
through ``campaignlib.api.client`` (``client_from_args`` / ``call_api``).
Never performs corpus retrieval or imports ``retrieval.py``.
"""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from campaignlib import DEFAULT_MODEL
from campaignlib.api.client import (
    _effective_backend,
    call_api,
    client_from_args,
    resolve_cli_agy_effort,
    resolve_cli_claude_effort,
    resolve_cli_model,
    resolve_cli_reasoning,
)
from campaignlib.util import atomic_write_text

from .git_guard import require_safe_run_dir
from .schema import (
    ARMS,
    CONFIDENCES,
    PolicyRefusal,
    RELATIONS,
    ValidationError,
    chapter_key,
)
from .sources import sha256_bytes


def build_system_prompt(payload: dict[str, Any], *, arm: str) -> str:
    """Build the system prompt dynamically from the campaign's frozen party roster."""
    campaign_name = payload.get("campaign_name") or "this campaign"
    source_mode = payload.get("source_mode") or "summaries"
    source_noun = "session summary" if source_mode == "summaries" else "chapter"

    party_lines: list[str] = []
    for member in payload.get("party", []):
        name = member.get("name", "")
        aliases = member.get("aliases") or []
        note = member.get("note")
        extras: list[str] = []
        if aliases:
            extras.append("aliases: " + ", ".join(aliases))
        if note:
            extras.append(note)
        suffix = f" ({'; '.join(extras)})" if extras else ""
        party_lines.append(f"- {name}{suffix}")
    party_block = "\n".join(party_lines) if party_lines else "- (no party members listed)"

    if arm == "cross_chapter":
        evidence_rule = (
            'Every evidence item MUST include both the integer chapter number and an exact substring '
            'from that chapter\'s supplied text or cross-chapter excerpt: '
            '{"chapter": <int>, "quote": "exact substring"}. '
            "You may cite the question's own chapter or any supplied cross_chapter_hits chapter. "
            "If an identifying clue comes only from a later chapter, cite that later chapter truthfully."
        )
    else:
        evidence_rule = (
            f'Every evidence item MUST include {{"chapter": <int>, "quote": "exact substring of the {source_noun} text"}}. '
            "Do not cite facts outside the supplied text and canon entries."
        )

    return (
        f"You are evaluating who unnamed characters are in the D&D campaign chronicle "
        f'"{campaign_name}". Do not call tools or access files. '
        "Use only the supplied text and the supplied canon entries.\n\n"
        f"The party:\n{party_block}\n\n"
        "For each question, identify each unnamed person, group, or unattributed line "
        "the question asks about. For each one choose a relation to a candidate:\n"
        "- same_referent: the text establishes this is the named candidate;\n"
        "- distinct_referents: the text establishes it is NOT that candidate;\n"
        "- overlap_or_membership: one of a named group, not the whole group;\n"
        "- ambiguous: the text does not decide. Being merely plausible or matching a "
        "published module is not enough.\n\n"
        'Return ONLY JSON: {"results":[{"id":"<question id>","referents":[{'
        '"surface":"exact short text from the question\'s chapter that refers to the unnamed one",'
        '"candidate":"a supplied canon name, a name used in the supplied text, or null",'
        '"relation":"same_referent|distinct_referents|overlap_or_membership|ambiguous",'
        '"confidence":"high|medium|low",'
        '"evidence":[{"chapter":<int>,"quote":"exact substring"}],'
        '"reason":"one or two sentences, including what remains uncertain"}]}]}.\n'
        f"One result per question id. {evidence_rule}\n"
        "On inputs without chapter text, answer ambiguous with no evidence unless the "
        "question itself settles it. These are proposals for the GM, not canon rulings."
    )


def build_user_prompt(ch: dict[str, Any], *, arm: str) -> str:
    """Build the model-facing user prompt, strictly withholding ``reviewer_evidence``."""
    qs: list[dict[str, Any]] = []
    for q in ch["questions"]:
        item: dict[str, Any] = {
            "id": q["id"],
            "surface": q["surface"],
            "question": q["question"],
            "canon_candidates": q.get("canon_candidates", []),
        }
        if arm == "cross_chapter":
            item["cross_chapter_hits"] = [
                {
                    "chapter": h["chapter"],
                    "file": h["file"],
                    "excerpt": h["excerpt"],
                }
                for h in q.get("cross_chapter_hits", [])
            ]
        qs.append(item)

    body: dict[str, Any] = {
        "arm": arm,
        "chapter": ch["chapter"],
        "questions": qs,
    }
    if arm in ("context", "cross_chapter"):
        body["chapter_text"] = ch["text"]
    return json.dumps(body, ensure_ascii=False)


def _extract_json_object(raw: str) -> dict[str, Any]:
    text = raw.strip()
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("No JSON object found in model response")
    parsed = json.loads(text[start : end + 1])
    if not isinstance(parsed, dict):
        raise ValueError("Top-level model response is not a JSON object")
    return parsed


def _validate_chapter_response(
    data: dict[str, Any],
    *,
    ch: dict[str, Any],
    arm: str,
) -> dict[str, Any]:
    results = data.get("results")
    if not isinstance(results, list):
        raise ValueError("Response missing 'results' list")

    want = {q["id"] for q in ch["questions"]}
    ids: list[str] = []
    default_ch = int(ch["chapter"])

    for r in results:
        if not isinstance(r, dict) or not isinstance(r.get("id"), str):
            raise ValueError("Result item missing string 'id'")
        ids.append(r["id"])
        refs = r.get("referents")
        if not isinstance(refs, list):
            raise ValueError(f"Result {r['id']!r} missing 'referents' list")
        for ref in refs:
            if not isinstance(ref, dict):
                raise ValueError(f"Result {r['id']!r} referent is not an object")
            rel = ref.get("relation")
            if rel not in RELATIONS:
                raise ValueError(f"Result {r['id']!r}: invalid relation {rel!r}")
            conf = ref.get("confidence")
            if conf not in CONFIDENCES:
                raise ValueError(f"Result {r['id']!r}: invalid confidence {conf!r}")
            ev_list = ref.get("evidence")
            if ev_list is None:
                ev_list = []
                ref["evidence"] = ev_list
            if not isinstance(ev_list, list):
                raise ValueError(f"Result {r['id']!r}: 'evidence' must be a list")
            for ev in ev_list:
                if not isinstance(ev, dict) or not isinstance(ev.get("quote"), str):
                    raise ValueError(f"Result {r['id']!r}: evidence item missing string 'quote'")
                if arm == "cross_chapter":
                    ev_ch = ev.get("chapter")
                    if isinstance(ev_ch, bool) or not isinstance(ev_ch, int) or ev_ch < 1:
                        raise ValueError(
                            f"Result {r['id']!r}: cross_chapter evidence item missing positive integer 'chapter'"
                        )
                else:
                    if "chapter" not in ev or ev["chapter"] is None:
                        ev["chapter"] = default_ch
                    elif isinstance(ev["chapter"], bool) or not isinstance(ev["chapter"], int):
                        raise ValueError(
                            f"Result {r['id']!r}: evidence 'chapter' must be an integer"
                        )

    if len(ids) != len(set(ids)) or set(ids) != want:
        raise ValueError(
            f"coverage mismatch: expected {sorted(want)}, got {sorted(ids)}"
        )
    return data


def _resolve_arms(args_arm: list[str] | None, payload: dict[str, Any]) -> list[str]:
    if args_arm is None:
        if payload.get("cross_chapter_enabled", True):
            return list(ARMS)
        return ["context", "question_only"]
    if len(args_arm) == 0:
        raise PolicyRefusal("Empty --arm selection refused; specify at least one arm.")
    seen: list[str] = []
    for a in args_arm:
        if a not in ARMS:
            raise PolicyRefusal(
                f"Invalid arm {a!r}; expected one of: {', '.join(ARMS)}"
            )
        if a not in seen:
            seen.append(a)
    return seen


def _resolve_chapters(args_chapters: list[str] | None, payload: dict[str, Any]) -> list[str]:
    available_by_num = {
        int(ch["chapter"]): key for key, ch in payload["chapters"].items()
    }
    if args_chapters is None:
        return [available_by_num[n] for n in sorted(available_by_num)]
    if len(args_chapters) == 0:
        raise PolicyRefusal(
            "Empty --chapters selection refused; pass explicit chapter numbers or omit --chapters."
        )
    selected: list[str] = []
    unknown: list[str] = []
    for raw in args_chapters:
        try:
            num = int(raw)
        except ValueError:
            unknown.append(str(raw))
            continue
        if num not in available_by_num:
            unknown.append(str(num))
            continue
        ckey = available_by_num[num]
        if ckey not in selected:
            selected.append(ckey)
    if unknown:
        avail_str = ", ".join(str(n) for n in sorted(available_by_num))
        raise PolicyRefusal(
            f"Unknown chapter(s) in --chapters: {unknown}; chapters in payload.json: [{avail_str}]"
        )
    return selected


def _resolve_effort_label(args) -> str | None:
    backend = _effective_backend(args)
    if backend == "claude-code":
        return resolve_cli_claude_effort(args).effective_effort
    if backend == "codex-cli":
        return resolve_cli_reasoning(args).effective_effort
    if backend == "agy":
        return resolve_cli_agy_effort(args).effective_effort
    return None


def _run_one(
    *,
    run_dir: Path,
    ckey: str,
    ch: dict[str, Any],
    arm: str,
    payload: dict[str, Any],
    payload_sha: str,
    args,
    model_id: str,
    backend: str,
    effort: str | None,
    max_tokens: int,
    force: bool,
) -> dict[str, Any]:
    arm_dir = run_dir / arm
    arm_dir.mkdir(parents=True, exist_ok=True)
    out_json = arm_dir / f"{ckey}.response.json"
    out_rec = arm_dir / f"{ckey}.record.json"
    out_txt = arm_dir / f"{ckey}.response.txt"
    fail_txt = arm_dir / f"{ckey}.failure.txt"

    if not force and out_json.exists() and out_rec.exists():
        return {"arm": arm, "chapter": ckey, "status": "retained"}

    system = build_system_prompt(payload, arm=arm)
    prompt = build_user_prompt(ch, arm=arm)
    client = client_from_args(args)

    data: dict[str, Any] | None = None
    last_err: Exception | None = None
    attempts_used = 0
    failed_dir = arm_dir / "failed-attempts"

    for attempt in range(1, 3):
        attempts_used = attempt
        try:
            resp = call_api(client, system, prompt, model_id, max_tokens=max_tokens)
        except Exception as exc:
            last_err = exc
            failed_dir.mkdir(parents=True, exist_ok=True)
            atomic_write_text(
                failed_dir / f"{ckey}.attempt-{attempt}.txt",
                f"API ERROR: {exc!r}\n",
            )
            continue

        atomic_write_text(out_txt, resp)
        try:
            parsed = _extract_json_object(resp)
            data = _validate_chapter_response(parsed, ch=ch, arm=arm)
            break
        except Exception as exc:
            last_err = exc
            failed_dir.mkdir(parents=True, exist_ok=True)
            atomic_write_text(failed_dir / f"{ckey}.attempt-{attempt}.txt", resp)

    if data is None:
        atomic_write_text(fail_txt, f"{last_err!r}\n")
        return {
            "arm": arm,
            "chapter": ckey,
            "status": "failed",
            "error": str(last_err),
            "attempts": attempts_used,
        }

    if fail_txt.exists():
        fail_txt.unlink()

    resp_json_text = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    atomic_write_text(out_json, resp_json_text)
    record = {
        "chapter": ckey,
        "arm": arm,
        "backend": backend,
        "model": model_id,
        "effort": effort,
        "payload_sha256": payload_sha,
        "system_sha256": sha256_bytes(system.encode("utf-8")),
        "prompt_sha256": sha256_bytes(prompt.encode("utf-8")),
        "response_sha256": sha256_bytes(resp_json_text.encode("utf-8")),
        "attempts": attempts_used,
        "completed_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    atomic_write_text(out_rec, json.dumps(record, ensure_ascii=False, indent=2) + "\n")
    return {
        "arm": arm,
        "chapter": ckey,
        "status": "completed",
        "attempts": attempts_used,
    }


def run_arms(args) -> dict[str, Any]:
    """Execute selected arms and chapters against a prepared run directory."""
    safe_run = require_safe_run_dir(args.run, label="--run")
    payload_path = safe_run / "payload.json"
    if not payload_path.is_file():
        raise ValidationError(
            f"Prepared payload not found: {payload_path}. Run `who_is_who prepare` first."
        )

    payload_bytes = payload_path.read_bytes()
    payload_sha = sha256_bytes(payload_bytes)
    payload = json.loads(payload_bytes.decode("utf-8"))

    arms = _resolve_arms(args.arm, payload)
    chapter_keys = _resolve_chapters(args.chapters, payload)

    # Validate backend/effort/batch up front before spawning worker threads
    _ = client_from_args(args)
    backend = _effective_backend(args)
    model_intent = resolve_cli_model(args, legacy_default=DEFAULT_MODEL)
    model_id = model_intent.effective_model or DEFAULT_MODEL
    effort = _resolve_effort_label(args)

    jobs = [
        (arm, ckey, payload["chapters"][ckey])
        for arm in arms
        for ckey in chapter_keys
    ]

    results: list[dict[str, Any]] = []
    workers = max(1, int(getattr(args, "workers", 4)))
    if workers == 1 or len(jobs) <= 1:
        for arm, ckey, ch in jobs:
            results.append(
                _run_one(
                    run_dir=safe_run,
                    ckey=ckey,
                    ch=ch,
                    arm=arm,
                    payload=payload,
                    payload_sha=payload_sha,
                    args=args,
                    model_id=model_id,
                    backend=backend,
                    effort=effort,
                    max_tokens=int(args.max_tokens),
                    force=bool(args.force),
                )
            )
    else:
        with ThreadPoolExecutor(max_workers=workers) as ex:
            futs = [
                ex.submit(
                    _run_one,
                    run_dir=safe_run,
                    ckey=ckey,
                    ch=ch,
                    arm=arm,
                    payload=payload,
                    payload_sha=payload_sha,
                    args=args,
                    model_id=model_id,
                    backend=backend,
                    effort=effort,
                    max_tokens=int(args.max_tokens),
                    force=bool(args.force),
                )
                for arm, ckey, ch in jobs
            ]
            for f in futs:
                results.append(f.result())

    completed = sum(1 for r in results if r["status"] == "completed")
    retained = sum(1 for r in results if r["status"] == "retained")
    failed = sum(1 for r in results if r["status"] == "failed")
    return {
        "ok": failed == 0,
        "run_dir": str(safe_run),
        "backend": backend,
        "model": model_id,
        "effort": effort,
        "arms": arms,
        "chapters": [int(payload["chapters"][k]["chapter"]) for k in chapter_keys],
        "completed": completed,
        "retained": retained,
        "failed": failed,
        "results": results,
    }
