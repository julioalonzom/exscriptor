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
from collections import Counter
from pathlib import Path
from typing import Annotated

import typer

from exscriptor import alignment

DEFAULT_COUNT = 12
DEFAULT_WORDS = 18
DEFAULT_MAX_WER = 0.02
DEFAULT_MAX_DEFECT_RATE = 0.0
LOCATOR_WORDS = 2
MIN_CRITIC_NOTE_WORDS = 6

OPTICAL_TRAP_WORDS = frozenset({
    "fit", "sit", "fine", "sine", "funt", "sunt", "fui", "sui",
    "fuis", "suis", "finis", "sinis", "fines", "sines",
})
NEGATION_WORDS = frozenset({
    "non", "nullus", "nulla", "nullum", "neque", "nec", "minime",
    "nunquam", "numquam", "nihil", "nemo", "nequaquam",
})
SCHOLASTIC_TERMS = frozenset({
    "potentia", "actus", "essentia", "esse", "gratia", "efficax",
    "sufficiens", "substantia", "accidens", "formalis", "materialis",
    "obiectum", "objectum", "habitus", "voluntas", "intellectus",
    "natura", "persona", "suppositum", "causa", "finis", "virtus",
    "peccatum", "meritum",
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


def word_count(text: str) -> int:
    """Words in any script: fold_tokens keeps only a-z, so a Greek block counts as empty."""
    t = strip_notes(COMMENT_RE.sub(" ", text))
    return max(len(fold_tokens(text)), len(re.findall(r"[^\W\d_]+", t)))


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
    # A tight setting (``tempus,aut``, ``nobis:ergo``) is one whitespace token but two words to a
    # reader: count words as a reader sees them, so ``words_to_read`` is the number he reads
    # (Cajetan logic, Lyons 1579: 5 of 6 spot-check "errors" were this window shift).
    body = re.sub(r"(?<=[^\W\d_])([,;:.)])(?=[^\W\d_(])", r"\1 ", body)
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


def _unique_start(words: list[str], start: int, length: int) -> int:
    """The start nearest ``start`` whose two-word locator occurs once on the page. A reader sent
    to « potest dici », printed three times on the leaf, read another occurrence correctly and
    was graded 17 errors in 18 words (Correctorium p. 132, 2026-12-11).
    ponytail: a trap passage may slide a few words; the trap word usually stays in the window."""
    folded = [" ".join(fold_tokens(w)) for w in words]
    grams = Counter(zip(folded, folded[1:]))
    last = max(0, len(words) - (LOCATOR_WORDS + length))
    for s in sorted(range(last + 1), key=lambda s: abs(s - start)):
        if grams[(folded[s], folded[s + 1])] == 1:
            return s
    return start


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

    # A page some run's batch reader never finished has a page file written by another reader:
    # it is always sampled, whatever the draw.
    # ponytail: three passages are about a tenth of a page, enough to catch a bad reader, not a
    # single slip; the upgrade is a full second reading collated with exscriptor.collate.
    from exscriptor.page_gate import unfinished
    never_finished = unfinished(*sorted((work_dir / "runs").glob("*")))
    for fp, words in eligible:
        m = re.search(r"(\d+)$", fp.stem)
        if m and int(m[1]) in never_finished:
            chosen += [(fp, words)] * 3
    n_stratified = n_samples

    # Reserve up to 25% of slots for optical-trap passages when present
    max_traps = max(1, n_samples // 4)
    trap_slots = 0
    manifest_tasks: list[dict] = []
    blind_tasks: list[dict] = []
    for idx, (fp, words) in enumerate(chosen, 1):
        tid = f"sc-{idx:03d}"
        other = idx > n_stratified
        trap_hit = _find_optical_trap(words, words_per_sample, rng) if trap_slots < max_traps and not other else None
        if trap_hit is not None:
            start, trap_word = trap_hit
            kind = "optical-trap"
            trap_slots += 1
        else:
            max_start = max(0, len(words) - (LOCATOR_WORDS + words_per_sample))
            start = rng.randint(0, max_start)
            trap_word = None
            kind = "other-reader" if other else "random"
        start = _unique_start(words, start, words_per_sample)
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


def _translation_pairs(
    manifest: dict,
    *,
    target: str,
    source_language: str = "la",
    src_docs: list[dict] = (),
) -> tuple[list[dict], str]:
    """Extract all eligible (source, target) block pairs and a combined pairs_sha256."""
    raw_pairs = alignment.pairs_by_section(manifest, source_language, target, list(src_docs))
    eligible: list[dict] = []
    hash_map: dict[str, str] = {}
    for sec_key in sorted(raw_pairs):
        src_text, tgt_text = raw_pairs[sec_key]
        if not src_text or not tgt_text:
            continue
        sb, tb = alignment.blocks(src_text), alignment.blocks(tgt_text)
        if len(sb) != len(tb):
            continue
        for idx, (s_blk, t_blk) in enumerate(zip(sb, tb), 1):
            p_sha = sha256_bytes(f"{sec_key}\0{idx}\0{s_blk}\0{t_blk}".encode("utf-8"))
            hash_map[f"{sec_key}#{idx}"] = p_sha
            s_toks = fold_tokens(s_blk)
            s_words = word_count(s_blk)
            if s_words < 12:
                continue
            s_set = set(s_toks)
            if s_words >= 80:
                risk = "long-block"
            elif s_set & NEGATION_WORDS and s_set & SCHOLASTIC_TERMS:
                risk = "negation-scholastic"
            elif s_set & NEGATION_WORDS:
                risk = "negation"
            elif s_set & SCHOLASTIC_TERMS:
                risk = "scholastic-term"
            else:
                risk = "random"
            eligible.append({
                "section_key": sec_key,
                "block_index": idx,
                "pair_sha256": p_sha,
                "kind": risk,
                "source_words": s_words,
                "target_words": word_count(t_blk),
                "source": s_blk,
                "target": t_blk,
            })
    combined_sha = sha256_bytes(json.dumps(hash_map, sort_keys=True).encode("utf-8"))
    return eligible, combined_sha


def sample_translation(
    manifest_path: Path,
    *,
    target: str = "en",
    source_language: str = "la",
    sources: list[Path] = (),
    count: int = DEFAULT_COUNT,
    out_dir: Path | None = None,
) -> dict:
    """Create a hash-seeded stratified semantic spot-check sample for a translated manifest."""
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    src_docs = [json.loads(Path(p).read_text(encoding="utf-8")) for p in sources]
    eligible, combined_sha = _translation_pairs(
        manifest, target=target, source_language=source_language, src_docs=src_docs
    )
    if not eligible:
        raise ValueError(f"no eligible aligned ({source_language} -> {target}) block pairs found in {manifest_path}")

    rng = random.Random(combined_sha)
    n_samples = min(max(1, count), len(eligible))
    max_high_risk = max(1, (n_samples * 2) // 5)
    high_risk_used = 0
    chosen: list[dict] = []
    step = len(eligible) / n_samples
    for i in range(n_samples):
        lo = int(i * step)
        hi = max(lo + 1, int((i + 1) * step))
        stratum = eligible[lo:hi]
        risky = [p for p in stratum if p["kind"] != "random"]
        if risky and high_risk_used < max_high_risk:
            chosen.append(rng.choice(risky))
            high_risk_used += 1
        else:
            chosen.append(rng.choice(stratum))

    blind_tasks: list[dict] = []
    manifest_tasks: list[dict] = []
    for idx, pair in enumerate(chosen, 1):
        tid = f"tr-{target}-{idx:03d}"
        blind_tasks.append({
            "id": tid,
            "section_key": pair["section_key"],
            "block_index": pair["block_index"],
            "pair_sha256": pair["pair_sha256"],
            "kind": pair["kind"],
            "source_words": pair["source_words"],
            "target_words": pair["target_words"],
            "source": pair["source"],
            "target": pair["target"],
            "instruction": (
                "Compare the source and translation carefully as an independent critic (not the translator). "
                "Verify: (1) negation_ok — no flipped or dropped negation; (2) completeness_ok — no omitted "
                "clause, premise, or compressed argument; (3) terminology_ok — scholastic technical terms "
                "rendered accurately. Return JSON with keys: id, pair_sha256, critic, verdict "
                "('faithful' or 'defect'), negation_ok, completeness_ok, terminology_ok, note (>=6 words "
                "citing specific content compared in this pair), and defect_summary (if verdict=='defect')."
            ),
        })
        manifest_tasks.append({
            "id": tid,
            "section_key": pair["section_key"],
            "block_index": pair["block_index"],
            "pair_sha256": pair["pair_sha256"],
            "kind": pair["kind"],
            "source_words": pair["source_words"],
            "target_words": pair["target_words"],
        })

    if out_dir is None:
        p = manifest_path.resolve().parent
        while p.name in ("manifests", "superseded") or p.parent.name == "manifests":
            p = p.parent
        dest = p / "spotcheck"
    else:
        dest = out_dir
    dest.mkdir(parents=True, exist_ok=True)
    record = {
        "version": 1,
        "mode": "translation",
        "source_language": source_language,
        "target": target,
        "manifest": manifest_path.name,
        "pairs_sha256": combined_sha,
        "count": len(manifest_tasks),
        "tasks": manifest_tasks,
    }
    (dest / f"translation-{target}.manifest.json").write_text(
        json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (dest / f"translation-{target}.tasks.jsonl").write_text(
        "".join(json.dumps(t, ensure_ascii=False) + "\n" for t in blind_tasks), encoding="utf-8"
    )
    return record


def verify_translation(
    work_dir: Path,
    *,
    target: str = "en",
    manifest: dict | None = None,
    src_docs: list[dict] = (),
    source_language: str = "la",
    max_defect_rate: float = DEFAULT_MAX_DEFECT_RATE,
    out_dir: Path | None = None,
    write_report: bool = False,
) -> dict:
    """Verify semantic translation spot-check integrity and critic verdicts."""
    dest = out_dir or (work_dir / "spotcheck")
    m_path = dest / f"translation-{target}.manifest.json"
    r_path = dest / f"translation-{target}.reviews.jsonl"
    integrity_errors: list[str] = []

    if not m_path.is_file():
        return {
            "passed": False,
            "target": target,
            "integrity_errors": [
                f"missing {m_path.name}: run `python3 -m exscriptor.spotcheck sample-translation <manifest> --target {target}`"
            ],
            "defect_count": 0,
            "defect_rate": None,
            "max_defect_rate": max_defect_rate,
            "defects": [],
            "reviews": [],
        }

    m_raw = m_path.read_bytes()
    rec = json.loads(m_raw.decode("utf-8"))
    if manifest is not None:
        _, cur_sha = _translation_pairs(
            manifest, target=target, source_language=rec.get("source_language", source_language), src_docs=src_docs
        )
        if cur_sha != rec.get("pairs_sha256"):
            integrity_errors.append(
                f"stale translation spotcheck ({target}): translated pairs changed since sampling; "
                f"re-run `spotcheck sample-translation --target {target}`"
            )

    if not r_path.is_file():
        integrity_errors.append(
            f"missing {r_path.name}: have an independent critic review {dest / f'translation-{target}.tasks.jsonl'}"
        )
        return {
            "passed": False,
            "target": target,
            "manifest_sha256": sha256_bytes(m_raw),
            "reviews_sha256": None,
            "pairs_sha256": rec.get("pairs_sha256"),
            "integrity_errors": integrity_errors,
            "defect_count": 0,
            "defect_rate": None,
            "max_defect_rate": max_defect_rate,
            "defects": [],
            "reviews": [],
        }

    r_raw = r_path.read_bytes()
    by_id: dict[str, dict] = {}
    for lineno, line in enumerate(r_raw.decode("utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            integrity_errors.append(f"{r_path.name} line {lineno}: invalid JSON ({exc})")
            continue
        rid = str(row.get("id") or "")
        if not rid:
            integrity_errors.append(f"{r_path.name} line {lineno}: missing id")
            continue
        if rid in by_id:
            integrity_errors.append(f"{r_path.name}: duplicate id {rid!r}")
            continue
        by_id[rid] = row

    seen_notes: dict[str, str] = {}
    defects: list[dict] = []
    review_rows: list[dict] = []
    tasks = rec.get("tasks") or []

    for task in tasks:
        tid = task["id"]
        loc = f"{task['section_key']}#{task['block_index']}"
        row = by_id.get(tid)
        if row is None:
            integrity_errors.append(f"{tid} ({loc}): missing critic review")
            continue
        if row.get("pair_sha256") != task["pair_sha256"]:
            integrity_errors.append(f"{tid} ({loc}): pair_sha256 mismatch (stale or unverified review)")
        critic = str(row.get("critic") or "").strip()
        if not critic:
            integrity_errors.append(f"{tid} ({loc}): missing critic identity")
        verdict = str(row.get("verdict") or "").strip()
        if verdict not in ("faithful", "defect"):
            integrity_errors.append(f"{tid} ({loc}): verdict {verdict!r} must be 'faithful' or 'defect'")
        checks = {k: row.get(k) for k in ("negation_ok", "completeness_ok", "terminology_ok")}
        for k, v in checks.items():
            if not isinstance(v, bool):
                integrity_errors.append(f"{tid} ({loc}): {k} must be a boolean")
        if verdict == "faithful" and any(v is False for v in checks.values()):
            failed_dims = [k for k, v in checks.items() if v is False]
            integrity_errors.append(
                f"{tid} ({loc}): verdict 'faithful' contradicts failed checks {failed_dims}"
            )
        note = str(row.get("note") or "").strip()
        if len(note.split()) < MIN_CRITIC_NOTE_WORDS:
            integrity_errors.append(f"{tid} ({loc}): critic note must be at least {MIN_CRITIC_NOTE_WORDS} words")
        norm_note = " ".join(note.lower().split())
        if norm_note and norm_note in seen_notes:
            integrity_errors.append(f"{tid} ({loc}): identical boilerplate note repeated from {seen_notes[norm_note]}")
        elif norm_note:
            seen_notes[norm_note] = tid

        entry = {
            "id": tid,
            "section_key": task["section_key"],
            "block_index": task["block_index"],
            "kind": task.get("kind", "random"),
            "verdict": verdict,
            **checks,
            "note": note,
        }
        if verdict == "defect":
            entry["defect_summary"] = str(row.get("defect_summary") or note)
            defects.append(entry)
        review_rows.append(entry)

    defect_rate = round(len(defects) / max(len(tasks), 1), 5) if tasks else 1.0
    passed = (not integrity_errors) and (defect_rate <= max_defect_rate)
    report = {
        "passed": passed,
        "mode": "translation",
        "target": target,
        "manifest_sha256": sha256_bytes(m_raw),
        "reviews_sha256": sha256_bytes(r_raw),
        "pairs_sha256": rec.get("pairs_sha256"),
        "count": len(tasks),
        "defect_count": len(defects),
        "defect_rate": defect_rate,
        "max_defect_rate": max_defect_rate,
        "defects": defects,
        "integrity_errors": integrity_errors,
        "reviews": review_rows,
    }
    if write_report:
        (dest / f"translation-{target}.report.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    return report


def translation_findings_for_preflight(
    manifest: dict,
    work_dir: Path,
    src_docs: list[dict],
    *,
    source_language: str = "la",
    require: bool = False,
    max_defect_rate: float = DEFAULT_MAX_DEFECT_RATE,
) -> tuple[list[str], dict[str, str]]:
    """Return ``(findings, {lang: summary})`` for translated languages in a manifest."""
    targets = sorted({
        t["language"]
        for w in (manifest.get("works") or [])
        for s in (w.get("sections") or [])
        for t in (s.get("texts") or [])
        if t.get("language") and t["language"] != source_language and (t.get("content") or "").strip()
    })
    if not targets:
        return [], {}
    dest = work_dir / "spotcheck"
    findings: list[str] = []
    info: dict[str, str] = {}
    for lang in targets:
        has_sc = (dest / f"translation-{lang}.manifest.json").is_file() or (dest / f"translation-{lang}.reviews.jsonl").is_file()
        if not has_sc and not require:
            info[lang] = f"not run (run `python3 -m exscriptor.spotcheck sample-translation <manifest> --target {lang}`)"
            continue
        rep = verify_translation(
            work_dir, target=lang, manifest=manifest, src_docs=src_docs,
            source_language=source_language, max_defect_rate=max_defect_rate, write_report=False,
        )
        findings.extend(f"[{lang}] {e}" for e in rep["integrity_errors"])
        for d in rep["defects"]:
            findings.append(
                f"[{lang}] {d['id']} ({d['section_key']}#{d['block_index']}): semantic translation defect — "
                f"{d.get('defect_summary') or d.get('note')}"
            )
        if rep["passed"]:
            info[lang] = f"PASSED (0/{rep['count']} defects)"
        else:
            info[lang] = f"FAILED ({len(rep['defects'])} defect(s), {len(rep['integrity_errors'])} integrity error(s))"
    return findings, info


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


@app.command("sample-translation")
def sample_translation_cmd(
    manifest: Annotated[Path, typer.Argument(help="Manifest JSON containing translated sections")],
    target: Annotated[str, typer.Option(help="Target language code (e.g. en, es)")] = "en",
    source_language: Annotated[str, typer.Option(help="Source language code")] = "la",
    source: Annotated[list[Path] | None, typer.Option("--source", help="Live source snapshot (translate-only)")] = None,
    count: Annotated[int, typer.Option(help="Number of stratified block pairs to sample")] = DEFAULT_COUNT,
    out: Annotated[Path | None, typer.Option(help="Output directory (default: <work>/spotcheck)")] = None,
) -> None:
    """Create a hash-seeded semantic spot-check sample for a translation."""
    rec = sample_translation(
        manifest, target=target, source_language=source_language,
        sources=source or [], count=count, out_dir=out,
    )
    risky = sum(1 for t in rec["tasks"] if t["kind"] != "random")
    print(
        f"sampled {rec['count']} ({source_language}->{target}) block pair(s) ({risky} high-risk) "
        f"(pairs_sha256={rec['pairs_sha256'][:12]})"
    )


@app.command("grade-translation")
def grade_translation_cmd(
    work_dir: Annotated[Path, typer.Argument(help="Work directory containing spotcheck/")],
    target: Annotated[str, typer.Option(help="Target language code (e.g. en, es)")] = "en",
    manifest: Annotated[Path | None, typer.Option(help="Manifest JSON to verify pairs_sha256 freshness")] = None,
    source: Annotated[list[Path] | None, typer.Option("--source", help="Live source snapshot (translate-only)")] = None,
    source_language: Annotated[str, typer.Option(help="Source language code")] = "la",
    max_defect_rate: Annotated[float, typer.Option(help="Max allowed defect rate (default 0.0)")] = DEFAULT_MAX_DEFECT_RATE,
    out: Annotated[Path | None, typer.Option(help="Spotcheck directory (default: <work>/spotcheck)")] = None,
    as_json: Annotated[bool, typer.Option("--json", help="Print JSON report")] = False,
) -> None:
    """Grade independent semantic critic verdicts and write translation-<lang>.report.json."""
    m_doc = json.loads(manifest.read_text(encoding="utf-8")) if manifest else None
    src_docs = [json.loads(Path(p).read_text(encoding="utf-8")) for p in (source or [])]
    rep = verify_translation(
        work_dir, target=target, manifest=m_doc, src_docs=src_docs,
        source_language=source_language, max_defect_rate=max_defect_rate,
        out_dir=out, write_report=True,
    )
    if as_json:
        print(json.dumps(rep, ensure_ascii=False, indent=2))
    else:
        print(
            f"{'PASSED' if rep['passed'] else 'FAILED'} [{target}]: {rep['defect_count']}/{rep.get('count', 0)} defect(s), "
            f"{len(rep['integrity_errors'])} integrity error(s)"
        )
        for e in rep["integrity_errors"]:
            print(f"  INTEGRITY: {e}")
        for d in rep["defects"]:
            print(f"  DEFECT {d['id']} ({d['section_key']}#{d['block_index']}): {d.get('defect_summary')}")
    if not rep["passed"]:
        raise typer.Exit(1)


if __name__ == "__main__":
    app()
