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
   Verifies anti-gaming invariants (each sampled passage unchanged, ``image_sha256``
   match, completeness, no copy-pasted readings), scores content WER strictly
   on the unseen continuation after the 2-word locator, flags any ``f``/``s``
   optical swaps, and writes ``spotcheck/report.json``.

``exscriptor.preflight`` runs ``verify()`` automatically whenever
``<work>/spotcheck/`` exists (or ``--require-spot-check`` / ``work.json``
``"spot_check": true`` is set).
"""
from __future__ import annotations

import difflib
import functools
import hashlib
import itertools
import json
import random
import re
import unicodedata
from collections import Counter
from pathlib import Path
from typing import Annotated

import typer

from exscriptor import alignment, house, second_witness

DEFAULT_COUNT = 24
DEFAULT_WORDS = 42
DEFAULT_PAIRS = 12  # translation block pairs
MIN_SAMPLE_WORDS = 1000  # or the whole text, if shorter
DEFAULT_MAX_WER = 0.005  # also the loosest: work.json and --max-wer only tighten it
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
# A heading, or a summary line set whole in italic: readers skip both.
HEADING_LINE = re.compile(r"^\s*(?:#+.*|\*\*[^*\n]+\*\*|\*[^*\n]+\*[.\s]*)\s*$")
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
    t = t.lower().replace("v", "u").replace("j", "i").replace("ς", "σ")
    return re.findall(r"[a-zα-ω]+", t)  # Greek too: accents are folded like any other mark


@functools.cache
def _spelling_rows() -> list:
    return house.read_map(house.default_map())


def canon(text: str) -> list[str]:
    """What a reading and the page are compared on: fold_tokens, after removing every difference
    that is not a misreading. The reader is told to read the print; the page file holds the
    edition (``diffinitio`` for ``definitio``, ``&`` for ``et``, a word broken at a line end)."""
    t = strip_notes(COMMENT_RE.sub(" ", text))
    for k, v in LIGATURES.items():
        t = t.replace(k, v)
    t = re.sub(r"(?<=[^\W\d_])[-¬]\s*(?=[a-zα-ωἀ-ῼ])", "", t)  # line-end hyphen the reader kept
    t = re.sub(r"&\s*c(?![^\W\d_])", " etc ", t).replace("&", " et ")
    out: list[str] = []
    for tok in fold_tokens(house.apply_spelling(t, _spelling_rows())[0]):
        if tok in ("cetera", "caetera") and out[-1:] == ["et"]:
            out[-1] = "etc"
        else:
            out.append(tok)
    return out


def _find(hay: list[str], needle: list[str]) -> list[int]:
    n = len(needle)
    return [i for i in range(len(hay) - n + 1) if hay[i:i + n] == needle] if n else []


def word_count(text: str) -> int:
    """Words in any script: fold_tokens keeps Latin and Greek, so a Hebrew block counts as empty there."""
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
    # A spaced « : » or a « § » is not a word the reader counts.
    return [w for w in body.split() if re.search(r"[^\W_]", w)]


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


def _print_text(work_dir: Path, page: Path) -> str:
    """The page as printed: its diplomatic file when the sample is drawn from a derived one."""
    try:
        cfg = json.loads((work_dir / "work.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        cfg = {}
    printed = work_dir / ((cfg.get("page_files") or {}).get("dir") or "diplomatic") / page.name
    return (printed if printed.is_file() else page).read_text(encoding="utf-8")


def _holds_passage(page: Path, task: dict) -> bool:
    """The page still has the sampled words, whatever else on it changed. Looked for in the body
    as sampled and in the whole page, so a change to what the sampler skips does not count."""
    text = page.read_text(encoding="utf-8")
    want = canon(f"{task['locator']} {task['expected']}")
    return any(_find(canon(t), want) for t in (" ".join(clean_body_words(text)), text))


def _next_id(tasks: list[dict]) -> int:
    return max((int(t["id"].rsplit("-", 1)[1]) for t in tasks), default=0) + 1


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def _band_for_position(index: int, total: int) -> str:
    frac = index / max(total, 1)
    if frac < 0.25:
        return "top"
    if frac < 0.50:
        return "upper-middle"
    if frac < 0.75:
        return "lower-middle"
    return "bottom"


def _unique_start(words: list[str], start: int, length: int, print_text: str | None = None, ok=None) -> int:
    """The start nearest ``start`` whose passage a reader can find on the leaf.

    ``print_text`` is the whole page as printed. The two-word locator must occur exactly once on
    it, notes, headings and dropped layers included (« potest dici » printed three times: the
    reader read another one and was graded 17 errors in 18 words, Correctorium p. 132), with no
    hyphen in it; and the passage must run unbroken there, not across a heading or a layer the
    edition dropped. Where no start meets the last condition (abbreviations the edition
    expands), uniqueness alone decides.
    ponytail: a trap passage may slide a few words; the trap word usually stays in the window."""
    text = COMMENT_RE.sub(" ", print_text if print_text is not None else " ".join(words))
    everything = fold_tokens(text.replace("^[", " ["))  # notes included: the reader sees them
    body = fold_tokens(text)
    last = max(0, len(words) - (LOCATOR_WORDS + length))
    fallback = None
    for s in sorted(range(last + 1), key=lambda s: (s == 0, abs(s - start))):  # word 0 may be a fragment
        locator = words[s:s + LOCATOR_WORDS]
        loc = fold_tokens(" ".join(locator))
        if ok and not ok(s):
            continue
        if len(loc) < LOCATOR_WORDS or any("-" in w for w in locator) or len(_find(everything, loc)) != 1:
            continue
        at = _find(body, loc)
        if not at:
            continue
        window = fold_tokens(" ".join(words[s:s + LOCATOR_WORDS + length]))
        tail = window[-2:]
        if any(body[at[0] + len(window) - 2 + d:][:len(tail)] == tail for d in (0, -1, 1)):
            return s
        fallback = s if fallback is None else fallback
    return start if fallback is None else fallback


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


def _countable(words: list[str]) -> int:
    """Words a passage can hold: all but the two that only ever locate one."""
    return max(0, len(words) - LOCATOR_WORDS)


def _runs(indexes: list[int]) -> list[list[int]]:
    out: list[list[int]] = []
    for i in indexes:
        if out and i == out[-1][-1] + 1:
            out[-1].append(i)
        else:
            out.append([i])
    return out


def sample(
    work_dir: Path,
    *,
    count: int = DEFAULT_COUNT,
    words_per_sample: int = DEFAULT_WORDS,
    pages_dir: Path | None = None,
    images_dir: Path | None = None,
    out_dir: Path | None = None,
) -> dict:
    """Create a hash-seeded stratified blind spot-check sample for ``work_dir``.

    It reads at least ``MIN_SAMPLE_WORDS`` words, or the whole text if that is shorter; an
    existing smaller sample is topped up. Run again after an edit, it keeps every task whose passage still stands, with its reading, so
    repair and sampling converge. A passage that changed is read again where it was AND replaced
    by a fresh one (a failure is not re-rolled away); pages added since get their share."""
    dest = out_dir or (work_dir / "spotcheck")
    old = _load(dest / "manifest.json")
    old_tasks = old.get("tasks") or []
    pdir = find_page_dir(work_dir, pages_dir or (Path(old["pages_dir"]) if old else None))
    if pdir is None:
        raise FileNotFoundError(f"no page files (*.md) found under {work_dir}")
    hashes, combined_sha = page_hashes(pdir)
    rng = random.Random(combined_sha)

    pages = [(pdir / f, clean_body_words((pdir / f).read_text(encoding="utf-8"))) for f in sorted(hashes)]
    readable = [(fp, words) for fp, words in pages if _countable(words)]
    if not readable:
        raise ValueError(f"no page in {pdir} has readable body words")
    floor = min(MIN_SAMPLE_WORDS, sum(_countable(words) for _, words in readable))
    eligible = [e for e in readable if len(e[1]) >= LOCATOR_WORDS + 8] or readable

    def draw(pool: list, n: int) -> list:
        step = len(pool) / n if n else 0
        return [rng.choice(pool[int(i * step):max(int(i * step) + 1, int((i + 1) * step))]) for i in range(n)]

    by_name = {fp.name: (fp, words) for fp, words in eligible}
    kept: list[dict] = []
    again: list[tuple] = []  # (page, words, wanted start) of a passage that changed
    for t in old_tasks:
        page = pdir / t["page"]
        if page.is_file() and _holds_passage(page, t):
            kept.append({**t, "page_sha256": hashes[t["page"]]})
        elif t["page"] in by_name:
            fp, words = by_name[t["page"]]
            at = _find([" ".join(fold_tokens(w)) for w in words], [" ".join(fold_tokens(w)) for w in t["locator"].split()])
            again.append((fp, words, at[0] if at else int(t.get("position", 0) * len(words))))

    # A page some run's batch reader never finished has a page file written by another reader:
    # it is always sampled, whatever the draw.
    # ponytail: three passages are about a tenth of a page, enough to catch a bad reader, not a
    # single slip; the upgrade is a full second reading collated with exscriptor.collate.
    from exscriptor.page_gate import unfinished
    never_finished = unfinished(*sorted((work_dir / "runs").glob("*")))
    forced = [(fp, words) for fp, words in eligible
              if (m := re.search(r"(\d+)$", fp.stem)) and int(m[1]) in never_finished]

    if not old_tasks:
        n_samples = min(max(1, count), len(eligible))
        # Stratified selection across the whole work (beginning -> middle -> end)
        chosen = [(fp, words, None, "random") for fp, words in draw(eligible, n_samples)]
        chosen += [(fp, words, None, "other-reader") for fp, words in forced for _ in range(3)]
    else:
        n_samples = 0
        added = [e for e in eligible if e[0].name not in old.get("page_hashes", {})]
        share = max(1, round(len(old_tasks) * len(added) / len(eligible))) if added else 0
        sampled = {t["page"] for t in old_tasks}
        unsampled = [e for e in eligible if e[0].name not in sampled] or eligible
        fresh = draw(added, min(share, len(added))) + draw(unsampled, min(len(again), len(unsampled)))
        fresh += draw(unsampled, min(max(0, count - len(kept) - len(again) - len(fresh)), len(unsampled)))
        chosen = [(fp, words, at, "re-read") for fp, words, at in again]
        chosen += [(fp, words, None, "random") for fp, words in fresh]
        chosen += [(fp, words, None, "other-reader") for fp, words in forced if fp.name not in sampled for _ in range(3)]

    # Reserve up to 25% of the first sample's slots for optical-trap passages when present
    max_traps = max(1, n_samples // 4) if n_samples else 0
    trap_slots = 0
    manifest_tasks: list[dict] = kept
    ids = itertools.count(_next_id(old_tasks))
    taken: dict[str, set[int]] = {}  # word indexes already sampled, by page: passages never overlap
    words_of = {fp.name: words for fp, words in readable}
    for t in kept:
        folded = [" ".join(fold_tokens(w)) for w in words_of.get(t["page"], [])]
        passage = [" ".join(fold_tokens(w)) for w in t["expected"].split()]
        for at in _find(folded, passage)[:1]:
            taken.setdefault(t["page"], set()).update(range(at, at + len(passage)))

    def add(fp: Path, words: list[str], wanted: int | None, kind: str) -> None:
        nonlocal trap_slots
        used = taken.setdefault(fp.name, set())
        free = [i for i in range(LOCATOR_WORDS, len(words)) if i not in used]
        if not free:
            return
        trap_word = None
        if kind == "random" and trap_slots < max_traps:
            if hit := _find_optical_trap(words, words_per_sample, rng):
                wanted, trap_word = hit
                kind = "optical-trap"
                trap_slots += 1
        runs = _runs(free)
        if wanted is None:
            run = rng.choices(runs, [len(r) for r in runs])[0]
        else:
            run = min(runs, key=lambda r: 0 if r[0] <= wanted + LOCATOR_WORDS <= r[-1]
                      else min(abs(r[0] - wanted), abs(r[-1] - wanted)))
        length = min(words_per_sample, len(run))
        low, high = run[0] - LOCATOR_WORDS, run[-1] + 1 - length - LOCATOR_WORDS
        start = rng.randint(low, high) if wanted is None else max(low, min(wanted, high))
        free_set = set(free)
        start = _unique_start(words, start, length, _print_text(work_dir, fp),
                              ok=lambda s: free_set.issuperset(range(s + LOCATOR_WORDS, s + LOCATOR_WORDS + length)))
        locator, expected = _extract_passage(words, start, length)
        used.update(range(start + LOCATOR_WORDS, start + LOCATOR_WORDS + length))
        img = find_page_image(work_dir, fp.stem, images_dir)
        img_rel = str(img.relative_to(work_dir)) if img and img.is_relative_to(work_dir) else (str(img) if img else None)
        manifest_tasks.append({
            "id": f"sc-{next(ids):03d}",
            "page": fp.name,
            "page_sha256": hashes[fp.name],
            "image": img_rel,
            "image_sha256": sha256_file(img) if img else None,
            "kind": kind,
            "band": _band_for_position(start, len(words)),
            "position": round(start / max(len(words), 1), 3),
            "locator": locator,
            "expected": expected,
            **({"trap_word": trap_word} if trap_word else {}),
        })

    for fp, words, wanted, kind in chosen:
        add(fp, words, wanted, kind)
    while sum(len(t["expected"].split()) for t in manifest_tasks) < floor:
        on_page = Counter(t["page"] for t in manifest_tasks)
        unread = [(fp, words) for fp, words in readable if len(taken.get(fp.name, ())) < _countable(words)]
        if not unread:
            break
        least = min(on_page[fp.name] for fp, _ in unread)
        add(*rng.choice([e for e in unread if on_page[e[0].name] == least]), None, "random")

    blind_tasks = []
    for t in manifest_tasks:
        n, where = len(t["expected"].split()), t["image"] or t["page"]
        column, half = {"top": ("left", "upper"), "upper-middle": ("left", "lower"),
                        "lower-middle": ("right", "upper"), "bottom": ("right", "lower")}[t["band"]]
        blind_tasks.append({
            **{k: t[k] for k in ("id", "page", "image", "image_sha256", "kind", "band", "locator")},
            "words_to_read": n,
            "instruction": (
                f"Open image {where} and find {t['locator']!r} (by reading order: the {t['band']} band "
                f"of a one-column page, the {half} part of the {column} column of a two-column one; if "
                f"it is not there, search the whole page). Transcribe the next {n} body words after it "
                "verbatim from the scan, joining words broken at a line end and skipping footnotes, "
                "marginalia and headings. A punctuation mark or dash standing alone is not a word; "
                "words read past the count cost nothing, stopping short does. Return JSON with keys: "
                "id, image_sha256, reading, reader, confidence."
            ),
        })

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
    """Word errors in ``hyp``, not counting words read past the end of the passage."""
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
    return min(prev)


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


def _settle(task: dict, exp: list[str], hyp: list[str], reader: str, reads: dict) -> tuple[list[str], list[dict]]:
    """The reading with every difference the print has overruled taken out, and a site (the shape
    ``exscriptor.shared crop`` takes) for each that still stands. A site is the page's words at the
    difference with one either side. It is settled only by blind reads of the image recorded by
    ``shared record-reads``: two readers other than this one give the page's words and none gives
    anything else. The words either side only place the site: an answer that takes in one more or
    leaves one out still gives the word asked for, as long as it stands beside a neighbour."""
    from exscriptor import preflight as pf
    passage = task["expected"].split()
    words = task["locator"].split() + passage
    ends = [len(canon(" ".join(passage[:k + 1]))) for k in range(len(passage))]

    def word_at(i: int) -> int:
        return LOCATOR_WORDS + next((k for k, end in enumerate(ends) if end > i), len(passage) - 1)

    def gives(answer: str, lo: int, hi: int) -> bool:
        spans = [words[lo:hi]] + ([words[lo:hi - 1], words[lo + 1:hi]] if hi - lo > 2 else [])
        got = canon(answer)
        return any(got[k:k + len(s)] == s for s in map(canon, map(" ".join, spans)) if s for k in range(len(got)))

    hyp, open_sites = list(hyp), []
    for tag, i1, i2, j1, j2 in reversed(difflib.SequenceMatcher(None, exp, hyp, autojunk=False).get_opcodes()):
        if tag == "equal" or i1 == len(exp):  # words read past the end are no error
            continue
        if i1 == i2:  # the reader has words the page lacks: the gap, between its two neighbours
            lo, hi = word_at(i1) - 1, word_at(i1) + 1
        else:
            lo, hi = word_at(i1) - 1, word_at(i2 - 1) + 2
        a, left, right = " ".join(words[lo:hi]), " ".join(words[:lo]), " ".join(words[hi:])
        unit = Path(task["page"]).stem
        sid = f"{task['id']}-{sha256_bytes(f'{unit} {left} [{a}] {right}'.encode())[:10]}"
        got = reads.get((unit, sid, pf._plain(a))) or []
        agrees = [pf.reads_as(w, a) or gives(w, lo, hi) for _, w in got]
        if all(agrees) and len({r for r, _ in got if r != reader}) >= 2:
            hyp[j1:j2] = exp[i1:i2]
        else:
            open_sites.append({"unit": unit, "id": sid, "a": a, "b": " ".join(hyp[j1:j2]), "kind": "misreading",
                               "context": f"{left} […] {right}"})
    return hyp, open_sites[::-1]


def verify(
    work_dir: Path,
    *,
    max_wer: float = DEFAULT_MAX_WER,
    out_dir: Path | None = None,
    write_report: bool = False,
    columns: int = 1,
) -> dict:
    """Verify blind spot-check integrity and empirical accuracy against current page files."""
    max_wer = min(max_wer, DEFAULT_MAX_WER)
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
        cur_hashes, _ = page_hashes(pdir)
        changed = [
            f"{t['id']} ({t['page']})" for t in manifest.get("tasks") or []
            if t["page"] not in cur_hashes
            or (cur_hashes[t["page"]] != t.get("page_sha256") and not _holds_passage(pdir / t["page"], t))
        ]
        added = sorted(set(cur_hashes) - set(manifest.get("page_hashes") or cur_hashes))
        if changed or added:
            integrity_errors.append(
                "stale spotcheck: " + "; ".join(filter(None, [
                    f"sampled passage(s) changed: {', '.join(changed[:6])}" if changed else "",
                    f"{len(added)} page file(s) added ({', '.join(added[:6])})" if added else "",
                ])) + "; re-run `spotcheck sample` (other readings are kept) and read the new tasks"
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

    sampled = sum(len(t["expected"].split()) for t in manifest.get("tasks") or [])
    if pdir.is_dir():
        floor = min(MIN_SAMPLE_WORDS, sum(_countable(clean_body_words(f.read_text(encoding="utf-8")))
                                          for f in pdir.glob("*.md")))
        if sampled < floor:
            integrity_errors.append(
                f"sample of {sampled} words is below {floor}: run `python3 -m exscriptor.spotcheck sample "
                f"{work_dir}` (readings are kept) and read the new tasks")

    from exscriptor import preflight as pf
    reads = pf.durable_blind_readings(work_dir, key=lambda r: (r["unit"], r["id"], pf._plain(r["edition"])))
    sites: list[dict] = []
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

        norm_key = " ".join(canon(reading))
        if norm_key and norm_key in seen_readings and norm_key != " ".join(canon(task["expected"])):
            integrity_errors.append(
                f"{tid} ({task['page']}): identical reading copy-pasted from {seen_readings[norm_key]}"
            )
        elif norm_key:
            seen_readings[norm_key] = tid

        loc_toks = canon(task["locator"])
        exp_toks = canon(task["expected"])
        hyp_toks = _strip_leading_locator(canon(reading), loc_toks)
        if _levenshtein(exp_toks, hyp_toks):
            hyp_toks, open_sites = _settle(task, exp_toks, hyp_toks, reader, reads)
            image = str((work_dir / task["image"]).resolve()) if task.get("image") else None
            key = Path(task["page"]).stem + ("-c1" if columns > 1 else "")
            sites += [s | {"key": key, "page": image} for s in open_sites]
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
        path = dest / "sites.jsonl"
        old = {s["id"]: s for s in (_load_tasks(path) if path.is_file() else [])}  # keeps `crop`'s fields
        path.write_text("".join(json.dumps(old.get(s["id"], {}) | s, ensure_ascii=False) + "\n" for s in sites),
                        encoding="utf-8")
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
    if not (dest / "manifest.json").is_file():
        out = [f"no independent reading of the original text: run `python3 -m exscriptor.spotcheck sample {work_dir}`, "
               "have a blind reader transcribe spotcheck/tasks.jsonl into readings.jsonl, then `spotcheck grade`. "
               "(A text from a digital source declares it in its source record and is collated instead: "
               "python3 -m exscriptor.second_witness <manifest> <second copy>)"]
    max_wer = rep["max_wer"]
    if rep["sampled_wer"] is not None and rep["sampled_wer"] > max_wer:
        out.append(
            f"sampled blind WER {rep['sampled_wer'] * 100:.2f}% ({rep['total_errors']}/{rep['total_words']} words) "
            f"exceeds threshold {max_wer * 100:.2f}%: run `python3 -m exscriptor.spotcheck grade {work_dir}`, then fix "
            "misread pages or settle the reader's slips on the image (spotcheck/sites.jsonl)"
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


def _brought(manifest: dict, source_language: str) -> list[tuple[bool, dict]]:
    """(is a translation, text) of every text a batch brings. Edit works bring none."""
    out: list[tuple[bool, dict]] = []

    def walk(node, original):
        if isinstance(node, list):
            for v in node:
                walk(v, original)
        elif isinstance(node, dict):
            if isinstance(node.get("content"), str) and node.get("language") and node["content"].strip():
                out.append((node["language"] != original and node.get("role") != "transcription", node))
            for v in node.values():
                walk(v, original)

    for w in manifest.get("works") or []:
        if w.get("import_mode") != "edit":
            walk(w, w.get("original_language") or source_language)
    return out


def _published_blocks(manifest: dict, target: str, source_language: str) -> set[str]:
    """Blocks of the translations into ``target`` that are their translator's published work: the source
    names a translator and the text is no contribution of ours. They are given as printed, mistakes included."""
    manifest = alignment.without_milestones(manifest)  # as _translation_pairs
    records = {s.get("source_key"): s for s in manifest.get("sources") or []}
    out: set[str] = set()
    for translated, t in _brought(manifest, source_language):
        record = records.get(t.get("source_key")) or {}
        if (translated and t["language"] == target and record.get("translator_name")
                and (t.get("rights_basis") or record.get("rights_basis")) not in (None, "own_contribution")):
            out.update(alignment.blocks(t["content"]))
    return out


def needs_scan_check(manifest: dict, source_language: str = "la") -> bool:
    """Does the batch bring an original-language text that no second-witness collation answers for?
    (A digital source's text answers to preflight's ``witness`` gate instead.)"""
    supplied = second_witness.supplied_keys(manifest)
    return any(not translated and not second_witness._from(t.get("source_key"), supplied)
               for translated, t in _brought(manifest, source_language))


def _translation_pairs(
    manifest: dict,
    *,
    target: str,
    source_language: str = "la",
    src_docs: list[dict] = (),
) -> tuple[list[dict], str]:
    """Extract all eligible (source, target) block pairs and a combined pairs_sha256."""
    # preflight hands in text without its Bekker or Stephanus marks, the commands text with them: one form for both
    manifest, src_docs = alignment.without_milestones(manifest), alignment.without_milestones(list(src_docs))
    raw_pairs = alignment.pairs_by_section(manifest, source_language, target, list(src_docs))
    eligible: list[dict] = []
    short: list[dict] = []
    hash_map: dict[str, str] = {}
    for sec_key in sorted(raw_pairs):
        src_text, tgt_text = raw_pairs[sec_key]
        if not src_text or not tgt_text:
            continue
        sb, tb = alignment.blocks(src_text), alignment.blocks(tgt_text)
        if len(sb) != len(tb):
            continue
        for idx, (s_blk, t_blk) in enumerate(zip(sb, tb), 1):
            p_sha = sha256_bytes(alignment.unnumbered(f"{sec_key}\0{idx}\0{s_blk}\0{t_blk}").encode("utf-8"))
            hash_map[f"{sec_key}#{idx}"] = p_sha
            s_toks = fold_tokens(s_blk)
            s_words = word_count(s_blk)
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
            (short if s_words < 12 else eligible).append({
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
    return eligible or short, combined_sha  # a text of only short blocks is still checked


def _same_pair(task: dict, eligible: list[dict]) -> dict | None:
    """The current pair still reading as ``task`` sampled it, wherever its block now sits."""
    for p in eligible:
        if p["section_key"] != task["section_key"]:
            continue
        key = f"{task['section_key']}\0{task['block_index']}\0{p['source']}\0{p['target']}"
        # the second form is a hash taken while footnote numbers were part of it
        if task["pair_sha256"] in (sha256_bytes(alignment.unnumbered(key).encode("utf-8")),
                                   sha256_bytes(key.encode("utf-8"))):
            return p
    return None


def sample_translation(
    manifest_path: Path,
    *,
    target: str = "en",
    source_language: str = "la",
    sources: list[Path] = (),
    count: int = DEFAULT_PAIRS,
    out_dir: Path | None = None,
) -> dict:
    """Create a hash-seeded stratified semantic spot-check sample for a translated manifest.

    Run again, it keeps every pair still reading as sampled, with its review. A pair that changed
    (a repaired defect) is reviewed again AND a fresh pair drawn; new sections get their share."""
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    src_docs = [json.loads(Path(p).read_text(encoding="utf-8")) for p in sources]
    eligible, combined_sha = _translation_pairs(
        manifest, target=target, source_language=source_language, src_docs=src_docs
    )
    if not eligible:
        raise ValueError(f"no eligible aligned ({source_language} -> {target}) block pairs found in {manifest_path}")

    if out_dir is None:
        p = manifest_path.resolve().parent
        while p.name in ("manifests", "superseded") or p.parent.name == "manifests":
            p = p.parent
        dest = p / "spotcheck"
    else:
        dest = out_dir
    old = _load(dest / f"translation-{target}.manifest.json")
    old_tasks = old.get("tasks") or []

    rng = random.Random(combined_sha)
    kept: list[dict] = []
    again: list[dict] = []
    for t in old_tasks:
        pair = _same_pair(t, eligible)
        if pair is not None:
            kept.append(pair | {"old": t})
        else:
            again += [p for p in eligible
                      if (p["section_key"], p["block_index"]) == (t["section_key"], t["block_index"])]
    taken = {p["pair_sha256"] for p in kept + again}
    pool = [p for p in eligible if p["pair_sha256"] not in taken]
    if old_tasks:
        added = [p for p in pool if p["section_key"] not in old.get("sections", {p["section_key"]})]
        n_samples = (len(old_tasks) - len(kept)
                     + (max(1, round(len(old_tasks) * len(added) / len(eligible))) if added else 0))
        n_samples = max(n_samples, count - len(kept) - len(again))
    else:
        n_samples = max(1, count)
    n_samples = min(n_samples, len(pool))
    max_high_risk = max(1, (n_samples * 2) // 5)
    high_risk_used = 0
    fresh: list[dict] = []
    step = len(pool) / n_samples if n_samples else 0
    for i in range(n_samples):
        lo = int(i * step)
        hi = max(lo + 1, int((i + 1) * step))
        stratum = pool[lo:hi]
        risky = [p for p in stratum if p["kind"] != "random"]
        if risky and high_risk_used < max_high_risk:
            fresh.append(rng.choice(risky))
            high_risk_used += 1
        else:
            fresh.append(rng.choice(stratum))

    next_id = _next_id(old_tasks)
    chosen = kept + [p | {"id": f"tr-{target}-{i:03d}"} for i, p in enumerate(again + fresh, next_id)]
    blind_tasks: list[dict] = []
    manifest_tasks: list[dict] = []
    for pair in chosen:
        if "old" in pair:  # the review is bound to the id, hash and block number it was given
            pair = pair | {k: pair["old"][k] for k in ("id", "pair_sha256", "block_index")}
        tid = pair["id"]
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

    dest.mkdir(parents=True, exist_ok=True)
    record = {
        "version": 1,
        "mode": "translation",
        "source_language": source_language,
        "target": target,
        "manifest": manifest_path.name,
        "pairs_sha256": combined_sha,
        "count": len(manifest_tasks),
        "sections": sorted({p["section_key"] for p in eligible}),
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
    """Verify semantic translation spot-check integrity and critic verdicts.

    A defect counts, except the mistake of a published translation's own translator: its review row
    carries ``"as_printed": "<edition and page where the print reads so>"``."""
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
    published: set[str] = set()  # ids of sampled pairs from a published translation
    if manifest is not None:
        eligible, _ = _translation_pairs(
            manifest, target=target, source_language=rec.get("source_language", source_language), src_docs=src_docs
        )
        pairs = {t["id"]: _same_pair(t, eligible) for t in rec.get("tasks") or []}
        changed = [tid for tid, pair in pairs.items() if pair is None]
        theirs = _published_blocks(manifest, target, rec.get("source_language", source_language))
        published = {tid for tid, pair in pairs.items() if pair and pair["target"] in theirs}
        sections = {p["section_key"] for p in eligible}
        added = sorted(sections - set(rec.get("sections", sections)))
        if changed or added:
            integrity_errors.append(
                f"stale translation spotcheck ({target}): "
                + "; ".join(filter(None, [
                    f"sampled pair(s) changed: {', '.join(changed[:6])}" if changed else "",
                    f"{len(added)} section(s) added ({', '.join(added[:6])})" if added else "",
                ]))
                + f"; re-run `spotcheck sample-translation --target {target}` (other reviews are kept)"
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
            printed = str(row.get("as_printed") or "").strip()
            if tid in published and re.search(r"\d", printed):
                entry["as_printed"] = printed
            else:
                if tid in published:
                    entry["defect_summary"] += (
                        ' (a published translation: look at its print. If our copy departs from it, fix the copy; if the '
                        'print reads so, it stands: add "as_printed": "<edition, page>" to the review)')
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
    command: str = "python3 -m exscriptor.spotcheck sample-translation <manifest>",
    max_defect_rate: float = DEFAULT_MAX_DEFECT_RATE,
) -> tuple[list[str], dict[str, str]]:
    """Return ``(findings, {lang: summary})`` for every translation a manifest brings."""
    source_language = next((w["original_language"] for w in manifest.get("works") or []
                            if w.get("original_language")), source_language)
    targets = sorted({t["language"] for translated, t in _brought(manifest, source_language) if translated})
    if not targets:
        return [], {}
    if source_language != "la":
        command += f" --source-language {source_language}"
    dest = work_dir / "spotcheck"
    findings: list[str] = []
    info: dict[str, str] = {}
    for lang in targets:
        rep = verify_translation(
            work_dir, target=lang, manifest=manifest, src_docs=src_docs,
            source_language=source_language, max_defect_rate=max_defect_rate, write_report=False,
        )
        if not (dest / f"translation-{lang}.manifest.json").is_file():
            rep["integrity_errors"] = [f"translation not checked: run `{command} --target {lang}`, have an independent "
                                       "critic review the tasks, then `spotcheck grade-translation`"]
        findings.extend(f"[{lang}] {e}" for e in rep["integrity_errors"])
        for d in rep["defects"]:
            findings.append(
                f"[{lang}] {d['id']} ({d['section_key']}#{d['block_index']}): semantic translation defect — "
                f"{d.get('defect_summary') or d.get('note')}"
            )
        if rep["passed"]:
            stand = sum("as_printed" in r for r in rep["reviews"])
            info[lang] = f"PASSED (0/{rep['count']} defects" + (f", {stand} the translator's own, as printed)" if stand else ")")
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


def crops(work_dir: Path, ids: list[str] = (), columns: int = 2, out_dir: Path | None = None) -> list[Path]:
    """The part of each task's page its ``band`` names, so a reader is not sent the whole leaf: the
    column (of a two-column print) as an upper and a lower image, overlapping. A task named in ``ids``
    (its passage was not in the band's column) gets every column. Task metadata only: blind."""
    from PIL import Image
    dest = out_dir or work_dir / "spotcheck" / "crops"
    dest.mkdir(parents=True, exist_ok=True)
    tasks = _load_tasks(work_dir / "spotcheck" / "tasks.jsonl")
    out = []
    for t in tasks:
        if (ids and t["id"] not in ids) or not t.get("image"):
            continue
        im = Image.open(work_dir / t["image"])
        w, h = im.size
        own = 0 if columns < 2 or t["band"] in ("top", "upper-middle") else columns - 1
        for c in range(columns) if ids else [own]:
            box = (max(int(w * (c / columns - .06)), 0), min(int(w * ((c + 1) / columns + .06)), w))
            for half, (top, bottom) in (("U", (.04, .55)), ("D", (.45, .98))):
                path = dest / f"{t['id']}-{c + 1}{half}.jpg"
                im.crop((box[0], int(h * top), box[1], int(h * bottom))).save(path, quality=88)
                out.append(path)
    return out


def _load_tasks(path: Path) -> list[dict]:
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


@app.command("crops")
def crops_cmd(
    work_dir: Annotated[Path, typer.Argument(help="Work directory containing spotcheck/")],
    ids: Annotated[list[str] | None, typer.Argument(help="Only these tasks, every column of each")] = None,
    columns: Annotated[int, typer.Option(help="Text columns of the print")] = 2,
) -> None:
    """Cut each spot-check task's part of the page into spotcheck/crops/<id>-<column><U|D>.jpg."""
    print(f"{len(crops(work_dir, ids or [], columns))} crops in {work_dir / 'spotcheck' / 'crops'}")


@app.command("grade")
def grade_cmd(
    work_dir: Annotated[Path, typer.Argument(help="Work directory containing spotcheck/")],
    max_wer: Annotated[float, typer.Option(help="Maximum allowed blind WER (0.005 = 0.5%; only a lower one counts)")] = DEFAULT_MAX_WER,
    columns: Annotated[int, typer.Option(help="Text columns of the print (for sites.jsonl, as `shared ocr`)")] = 1,
    out: Annotated[Path | None, typer.Option(help="Spotcheck directory (default: <work>/spotcheck)")] = None,
    as_json: Annotated[bool, typer.Option("--json", help="Print JSON report")] = False,
) -> None:
    """Grade blind readings against the sealed sample and write spotcheck/report.json."""
    rep = verify(work_dir, max_wer=max_wer, out_dir=out, write_report=True, columns=columns)
    if as_json:
        print(json.dumps(rep, ensure_ascii=False, indent=2))
    else:
        wer_s = f"{rep['sampled_wer'] * 100:.2f}%" if rep["sampled_wer"] is not None else "n/a"
        print(
            f"{'PASSED' if rep['passed'] else 'FAILED'}: blind WER {wer_s} "
            f"({rep['total_errors']}/{rep['total_words']} words, max {rep['max_wer'] * 100:.2f}%), "
            f"{len(rep['optical_swaps'])} optical swap(s), {len(rep['integrity_errors'])} integrity error(s)"
        )
        for e in rep["integrity_errors"]:
            print(f"  INTEGRITY: {e}")
        for sw in rep["optical_swaps"]:
            print(f"  OPTICAL SWAP {sw['id']} ({sw['page']}): page={sw['page_file']!r} vs blind={sw['blind_read']!r}")
        for s in rep["samples"]:
            if s["errors"]:
                print(f"  MISMATCH {s['id']} ({s['page']}): {s['errors']}/{s['words']} words ({s['wer'] * 100:.1f}%)")
        if not rep["passed"] and any(s["errors"] for s in rep["samples"]):
            print(f"  Where the page is wrong, fix it and run `sample` again. Where the reader is, settle the site "
                  f"in {(out or work_dir / 'spotcheck') / 'sites.jsonl'} on the image: shared crop, "
                  "packets --blind, two readers, record-reads; then grade again.")
    if not rep["passed"]:
        raise typer.Exit(1)


@app.command("sample-translation")
def sample_translation_cmd(
    manifest: Annotated[Path, typer.Argument(help="Manifest JSON containing translated sections")],
    target: Annotated[str, typer.Option(help="Target language code (e.g. en, es)")] = "en",
    source_language: Annotated[str, typer.Option(help="Source language code")] = "la",
    source: Annotated[list[Path] | None, typer.Option("--source", help="Live source snapshot (translate-only)")] = None,
    count: Annotated[int, typer.Option(help="Number of stratified block pairs to sample")] = DEFAULT_PAIRS,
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
