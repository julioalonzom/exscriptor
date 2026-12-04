#!/usr/bin/env python3
"""Where a work stands, computed from its files -- never written by hand.

A status line in a README is a claim, and claims go stale: a resumed session
trusts "assembled, ready to stage" and stages a range whose pages changed
afterwards. This module derives each stage from the artifacts themselves and
names the next step. It reads the work-dir contract:

    work.json                {"page_files": {"contract": "diplomatic-v1", "print": "old"|"modern",
                                             "dir": "diplomatic", "scans": "pages"},
                              "pages": {"first": N, "last": M, "printed_offset": K},
                              "languages": ["la", "en"],
                              "mode": "create"|"translate-only"}
    diplomatic/pg-NNN.md     the diplomatic reading (source of truth), whoever read it
    edition/pg-NNN.md        derived by ``expand`` (never edited by hand)
    abbreviations.tsv        the mark table (required when "print" is "old")
    pending.tsv, long-s.tsv  ``expand`` doubts awaiting the editor (decisions.tsv)

Every work that declares ``page_files`` goes diplomatic -> ``expand`` ->
``edition/`` -> ``assemble``. A work from before that declaration keeps its
``"track"``: ``old-print`` reads into ``diplomatic/`` and expands;
``modern`` reads into ``transcription/`` and assembles from it directly.
    assembled/ASSEMBLY.json  ``assemble`` record (page hashes)
    ledger.jsonl             defects ledger
    translation-<lang>/<section>.md  checked against assembled/<section>.md for block,
                             footnote and link parity as each one lands
    manifests/<stem>.json + <stem>.preflight.json
    staged.jsonl             one line per submitted batch (the submit wrapper writes it)

``pages.first``/``last`` number the page files and scans (pg-NNN), never the
printed folios; ``printed_offset`` is the printed folio minus the file number
(pg-001 printed as p. 3: 2), which ``build`` hands the facsimile aligner.
Page files are named ``pg-NNN.md`` unless work.json sets
``"page_pattern": "p{n:03d}.md"``.

A work that predates the contract may declare in work.json where a step
lives instead: ``"scouted_in": "README.md (Source, page map)"`` and
``"assembler": "assemble.py + export_contract.py"`` (then ``assembled/`` is
stale when a reading page is newer than every assembled file). Every
manifest in ``manifests/`` is reported. When a versioned active batch is
declared, older versions of that batch are historical, not pending work.

Usage:

    python3 -m exscriptor.status works/<work>
    python3 -m exscriptor.status works/*            # one line per work
    python3 -m exscriptor.status works/<work> --json
"""
from __future__ import annotations

import datetime
import hashlib
import json
import re
from pathlib import Path

import typer
from typing_extensions import Annotated

from exscriptor import ledger as lg
from exscriptor import preflight
from exscriptor import release


def _excluded_pages(pages_cfg: dict, first: int, last: int, extra: list[int] | None = None) -> set[int]:
    """Explicitly excluded / blank leaf numbers inside ``first..last``."""
    out: set[int] = {n for n in (extra or []) if isinstance(n, int) and first <= n <= last}
    for key in ("exclude", "excluded", "blank", "blank_pdf", "excluded_contents_pdf", "title_leaf_pdf"):
        val = pages_cfg.get(key)
        if not isinstance(val, list):
            continue
        for item in val:
            if isinstance(item, int) and first <= item <= last:
                out.add(item)
            elif isinstance(item, list) and len(item) == 2 and all(isinstance(x, int) for x in item):
                a, b = max(first, item[0]), min(last, item[1])
                out.update(range(a, b + 1))
    return out


def _pages(d: Path, pattern: str, first: int, last: int, excluded: set[int] = frozenset()) -> tuple[int, list[int]]:
    have, missing = 0, []
    for n in range(first, last + 1):
        if n in excluded:
            continue
        if (d / pattern.format(n=n)).exists():
            have += 1
        else:
            missing.append(n)
    return have, missing


