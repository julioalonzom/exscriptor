"""Facsimile offsets checked against the work's own page files.

A facsimile row says "this leaf begins at character ``text_offset`` of this
section's source text". An OCR aligner gets that roughly right: a line early,
or a few hundred characters late when the page opens above an inline note,
and a score window that contains the leaf passes either. The work's page
files are exact: ``<work>/edition/<leaf>.md`` starts at the leaf's first
printed character. So the leaf's opening is located in the section's text by
literal search, notes and markup aside, and must sit at the recorded offset.

A leaf that begins mid-word (the previous one ended « sapien- ») is found
inside the joined word, and the offset is the character where it begins.
A row with offset 0 holds the section's start (a heading below the previous
section's tail on the same leaf); ``facsimile-start`` checks that. Leaves
without a page file (blank, stamp, plate) are not checked.

    python3 -m exscriptor.facsimile works/x/manifests/x-v1.json          # audit
    python3 -m exscriptor.facsimile works/x/manifests/x-v1.json --fix    # rewrite <work>/facsimile-manifest.json

``--fix`` sets every offset to the located opening and drops a row whose leaf
shares no text with its section when the same leaf is filed under another
section (a misfiling). It writes ``<work>/qa-reports/facsimile-offset-audit.json``.
Then rebuild the manifest and rerun preflight.
"""
from __future__ import annotations

from collections import Counter
import json
import re
from pathlib import Path

import typer
from typing_extensions import Annotated

PROBE = 60
# the print's margin rubric can sit in the section's text inside the leaf's first
# line, so the long probe crosses it and finds nothing; the short one still finds the leaf
PROBE_SHORT = 30


def _norm(text: str) -> tuple[str, list[int]]:
    """Text without inline notes, emphasis or heading marks, whitespace runs as
    one space; with each kept character's index in the original."""
    out, idx, i, depth = [], [], 0, 0
    while i < len(text):
        if text.startswith("^[", i):
            depth, i = depth + 1, i + 2
            continue
        c = text[i]
        if depth:
            depth += {"[": 1, "]": -1}.get(c, 0)
        elif c.isspace():
            if out and out[-1] != " ":
                out.append(" ")
                idx.append(i)
        elif c not in "*_#>":
            out.append(c)
            idx.append(i)
        i += 1
    return "".join(out), idx


def page_opening(page: str) -> str:
    body = re.sub(r"<!--.*?-->", "", page, flags=re.S)
    return _norm(body)[0].strip()


def locate(section: str, page: str, near: int = 0) -> int | None:
    """Index in ``section`` where the leaf whose page file is ``page`` begins."""
    s, sidx = _norm(section)
    opening = page_opening(page)
    if not opening:
        return None
    first, _, rest = opening.partition(" ")
    probe = rest[:PROBE]
    if not probe:
        hits = [m.start() for m in re.finditer(re.escape(first), s)]
        return min((sidx[h] for h in hits), key=lambda o: abs(o - near), default=None)
    cands = _hits(s, first, probe)
    if not cands:
        cands = _hits(s, first, rest[:PROBE_SHORT])
    return min((sidx[c] for c in cands), key=lambda o: abs(o - near), default=None)


def _hits(s: str, first: str, probe: str) -> list[int]:
    cands = []
    for m in re.finditer(re.escape(" " + probe), s):
        head = s[:m.start()]
        if head.endswith(first):          # « first rest », or « …first rest » mid-word
            cands.append(m.start() - len(first))
    return cands


