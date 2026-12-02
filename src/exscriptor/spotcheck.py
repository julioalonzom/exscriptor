"""Hash-seeded random blind spot-checking against raw page scans.

Preflight's deterministic gates catch structural, orthographic, and OOV errors,
but cannot detect fluent optical errors that remain valid Latin (such as
``fit``/``sit`` or ``fine``/``sine`` in 16th-17th c. prints, or a dropped
column). This module closes that gap empirically without hardcoding any paid
API:

1. ``python3 -m exscriptor.spotcheck sample <work> [--count 12]``
   Hashes every page file to seed a deterministic, unpredictable random sample
   stratified across the whole work (plus high-risk ``f``/``ſ`` optical-trap
   passages when present). Writes:
     - ``spotcheck/tasks.jsonl``: blind reader inputs ONLY (page image,
       ``image_sha256``, vertical band, 2-word locator, word count — zero
       expected text).
     - ``spotcheck/manifest.json``: hash-sealed expected excerpts and page
       hashes.

2. An independent blind vision reader (any model/subagent with no access to the
   page files) reads each task from its image and writes
   ``spotcheck/readings.jsonl`` (one JSON object per line:
   ``{id, image_sha256, reading, reader, confidence?}``).

3. ``python3 -m exscriptor.spotcheck grade <work> [--max-wer 0.02]``
   Verifies anti-gaming invariants (page-file freshness, ``image_sha256``
   match, completeness, no copy-pasted readings), scores content WER strictly
   on the unseen continuation after the 2-word locator, flags any ``f``/``s``
   optical swaps, and writes ``spotcheck/report.json``.

``exscriptor.preflight`` runs ``verify()`` automatically whenever
``<work>/spotcheck/`` exists (or ``--require-spot-check`` / ``work.json``
``"spot_check": true`` is set).
"""
from __future__ import annotations

import difflib
import hashlib
import json
import random
import re
import unicodedata
from pathlib import Path
from typing import Annotated

import typer

DEFAULT_COUNT = 12
DEFAULT_WORDS = 18
DEFAULT_MAX_WER = 0.02
LOCATOR_WORDS = 2

OPTICAL_TRAP_WORDS = frozenset({
    "fit", "sit", "fine", "sine", "funt", "sunt", "fui", "sui",
    "fuis", "suis", "finis", "sinis", "fines", "sines",
})

LIGATURES = {
    "æ": "ae", "Æ": "ae", "œ": "oe", "Œ": "oe",
    "ę": "ae", "Ę": "ae", "ſ": "s", "ß": "ss",
}
ZONE_LINE = re.compile(r"^\s*<<<(?:END )?[A-Z-]+>>>\s*$")
COMMENT_RE = re.compile(r"<!--.*?-->", re.S)
HEADING_LINE = re.compile(r"^\s*(?:#+|\*\*[^*\n]+\*\*)\s*$")
IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff")

app = typer.Typer(add_completion=False, help="Hash-seeded random blind spot-check against raw page scans.")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def strip_notes(text: str) -> str:
    """Remove inline ^[…] notes/marginalia (handling nested brackets)."""
    out: list[str] = []
    i, n = 0, len(text)
    while i < n:
        if text[i:i + 2] == "^[":
            depth = 1
            i += 2
            while i < n and depth > 0:
                if text[i] == "[":
                    depth += 1
                elif text[i] == "]":
                    depth -= 1
                i += 1
        else:
            out.append(text[i])
            i += 1
    return "".join(out)


def fold_tokens(text: str) -> list[str]:
    """Orthography/markup-neutral content tokens that preserve f vs s distinctions."""
    t = strip_notes(COMMENT_RE.sub(" ", text))
    for k, v in LIGATURES.items():
        t = t.replace(k, v)
    t = unicodedata.normalize("NFD", t)
    t = "".join(ch for ch in t if unicodedata.category(ch) != "Mn")
    t = t.lower().replace("v", "u").replace("j", "i")
    return re.findall(r"[a-z]+", t)