def _translation_targets(work: Path, lang: str) -> list[str]:
    """Section keys expected in ``translation-<lang>/``.

    Uses ``assembled/*.md`` when present; for translate-only works without
    ``assembled/``, reads ``targets.tsv`` (first column, skipping header) or
    ``live.json`` (sections carrying Latin text without ``lang``).
    """
    if (work / "assembled").exists():
        secs = sorted(p.stem for p in (work / "assembled").glob("*.md"))
        if secs:
            return secs
    tsv = work / "targets.tsv"
    if tsv.is_file():
        lines = [l.strip() for l in tsv.read_text(encoding="utf-8").splitlines() if l.strip()]
        ids = [l.split("\t")[0].strip() for l in lines[1:]] if len(lines) > 1 else []
        if ids:
            return ids
    live = work / "live.json"
    if live.is_file():
        try:
            doc = json.loads(live.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        found: list[str] = []

        def walk(nodes: list[dict]) -> None:
            for s in nodes:
                texts = s.get("texts") or {}
                if texts.get("la") and not texts.get(lang):
                    found.append(str(s["id"]))
                walk(s.get("children") or [])

        walk(doc.get("sections") or [])
        return found
    return []


def _ranges(nums: list[int]) -> str:
    out, start = [], None
    for i, n in enumerate(nums):
        if start is None:
            start = n
        if i + 1 == len(nums) or nums[i + 1] != n + 1:
            out.append(f"{start}" if start == n else f"{start}-{n}")
            start = None
    return ",".join(out[:8]) + ("…" if len(out) > 8 else "")


def _rows(tsv: Path) -> int | None:
    return max(0, len(tsv.read_text(encoding="utf-8").splitlines()) - 1) if tsv.exists() else None


def compute(work: Path) -> dict:
    cfg_path = work / "work.json"
    if not cfg_path.exists():
        return {"work": work.name, "legacy": True, "next": "legacy work (no work.json): read its README"}
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    pf = cfg.get("page_files") or {}
    st: dict = {"work": work.name, "track": cfg.get("track", "modern"), "mode": cfg.get("mode", "create")}
    old = pf.get("print") == "old" if pf else st["track"] == "old-print"
    expands = bool(pf) or st["track"] == "old-print"
    reading = work / (pf.get("dir") or ("diplomatic" if st["track"] == "old-print" else "transcription"))
    langs = cfg.get("languages", ["la"])
    pattern = cfg.get("page_pattern", "pg-{n:03d}.md")
    steps: list[tuple[bool, str]] = []

    if cfg.get("scouted_in"):
        steps.append((True, f"scout: in {cfg['scouted_in']}"))
    elif not (work / "SCOUT.md").exists() or not ((work / "structure.json").exists()
                                                   or (work / str(cfg.get("structure_builder") or "-")).is_file()):
        # a work whose tree comes from its headings has a builder instead: the build writes structure.json
        steps.append((False, "scout: write SCOUT.md and structure.json (TOC first)"))
    if old and not (work / "abbreviations.tsv").exists():
        steps.append((False, "scout: write ABBREVIATIONS.md and abbreviations.tsv from sample pages"))

    if st["mode"] != "translate-only" and "pages" in cfg:
        first, last = cfg["pages"]["first"], cfg["pages"]["last"]
        excluded = _excluded_pages(cfg["pages"], first, last)
        expected_pages = (last - first + 1) - len(excluded)
        scans = sorted(int(m[1]) for f in (work / (pf.get("scans") or "pages")).glob("*.*")
                       if (m := re.fullmatch(r"\D*(\d+)\.(?:jpe?g|png|tiff?)", f.name)))
        if scans and not (scans[0] <= first and last <= scans[-1]):
            # pages.first/last number the page files (pg-NNN, as the scans are numbered), never the
            # printed folios: Billuart IV-VI declared folios, and every span gate skipped their first leaves
            steps.append((False, f"work.json pages {first}-{last} reach past the scans ({scans[0]}-{scans[-1]}): "
                                 f"first/last number the page files and scans, not the printed folios; fix work.json"))
        have, missing = _pages(reading, pattern, first, last, excluded)
        st["pages"] = {"have": have, "of": expected_pages, "missing": _ranges(missing)}
        hint = ""
        runs = [g for g in sorted((work / "runs").glob("*/gate.json"))
                if any((g.parent / pattern.format(n=n)).exists() for n in missing)]
        if runs:
            gate = json.loads(runs[-1].read_text(encoding="utf-8"))
            passing = sum(1 for k, v in gate.items() if not v and int(k) in missing)
            # the count is the gate as it ran then: a gate tightened since refuses more (Billuart VI read
            # 440 passing on 2026-12-02; the same pages met 7 refusals on 2026-12-04)
            when = datetime.date.fromtimestamp(runs[-1].stat().st_mtime).isoformat()
            hint = (f"; {runs[-1].parent.relative_to(work)} has readings ({passing} passed the gate as it ran on "
                    f"{when}; page_gate checks them again with today's gates): "
                    f"python3 -m exscriptor.page_gate check {work} --run {runs[-1].parent.relative_to(work)} "
                    f"--pages {first}-{last} --promote --lexicon <corpus lexicon>, then fix the refused pages on the scan")
        steps.append((not missing, f"transcribe: {len(missing)} page(s) missing in {reading.name}/ ({_ranges(missing)}){hint}"))
        if expands:
            ed_have, ed_missing = _pages(work / "edition", pattern, first, last, excluded)
            pend = work / "pending.tsv"
            n_pend = _rows(pend)
            n_long = _rows(work / "long-s.tsv") or 0
            stale = any((work / "edition" / pattern.format(n=n)).exists() and
                        (reading / pattern.format(n=n)).stat().st_mtime >
                        (work / "edition" / pattern.format(n=n)).stat().st_mtime
                        for n in range(first, last + 1) if n not in excluded and (reading / pattern.format(n=n)).exists())
            st["edition"] = {"have": ed_have, "pending": n_pend, "long_s": n_long, "stale": stale}
            steps.append((not ed_missing and not stale and n_pend == 0 and n_long == 0,
                          f"expand: edition layer {'stale' if stale else ''} {len(ed_missing)} missing, "
                          f"{n_pend if n_pend is not None else '?'} pending, {n_long} long-s doubt(s) "
                          f"(editor pass -> decisions.tsv, then python3 -m exscriptor.build {work})"))
        rec = work / "assembled" / "ASSEMBLY.json"
        recs = [rec] if rec.exists() else (
            sorted((work / "assembled").glob("ASSEMBLY-*.json"))
            if (work / "assembled").is_dir() else []
        )
        if cfg.get("assembler"):
            built = [q.stat().st_mtime for q in (work / "assembled").glob("*.md")] \
                if (work / "assembled").exists() else []
            newest_page = max((q.stat().st_mtime for q in reading.glob("*.md")), default=0)
            stale = not built or newest_page > max(built)
            steps.append((not stale, f"assemble ({cfg['assembler']}): "
                                     f"{'stale or missing: rebuild' if stale else f'{len(built)} section(s), current'}"))
        elif recs:
            datas = [json.loads(r.read_text(encoding="utf-8")) for r in recs]
            skipped_union = sorted({n for d in datas for n in (d.get("skipped_pages") or [])})
            all_excluded = _excluded_pages(cfg["pages"], first, last, skipped_union)
            expected_asm = (last - first + 1) - len(all_excluded)
            pages_by_name = {}
            changed_set: set[str] = set()
            for d in datas:
                for p in d["pages"]:
                    pages_by_name[p["name"]] = p
                    q = next((cand for cand in (work / p["path"], Path(p["path"])) if cand.is_file()), None)
                    if not q or hashlib.sha256(q.read_bytes()).hexdigest() != p["sha256"]:
                        changed_set.add(p["name"])
            changed = sorted(changed_set)
            total_sections = sum(len(d["sections"]) for d in datas)
            st["assembly"] = {"sections": total_sections, "pages": len(pages_by_name),
                              "stale_pages": changed[:10]}
            steps.append((not changed and len(pages_by_name) == expected_asm,
                          f"assemble: {len(changed)} page(s) changed since assembly; "
                          f"{len(pages_by_name)}/{expected_asm} pages assembled"))
        else:
            steps.append((False, f"assemble: no assembled/ASSEMBLY.json (python3 -m exscriptor.build {work})"))

    led = work / "ledger.jsonl"
    if led.exists():
        rows = lg.load(led)
        n_open = sum(r["verdict"] == "open" for r in rows)
        st["ledger"] = {"rows": len(rows), "open": n_open}
        steps.append((n_open == 0, f"adjudicate: {n_open} open ledger row(s)"))

    for lang in langs:
        if lang == "la":
            continue
        sections = _translation_targets(work, lang)
        tdir = work / f"translation-{lang}"
        # Only merged master files (<section>.md) count as done; draft part fragments
        # (<section>.part-01.md) carry a dot in their stem and do not finish a section.
        done = {p.stem for p in tdir.glob("*.md") if "." not in p.stem} if tdir.exists() else set()
        todo = [s for s in sections if s not in done]
        st[f"translation-{lang}"] = {"done": len(done), "todo": len(todo)}
        steps.append((bool(sections) and not todo, f"translate {lang}: {len(todo)} section(s) untranslated"))
        # Checked as each unit lands: a footnote dropped in one unit is found
        # there, not at preflight after the drift has spread.
        drift = [f"{s} ({'; '.join(d)})" for s in sections
                 if (work / "assembled" / f"{s}.md").exists() and (tdir / f"{s}.md").exists()
                 for d in [preflight.parity({"la": (work / "assembled" / f"{s}.md").read_text(encoding="utf-8"),
                                             lang: (tdir / f"{s}.md").read_text(encoding="utf-8")})] if d]
        st[f"translation-{lang}"]["parity"] = drift
        if done:
            steps.append((not drift, f"parity {lang}: {len(drift)} section(s) differ from the Latin"
                          + (": " + ", ".join(drift[:5]) if drift else "")))

    manifests = sorted((p for p in (work / "manifests").glob("*.json") if not p.name.endswith(".preflight.json")),
                       key=lambda p: p.stat().st_mtime) if (work / "manifests").exists() else []
    staged = work / "staged.jsonl"
    entries = [json.loads(l) for l in staged.read_text(encoding="utf-8").splitlines() if l.strip()] \
        if staged.exists() else []
    st["manifests"] = []
    active = (cfg.get("manifest") or {}).get("batch_slug", "")
    active_version = re.fullmatch(r"(.+)-v(\d+)", active) if isinstance(active, str) else None
    if not any(p.stem == active for p in manifests):
        active_version = None
    for m in manifests:
        why = preflight.verify(m)
        sha = hashlib.sha256(m.read_bytes()).hexdigest()
        hit = [e for e in entries if e.get("sha256") == sha]
        st["manifests"].append({"name": m.name, "preflight": why or "passed",
                                "staged": hit[-1] if hit else None})
        version = re.fullmatch(r"(.+)-v(\d+)", m.stem)
        historical = (active_version and version and version.group(1) == active_version.group(1)
                      and int(version.group(2)) < int(active_version.group(2)))
        if not historical:
            steps.append((why is None, f"preflight {m.name}: {why or 'passed'}"))
            steps.append((bool(hit), f"stage {m.name} (submit wrapper)"))
    if manifests:
        st["manifest"] = {"latest": manifests[-1].name, "preflight": st["manifests"][-1]["preflight"]}
        st["staged"] = st["manifests"][-1]["staged"]
    else:
        steps.append((False, f"build the manifest: python3 -m exscriptor.build {work}"))

    st["steps"] = [{"done": ok, "step": s} for ok, s in steps]
    pending = [s for ok, s in steps if not ok]
    if pending:
        st["next"] = pending[0]
    elif (st.get("staged") or {}).get("status", "").lower() == "pending":
        st["next"] = f"await approval of batch {st['staged'].get('batch_id')}, then verify live and close out"
    else:
        st["next"] = "verify live, then close out (KB report)"
    return st


def main(
    works: Annotated[list[Path], typer.Argument(help="Work directories")],
    as_json: Annotated[bool, typer.Option("--json")] = False,
):
    """Compute each work's stage from its files and name the next step."""
    results = [compute(w) for w in works if w.is_dir()]
    if as_json:
        print(json.dumps(results, ensure_ascii=False, indent=1))
        return
    if len(results) == 1 and not results[0].get("legacy"):
        st = results[0]
        print(f"{st['work']}  mode={st['mode']}")
        for s in st["steps"]:
            print(f"  [{'x' if s['done'] else ' '}] {s['step']}")
        # the shared clone every job imports: staging refuses it when it is changed, off main or behind
        for problem in release.problems():
            print(f"  [!] {problem}")
        print(f"next: {st['next']}")
        return
    for st in results:
        print(f"{st['work']:45s} {st['next']}")


app = typer.Typer(add_completion=False)
app.command()(main)


if __name__ == "__main__":
    app()