def section_paths(sections: list[dict]) -> tuple[dict[str, dict], set[str]]:
    """Map every section to its full slash-joined ``section_path`` (``parent/slug``).

    Accepts both built-manifest sections (``section_key`` / ``parent_key``) and
    ``structure.json`` nodes (``key`` / ``parent``, honoring ``live_path``).
    Mirrors the platform import engine's path resolution: returns ``(by_path, ambiguous)``.
    """
    by_key: dict[str, dict] = {}
    for s in sections:
        k = s.get("section_key") or s.get("key") or s.get("slug")
        if k is not None:
            by_key[str(k)] = s

    memo: dict[str, str] = {}

    def resolve(sec: dict, seen: set[str]) -> str:
        k = str(sec.get("section_key") or sec.get("key") or sec.get("slug") or "")
        if k in memo:
            return memo[k]
        if sec.get("live_path"):
            path = str(sec["live_path"])
            memo[k] = path
            return path
        slug = str(sec.get("slug") or sec.get("key") or sec.get("section_key") or "")
        parent_key = sec.get("parent_key") if "parent_key" in sec else sec.get("parent")
        if parent_key and str(parent_key) in by_key and str(parent_key) not in seen:
            parent_path = resolve(by_key[str(parent_key)], seen | {k})
            path = f"{parent_path}/{slug}" if parent_path else slug
        else:
            path = slug
        memo[k] = path
        return path

    by_path: dict[str, dict] = {}
    ambiguous: set[str] = set()
    for s in sections:
        path = resolve(s, set())
        if path in by_path:
            ambiguous.add(path)
        else:
            by_path[path] = s
    for p in ambiguous:
        by_path.pop(p, None)
    return by_path, ambiguous


def _section_source_text(sec: dict, language: str) -> str | None:
    for t in sec.get("texts") or []:
        if t.get("language") == language and t.get("role") != "translation":
            return t.get("content", "")
    return None


def _source_texts(work: dict, language: str) -> dict[str, str]:
    by_path, _ = section_paths(work.get("sections") or [])
    out: dict[str, str] = {}
    for path, sec in by_path.items():
        content = _section_source_text(sec, language)
        if content is not None:
            out[path] = content
    return out


def validate_rows(work: dict, *, language: str | None = None,
                  require_sha256: bool = False) -> list[str]:
    """Check one work's facsimile rows against its sections and server contract.

    Checks section_path existence/uniqueness (when the work carries its section
    tree, i.e. ``create``), non-null ``text_offset`` against sections that
    actually carry original-language text and within their length, duplicate
    ``(section_path, sequence)`` pairs, and required ``sha256`` hashes when
    ``require_sha256`` is set.
    """
    rows = list(work.get("facsimile") or [])
    for op in work.get("operations") or []:
        if op.get("op") == "set_facsimile":
            rows.extend(op.get("pages") or [])
    if not rows:
        return []
    errors: list[str] = []
    mode = work.get("import_mode")
    sections = work.get("sections") or []
    lang = language or work.get("original_language") or "la"
    by_path, ambiguous = section_paths(sections) if sections else ({}, set())

    seq_counts = Counter((r.get("section_path"), r.get("sequence")) for r in rows if r.get("sequence") is not None)
    for (path, seq), count in seq_counts.items():
        if count > 1:
            errors.append(f"facsimile {path} has {count} pages at sequence {seq}")

    missing_sha = [r.get("filename") for r in rows if not r.get("sha256")]
    if require_sha256 and missing_sha:
        sample = ", ".join(str(f) for f in dict.fromkeys(missing_sha) if f)[:120]
        errors.append(
            f"facsimile has {len(missing_sha)} row(s) without sha256 ({sample}): "
            "run python3 -m exscriptor.upload_scans <manifest> before preflight and submit"
        )

    if sections:
        check_missing_path = mode in (None, "create")
        for r in rows:
            path = str(r.get("section_path") or "")
            if path in ambiguous:
                errors.append(f"facsimile section path is ambiguous: {path}")
                continue
            sec = by_path.get(path)
            if sec is None:
                if check_missing_path:
                    errors.append(f"facsimile section path does not exist: {path}")
                continue
            off = r.get("text_offset")
            if off is not None:
                content = _section_source_text(sec, lang)
                if content is None:
                    errors.append(f"facsimile {path} has no {lang} text for text_offset {off}")
                elif off < 0 or off > len(content):
                    errors.append(
                        f"facsimile {path} text_offset {off} is past the end of its {lang} text ({len(content)} characters)"
                    )
    return errors