def clean_body_words(page_text: str) -> list[str]:
    """Extract readable body words from a page file, dropping comments, zones, headings, and inline notes."""
    text = COMMENT_RE.sub(" ", page_text)
    lines = []
    for line in text.splitlines():
        if ZONE_LINE.match(line) or HEADING_LINE.match(line):
            continue
        lines.append(line)
    body = strip_notes("\n".join(lines))
    body = re.sub(r"[*_`~]", "", body)
    return re.findall(r"[^\s]+", body)


def find_page_dir(work_dir: Path, pages_dir: Path | None = None) -> Path | None:
    if pages_dir is not None:
        p = pages_dir if pages_dir.is_absolute() else work_dir / pages_dir
        return p if p.is_dir() else None
    candidates: list[Path] = [work_dir / "edition"]
    try:
        cfg = json.loads((work_dir / "work.json").read_text(encoding="utf-8"))
        pf_dir = (cfg.get("page_files") or {}).get("dir")
        if pf_dir:
            candidates.append(work_dir / pf_dir)
    except (OSError, ValueError):
        pass
    for name in ("diplomatic", "transcription", "cleanup"):
        p = work_dir / name
        if p not in candidates:
            candidates.append(p)
    return next((d for d in candidates if d.is_dir() and any(d.glob("*.md"))), None)


def page_hashes(page_dir: Path) -> tuple[dict[str, str], str]:
    """Return ({filename: sha256}, combined_pages_sha256) for sorted *.md files."""
    files = sorted(page_dir.glob("*.md"))
    hashes = {f.name: sha256_file(f) for f in files}
    digest = sha256_bytes(json.dumps(hashes, sort_keys=True).encode("utf-8"))
    return hashes, digest


def find_page_image(work_dir: Path, page_stem: str, images_dir: Path | None = None) -> Path | None:
    dirs: list[Path] = []
    if images_dir is not None:
        dirs.append(images_dir if images_dir.is_absolute() else work_dir / images_dir)
    for rel in ("pages", "raw/pages", "scans", "images", "facsimile"):
        d = work_dir / rel
        if d not in dirs:
            dirs.append(d)
    for d in dirs:
        if not d.is_dir():
            continue
        for ext in IMAGE_EXTS:
            cand = d / f"{page_stem}{ext}"
            if cand.is_file():
                return cand
    return None


def _band_for_position(index: int, total: int) -> str:
    frac = index / max(total, 1)
    if frac < 0.25:
        return "top"
    if frac < 0.50:
        return "upper-middle"
    if frac < 0.75:
        return "lower-middle"
    return "bottom"


def _extract_passage(words: list[str], start: int, length: int) -> tuple[str, str]:
    locator = " ".join(words[start:start + LOCATOR_WORDS])
    expected = " ".join(words[start + LOCATOR_WORDS:start + LOCATOR_WORDS + length])
    return locator, expected


def _find_optical_trap(words: list[str], length: int, rng: random.Random) -> tuple[int, str] | None:
    """Find a passage whose blind continuation contains a valid-Latin f/long-s trap word."""
    hits: list[tuple[int, str]] = []
    min_pos = LOCATOR_WORDS
    max_pos = len(words) - max(4, length // 2)
    for idx in range(min_pos, max(min_pos, max_pos)):
        folded = fold_tokens(words[idx])
        if folded and folded[0] in OPTICAL_TRAP_WORDS:
            start = max(0, idx - LOCATOR_WORDS - rng.randint(0, min(3, max(0, idx - LOCATOR_WORDS))))
            if start + LOCATOR_WORDS + min(8, length) <= len(words):
                hits.append((start, folded[0]))
    return rng.choice(hits) if hits else None


def sample(
    work_dir: Path,
    *,
    count: int = DEFAULT_COUNT,
    words_per_sample: int = DEFAULT_WORDS,
    pages_dir: Path | None = None,
    images_dir: Path | None = None,
    out_dir: Path | None = None,
) -> dict:
    """Create a hash-seeded stratified blind spot-check sample for ``work_dir``."""
    pdir = find_page_dir(work_dir, pages_dir)
    if pdir is None:
        raise FileNotFoundError(f"no page files (*.md) found under {work_dir}")
    hashes, combined_sha = page_hashes(pdir)
    rng = random.Random(combined_sha)

    min_words = LOCATOR_WORDS + max(8, words_per_sample)
    eligible: list[tuple[Path, list[str]]] = []
    for fname in sorted(hashes):
        fp = pdir / fname
        words = clean_body_words(fp.read_text(encoding="utf-8"))
        if len(words) >= min_words:
            eligible.append((fp, words))
    if not eligible:
        raise ValueError(f"no pages in {pdir} have at least {min_words} readable body words")

    n_samples = min(max(1, count), len(eligible))
    # Stratified selection across the whole work (beginning -> middle -> end)
    chosen: list[tuple[Path, list[str]]] = []
    step = len(eligible) / n_samples
    for i in range(n_samples):
        lo = int(i * step)
        hi = max(lo + 1, int((i + 1) * step))
        chosen.append(rng.choice(eligible[lo:hi]))

    # Reserve up to 25% of slots for optical-trap passages when present
    max_traps = max(1, n_samples // 4)
    trap_slots = 0
    manifest_tasks: list[dict] = []
    blind_tasks: list[dict] = []
    for idx, (fp, words) in enumerate(chosen, 1):
        tid = f"sc-{idx:03d}"
        trap_hit = _find_optical_trap(words, words_per_sample, rng) if trap_slots < max_traps else None
        if trap_hit is not None:
            start, trap_word = trap_hit
            kind = "optical-trap"
            trap_slots += 1
        else:
            max_start = max(0, len(words) - (LOCATOR_WORDS + words_per_sample))
            start = rng.randint(0, max_start)
            trap_word = None
            kind = "random"
        locator, expected = _extract_passage(words, start, words_per_sample)
        band = _band_for_position(start, len(words))
        img = find_page_image(work_dir, fp.stem, images_dir)
        img_rel = str(img.relative_to(work_dir)) if img and img.is_relative_to(work_dir) else (str(img) if img else None)
        img_sha = sha256_file(img) if img else None

        blind_tasks.append({
            "id": tid,
            "page": fp.name,
            "image": img_rel,
            "image_sha256": img_sha,
            "kind": kind,
            "band": band,
            "locator": locator,
            "words_to_read": len(expected.split()),
            "instruction": (
                f"Open image {img_rel or fp.stem}, locate the passage in the {band} band starting "
                f"immediately after {locator!r}, and transcribe the next {len(expected.split())} body "
                "words verbatim from the scan (skip inline footnotes/marginalia). Return JSON with "
                "keys: id, image_sha256, reading, reader, confidence."
            ),
        })
        manifest_tasks.append({
            "id": tid,
            "page": fp.name,
            "page_sha256": hashes[fp.name],
            "image": img_rel,
            "image_sha256": img_sha,
            "kind": kind,
            "band": band,
            "locator": locator,
            "expected": expected,
            **({"trap_word": trap_word} if trap_word else {}),
        })

    dest = out_dir or (work_dir / "spotcheck")
    dest.mkdir(parents=True, exist_ok=True)
    pdir_rel = str(pdir.relative_to(work_dir)) if pdir.is_relative_to(work_dir) else str(pdir)
    manifest = {
        "version": 1,
        "pages_dir": pdir_rel,
        "pages_sha256": combined_sha,
        "page_hashes": hashes,
        "count": len(manifest_tasks),
        "words_per_sample": words_per_sample,
        "tasks": manifest_tasks,
    }
    (dest / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (dest / "tasks.jsonl").write_text(
        "".join(json.dumps(t, ensure_ascii=False) + "\n" for t in blind_tasks),
        encoding="utf-8",
    )
    return manifest


def _levenshtein(ref: list[str], hyp: list[str]) -> int:
    if not ref:
        return len(hyp)
    if not hyp:
        return len(ref)
    prev = list(range(len(hyp) + 1))
    for i, rw in enumerate(ref, 1):
        curr = [i] + [0] * len(hyp)
        for j, hw in enumerate(hyp, 1):
            cost = 0 if rw == hw else 1
            curr[j] = min(prev[j] + 1, curr[j - 1] + 1, prev[j - 1] + cost)
        prev = curr
    return prev[-1]


def _optical_swaps(ref: list[str], hyp: list[str]) -> list[tuple[str, str]]:
    """Detect any aligned substitution where only f <-> s differs (e.g. fit/sit, perficere/persicere)."""
    sm = difflib.SequenceMatcher(None, ref, hyp, autojunk=False)
    swaps: list[tuple[str, str]] = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag != "replace":
            continue
        for rw, hw in zip(ref[i1:i2], hyp[j1:j2]):
            if rw != hw and rw.replace("f", "s") == hw.replace("f", "s"):
                swaps.append((rw, hw))
    return swaps


def _strip_leading_locator(reading_tokens: list[str], locator_tokens: list[str]) -> list[str]:
    if locator_tokens and reading_tokens[:len(locator_tokens)] == locator_tokens:
        return reading_tokens[len(locator_tokens):]
    return reading_tokens


def verify(
    work_dir: Path,
    *,
    max_wer: float = DEFAULT_MAX_WER,
    out_dir: Path | None = None,
    write_report: bool = False,
) -> dict:
    """Verify blind spot-check integrity and empirical accuracy against current page files."""
    dest = out_dir or (work_dir / "spotcheck")
    manifest_path = dest / "manifest.json"
    readings_path = dest / "readings.jsonl"
    integrity_errors: list[str] = []

    if not manifest_path.is_file():
        return {
            "passed": False,
            "integrity_errors": [f"missing {manifest_path.name}: run `python3 -m exscriptor.spotcheck sample {work_dir}`"],
            "sampled_wer": None,
            "max_wer": max_wer,
            "total_words": 0,
            "total_errors": 0,
            "optical_swaps": [],
            "samples": [],
        }

    manifest_raw = manifest_path.read_bytes()
    manifest = json.loads(manifest_raw.decode("utf-8"))
    pdir = Path(manifest["pages_dir"])
    if not pdir.is_absolute():
        pdir = work_dir / pdir
    if not pdir.is_dir():
        integrity_errors.append(f"sampled pages_dir missing: {manifest['pages_dir']}")
    else:
        cur_hashes, cur_sha = page_hashes(pdir)
        if cur_sha != manifest.get("pages_sha256"):
            changed = sorted(
                k for k in set(cur_hashes) | set(manifest.get("page_hashes") or {})
                if cur_hashes.get(k) != (manifest.get("page_hashes") or {}).get(k)
            )
            integrity_errors.append(
                f"stale spotcheck: {len(changed)} page file(s) changed since sampling "
                f"({', '.join(changed[:6])}{'...' if len(changed) > 6 else ''}); re-run `spotcheck sample` and re-read"
            )

    if not readings_path.is_file():
        integrity_errors.append(
            f"missing {readings_path.name}: have an independent blind reader transcribe {dest / 'tasks.jsonl'}"
        )
        return {
            "passed": False,
            "manifest_sha256": sha256_bytes(manifest_raw),
            "readings_sha256": None,
            "pages_sha256": manifest.get("pages_sha256"),
            "integrity_errors": integrity_errors,
            "sampled_wer": None,
            "max_wer": max_wer,
            "total_words": 0,
            "total_errors": 0,
            "optical_swaps": [],
            "samples": [],
        }

    readings_raw = readings_path.read_bytes()
    by_id: dict[str, dict] = {}
    for lineno, line in enumerate(readings_raw.decode("utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            integrity_errors.append(f"readings.jsonl line {lineno}: invalid JSON ({exc})")
            continue
        rid = str(row.get("id") or "")
        if not rid:
            integrity_errors.append(f"readings.jsonl line {lineno}: missing id")
            continue
        if rid in by_id:
            integrity_errors.append(f"readings.jsonl: duplicate id {rid!r}")
            continue
        by_id[rid] = row

    seen_readings: dict[str, str] = {}
    total_words = 0
    total_errors = 0
    all_swaps: list[dict] = []
    sample_reports: list[dict] = []

    for task in manifest.get("tasks") or []:
        tid = task["id"]
        row = by_id.get(tid)
        if row is None:
            integrity_errors.append(f"{tid} ({task['page']}): missing blind reading")
            continue
        reader = str(row.get("reader") or "").strip()
        reading = str(row.get("reading") or "").strip()
        if not reader:
            integrity_errors.append(f"{tid} ({task['page']}): missing reader identity")
        if not reading:
            integrity_errors.append(f"{tid} ({task['page']}): empty reading")
            continue
        if task.get("image_sha256") and row.get("image_sha256") != task["image_sha256"]:
            integrity_errors.append(
                f"{tid} ({task['page']}): image_sha256 mismatch (blind reader did not prove it opened {task['image']})"
            )

        norm_key = " ".join(fold_tokens(reading))
        if norm_key and norm_key in seen_readings and norm_key != " ".join(fold_tokens(task["expected"])):
            integrity_errors.append(
                f"{tid} ({task['page']}): identical reading copy-pasted from {seen_readings[norm_key]}"
            )
        elif norm_key:
            seen_readings[norm_key] = tid

        loc_toks = fold_tokens(task["locator"])
        exp_toks = fold_tokens(task["expected"])
        hyp_toks = _strip_leading_locator(fold_tokens(reading), loc_toks)
        errs = _levenshtein(exp_toks, hyp_toks)
        swaps = _optical_swaps(exp_toks, hyp_toks)
        wer = round(errs / max(len(exp_toks), 1), 5)
        total_words += len(exp_toks)
        total_errors += errs
        for exp_w, hyp_w in swaps:
            all_swaps.append({"id": tid, "page": task["page"], "page_file": exp_w, "blind_read": hyp_w})
        sample_reports.append({
            "id": tid,
            "page": task["page"],
            "kind": task.get("kind", "random"),
            "words": len(exp_toks),
            "errors": errs,
            "wer": wer,
            "optical_swaps": [[a, b] for a, b in swaps],
            **({"expected": task["expected"], "reading": reading} if errs else {}),
        })

    sampled_wer = round(total_errors / max(total_words, 1), 5) if total_words else 1.0
    passed = (not integrity_errors) and (sampled_wer <= max_wer) and (not all_swaps)
    report = {
        "passed": passed,
        "manifest_sha256": sha256_bytes(manifest_raw),
        "readings_sha256": sha256_bytes(readings_raw),
        "pages_sha256": manifest.get("pages_sha256"),
        "sampled_wer": sampled_wer,
        "max_wer": max_wer,
        "total_words": total_words,
        "total_errors": total_errors,
        "optical_swaps": all_swaps,
        "integrity_errors": integrity_errors,
        "samples": sample_reports,
    }
    if write_report:
        (dest / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report


def findings_for_preflight(work_dir: Path, *, require: bool = False, max_wer: float = DEFAULT_MAX_WER) -> tuple[list[str], str]:
    """Return ``(findings, info_summary)`` for ``exscriptor.preflight``."""
    dest = work_dir / "spotcheck"
    has_spotcheck = (dest / "manifest.json").is_file() or (dest / "readings.jsonl").is_file()
    if not has_spotcheck and not require:
        return [], f"not run (run `python3 -m exscriptor.spotcheck sample {work_dir}` to verify scan accuracy)"
    rep = verify(work_dir, max_wer=max_wer, write_report=False)
    out: list[str] = list(rep["integrity_errors"])
    if rep["sampled_wer"] is not None and rep["sampled_wer"] > max_wer:
        out.append(
            f"sampled blind WER {rep['sampled_wer'] * 100:.2f}% ({rep['total_errors']}/{rep['total_words']} words) "
            f"exceeds threshold {max_wer * 100:.2f}%: fix misread pages and re-run spotcheck"
        )
    for sw in rep["optical_swaps"]:
        out.append(
            f"{sw['id']} ({sw['page']}): f/long-s optical swap — page file has {sw['page_file']!r}, "
            f"blind scan reader read {sw['blind_read']!r}"
        )
    if rep["passed"]:
        info = f"PASSED ({rep['sampled_wer'] * 100:.2f}% WER across {rep['total_words']} blind words, 0 optical swaps)"
    else:
        info = f"FAILED ({len(out)} finding(s))"
    return out, info


@app.command("sample")
def sample_cmd(
    work_dir: Annotated[Path, typer.Argument(help="Work directory containing page files")],
    count: Annotated[int, typer.Option(help="Number of stratified passages to sample")] = DEFAULT_COUNT,
    words: Annotated[int, typer.Option(help="Unseen words to read after the 2-word locator")] = DEFAULT_WORDS,
    pages_dir: Annotated[Path | None, typer.Option(help="Page files directory (default: auto-detect)")] = None,
    images: Annotated[Path | None, typer.Option(help="Page images directory (default: auto-detect)")] = None,
    out: Annotated[Path | None, typer.Option(help="Output directory (default: <work>/spotcheck)")] = None,
) -> None:
    """Create a hash-seeded blind spot-check sample (manifest.json + tasks.jsonl)."""
    manifest = sample(work_dir, count=count, words_per_sample=words, pages_dir=pages_dir, images_dir=images, out_dir=out)
    dest = out or (work_dir / "spotcheck")
    traps = sum(1 for t in manifest["tasks"] if t["kind"] == "optical-trap")
    print(
        f"sampled {manifest['count']} passage(s) ({traps} optical-trap) from {manifest['pages_dir']} "
        f"(pages_sha256={manifest['pages_sha256'][:12]}) -> {dest / 'tasks.jsonl'}"
    )


@app.command("grade")
def grade_cmd(
    work_dir: Annotated[Path, typer.Argument(help="Work directory containing spotcheck/")],
    max_wer: Annotated[float, typer.Option(help="Maximum allowed blind WER (default: 0.02 = 2%)")] = DEFAULT_MAX_WER,
    out: Annotated[Path | None, typer.Option(help="Spotcheck directory (default: <work>/spotcheck)")] = None,
    as_json: Annotated[bool, typer.Option("--json", help="Print JSON report")] = False,
) -> None:
    """Grade blind readings against the sealed sample and write spotcheck/report.json."""
    rep = verify(work_dir, max_wer=max_wer, out_dir=out, write_report=True)
    if as_json:
        print(json.dumps(rep, ensure_ascii=False, indent=2))
    else:
        wer_s = f"{rep['sampled_wer'] * 100:.2f}%" if rep["sampled_wer"] is not None else "n/a"
        print(
            f"{'PASSED' if rep['passed'] else 'FAILED'}: blind WER {wer_s} "
            f"({rep['total_errors']}/{rep['total_words']} words, max {max_wer * 100:.2f}%), "
            f"{len(rep['optical_swaps'])} optical swap(s), {len(rep['integrity_errors'])} integrity error(s)"
        )
        for e in rep["integrity_errors"]:
            print(f"  INTEGRITY: {e}")
        for sw in rep["optical_swaps"]:
            print(f"  OPTICAL SWAP {sw['id']} ({sw['page']}): page={sw['page_file']!r} vs blind={sw['blind_read']!r}")
        for s in rep["samples"]:
            if s["errors"]:
                print(f"  MISMATCH {s['id']} ({s['page']}): {s['errors']}/{s['words']} words ({s['wer'] * 100:.1f}%)")
    if not rep["passed"]:
        raise typer.Exit(1)


if __name__ == "__main__":
    app()