def audit(manifest: dict, work_dir: Path, language: str = "la") -> list[dict]:
    """One record per checked row: the row, where its leaf opens, and a
    finding when the two differ (``found`` None: the leaf is not in the section)."""
    pages = work_dir / "edition"
    out = []
    if not pages.is_dir():
        return out
    for w in manifest.get("works") or []:
        texts = _source_texts(w, language)
        for r in w.get("facsimile") or []:
            off = r.get("text_offset")
            page = pages / (Path(r["filename"]).stem + ".md")
            path = str(r.get("section_path") or "")
            if off is None or not page.exists() or path not in texts:
                continue
            found = locate(texts[path], page.read_text(encoding="utf-8"), off)
            if off == 0 and found != 0:
                continue                    # section begins lower on this leaf
            if found == off:
                continue
            where = f"{r['section_path']} {r['filename']}"
            out.append({"row": r, "found": found,
                        "finding": f"{where}: offset {off}, the leaf opens at {found}" if found is not None
                        else f"{where}: the leaf's opening is not in this section's text"})
    return out


def gate(manifest: dict, work_dir: Path, language: str = "la") -> list[str]:
    return [a["finding"] for a in audit(manifest, work_dir, language)]


def fix(manifest: dict, work_dir: Path, language: str = "la") -> dict:
    """Rewrite ``<work>/facsimile-manifest.json`` from the audit."""
    path = work_dir / "facsimile-manifest.json"
    rows = json.loads(path.read_text(encoding="utf-8"))
    found = audit(manifest, work_dir, language)
    key = lambda r: (r["filename"], r["section_path"])
    by_key = {key(a["row"]): a for a in found}
    filed = {}
    for r in rows:
        filed[r["filename"]] = filed.get(r["filename"], 0) + 1
    moved, dropped, open_ = [], [], []
    kept = []
    for r in rows:
        a = by_key.get(key(r))
        if a is None:
            kept.append(r)
        elif a["found"] is not None:
            moved.append({**key_dict(r), "from": r["text_offset"], "to": a["found"]})
            kept.append({**r, "text_offset": a["found"]})
        elif filed[r["filename"]] > 1:
            dropped.append(key_dict(r))
        else:
            open_.append(a["finding"])
            kept.append(r)
    for p in {d["section_path"] for d in dropped}:
        for i, r in enumerate(x for x in kept if x["section_path"] == p):
            r["sequence"] = i
    path.write_text(json.dumps(kept, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    report = {"moved": moved, "dropped_misfiled": dropped, "unresolved": open_}
    qa = work_dir / "qa-reports"
    qa.mkdir(exist_ok=True)
    (qa / "facsimile-offset-audit.json").write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return report


def key_dict(r: dict) -> dict:
    return {"filename": r["filename"], "section_path": r["section_path"]}


def main(
    manifest: Annotated[Path, typer.Argument(help="The built manifest carrying the facsimile")],
    work_dir: Annotated[Path | None, typer.Option(help="Work dir (default: the manifests dir's parent)")] = None,
    language: Annotated[str, typer.Option(help="Source language of the offsets")] = "la",
    do_fix: Annotated[bool, typer.Option("--fix", help="Rewrite <work>/facsimile-manifest.json")] = False,
):
    """Check (or fix) every facsimile offset against the leaf's page file."""
    from exscriptor.preflight import default_work_dir
    wd = work_dir or default_work_dir(manifest)
    m = json.loads(manifest.read_text(encoding="utf-8"))
    if do_fix:
        rep = fix(m, wd, language)
        print(f"moved {len(rep['moved'])}, dropped {len(rep['dropped_misfiled'])} misfiled, "
              f"unresolved {len(rep['unresolved'])} -> {wd / 'facsimile-manifest.json'}")
        for f in rep["unresolved"]:
            print("  " + f)
        print("next: rebuild the manifest, then python3 -m exscriptor.preflight")
        raise typer.Exit(1 if rep["unresolved"] else 0)
    found = gate(m, wd, language)
    for f in found[:20]:
        print("  " + f)
    print(f"{len(found)} offset finding(s)" + (" (fix: --fix, rebuild, preflight)" if found else ""))
    raise typer.Exit(1 if found else 0)


app = typer.Typer(add_completion=False)
app.command()(main)


if __name__ == "__main__":
    app()
