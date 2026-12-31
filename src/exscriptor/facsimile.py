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
section (a misfiling). A section filed one leaf early (its first leaf carries
only the previous section's tail, the next leaf its opening) loses that first
row when the leaf is filed under the previous section too; one filed a leaf
late (its opening low on a leaf filed only under the previous section) gains
a row there. It writes ``<work>/qa-reports/facsimile-offset-audit.json``.
Then rebuild the manifest and rerun preflight.
"""
from __future__ import annotations

import bisect
from collections import Counter, defaultdict
import difflib
import json
import re
from pathlib import Path
import unicodedata

import typer
from typing_extensions import Annotated

from exscriptor import cache

PROBE = 60
# the print's margin rubric can sit in the section's text inside the leaf's first
# line, so the long probe crosses it and finds nothing; the short one still finds the leaf
PROBE_SHORT = 30


def _norm(text: str, limit: int | None = None) -> tuple[str, list[int]]:
    """Text without inline notes, emphasis or heading marks, whitespace runs as
    one space; with each kept character's index in the original."""
    out, idx, i, n = [], [], 0, len(text)
    target = (-1, -1)  # a link's « |target]] »: apparatus, the page file prints only the display
    while i < n:
        if limit is not None and len(out) >= limit:
            break
        if i == target[0]:
            i = target[1]
            continue
        if text.startswith("[[", i) and (close := text.find("]]", i + 2)) > 0 \
                and (bar := text.find("|", i + 2, close)) > 0:
            target, i = (bar, close + 2), i + 2
            continue
        if text[i] == "^" and i + 1 < n and text[i + 1] == "[":
            depth, i = 1, i + 2
            while i < n and depth:
                c = text[i]
                if c == "[":
                    depth += 1
                elif c == "]":
                    depth -= 1
                i += 1
            continue
        c = text[i]
        if c.isspace():
            if out and out[-1] != " ":
                out.append(" ")
                idx.append(i)
        elif c not in "*_#>":
            out.append(c)
            idx.append(i)
        i += 1
    return "".join(out), idx


def leaf_text(work_dir: Path, page: Path) -> str:
    """The leaf's page file as this work publishes it: without the layers its assembly
    drops. A volume that prints two works on the same pages has both in every page
    file; the leaf opens, for each work, at that work's first words on it."""
    record = work_dir / "assembled" / "ASSEMBLY.json"
    zones = json.loads(record.read_text(encoding="utf-8")).get("drop_layers", []) if record.exists() else []
    text = page.read_text(encoding="utf-8")
    if not zones:
        return text
    for z in zones:
        text = re.sub(rf"<<<{re.escape(z)}>>>.*?<<<END {re.escape(z)}>>>\n*", "", text, flags=re.S)
    return re.sub(r"<<<(?:END )?[^<>\n]*>>>\n?", "", text)


def page_opening(page: str) -> str:
    body = re.sub(r"<!--.*?-->", "", page, flags=re.S)
    return _norm(body, limit=PROBE + 80)[0].strip()


def opens_on(section: str, page: str, n: int = 40) -> bool:
    """The page file carries the section's first ``n`` characters (notes, markup
    and line-end hyphens aside): the leaf holds the section's opening."""
    body = _norm(re.sub(r"-\n\s*", "", re.sub(r"<!--.*?-->", "", page, flags=re.S)))[0].rstrip(" -")
    # an edition rule may open the section with a subheading and a paragraph number the print lacks
    bare = re.sub(r"\A(?:\s*#[^\n]*\n)+\s*(?:\d+\.\s+)?", "", section)
    for text in dict.fromkeys((section, bare)):
        head = _norm(text, limit=n + 10)[0].strip()[:n]
        # a heading low on the leaf: only the opening's first words fit before the foot
        if head and (head in body or any(body.endswith(head[:k]) for k in range(len(head) - 1, 14, -1))):
            return True
    return False


def locate(section: str, page: str, near: int = 0, *,
           _section_norm: tuple[str, list[int]] | None = None) -> int | None:
    """Index in ``section`` where the leaf whose page file is ``page`` begins."""
    s, sidx = _section_norm if _section_norm is not None else _norm(section)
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
    if not cands:
        # The edition set a heading or a paragraph number the print lacks just after the leaf's first
        # words (« Haec Thomas. » / « ### Improbatio opinionis » / « 3. Haec positio… »): no probe
        # crosses it. The first words are the probe, and the words after them must follow within reach.
        words = rest.split(" ")
        for k in (2, 1):
            tail = " ".join(words[k:k + 4])
            prefix = " ".join(words[:k])
            cands = [c for c in _hits(s, first, prefix) if len(words) >= k + 4
                     and tail in s[c + len(first) + 1 + len(prefix):][:len(tail) + 60]]
            if cands:
                break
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


LEAF_NUM = re.compile(r"^(.*?)(\d+)(\.[A-Za-z0-9]+)?$")
COL_KEY = re.compile(r"^(.*?)(?:-c(\d+))?(?:\.(?:jpe?g|png|webp|tif|tiff))?$", re.I)


def coverage_errors(work: dict, blank: set[str] = frozenset()) -> list[str]:
    """Sequence completeness for filed facsimile leaves (#1).

    Between the first and last filed leaf number in a contiguous numeric leaf
    series (e.g. ``pg-011.jpg`` .. ``pg-020.jpg``), every intermediate leaf must
    either have a row or be declared in ``blank`` (blank leaves). A blank leaf is matched by
    stem or by number: page files and scans may differ in prefix (``pg-0168`` / ``leaf-0168``).
    """
    blank_nums = {int(m[2]) for b in blank if (m := LEAF_NUM.match(b))}
    rows = list(work.get("facsimile") or [])
    for op in work.get("operations") or []:
        if op.get("op") == "set_facsimile":
            rows.extend(op.get("pages") or [])
    if not rows:
        return []
    by_prefix: dict[tuple[str, int], set[int]] = defaultdict(set)
    for r in rows:
        fn = str(r.get("filename") or "")
        m = LEAF_NUM.match(fn)
        if not m:
            continue
        prefix, num_s, _ = m.groups()
        by_prefix[(prefix, len(num_s))].add(int(num_s))
    out: list[str] = []
    for (prefix, width), nums in sorted(by_prefix.items()):
        if len(nums) < 2:
            continue
        lo, hi = min(nums), max(nums)
        missing = [
            f"{prefix}{k:0{width}d}"
            for k in range(lo + 1, hi)
            if k not in nums and k not in blank_nums
        ]
        if missing:
            sample = ", ".join(missing[:10]) + (" …" if len(missing) > 10 else "")
            out.append(
                f"facsimile coverage gap: {len(missing)} unfiled leaf/leaves between "
                f"{prefix}{lo:0{width}d} and {prefix}{hi:0{width}d} ({sample}); "
                "align them or declare blank leaves in work.json"
            )
    return out


def _group_ocr_leaves(ocr: dict[str, str], *, default_ext: str = ".jpg") -> list[tuple[str, str]]:
    """Group leaf OCR entries (including two-column ``<stem>-c1``/``-c2`` keys)
    into ordered ``(filename, joined_text)`` pairs so columns are never interleaved (#4)."""
    grouped: dict[str, list[tuple[int, str, str]]] = defaultdict(list)
    for raw_key, text in ocr.items():
        m = COL_KEY.match(raw_key)
        if not m:
            continue
        stem, col = m.group(1), int(m.group(2) or 0)
        ext = Path(raw_key).suffix if not col and Path(raw_key).suffix else default_ext
        grouped[stem].append((col, ext, str(text or "")))
    out: list[tuple[str, str]] = []
    for stem in sorted(grouped):
        parts = sorted(grouped[stem], key=lambda x: x[0])
        ext = parts[0][1] or default_ext
        out.append((f"{stem}{ext}", "\n".join(t for _, _, t in parts)))
    return out


def _word_fold(word: str) -> str:
    chars = []
    for ch in unicodedata.normalize("NFKD", word.lower()):
        ch = {"v": "u", "j": "i", "ſ": "s", "ς": "σ"}.get(ch, ch)
        if ("a" <= ch <= "z") or (ord(ch) >= 128 and unicodedata.category(ch).startswith("L")):
            chars.append(ch)
    return "".join(chars)


def _tokenize_with_offsets(text: str) -> list[tuple[str, int]]:
    out: list[tuple[str, int]] = []
    # a link's target is no word of the page: blanked, so every offset stays the text's own
    text = re.sub(r"\|[^\]|]*\]\]", lambda m: " " * len(m.group(0)), text)
    for m in re.finditer(r"[^\W\d_]+", text):
        w = _word_fold(m.group(0))
        if w:
            out.append((w, m.start()))
    return out


def align_pages(
    manifest: dict,
    ocr: dict[str, str],
    *,
    language: str = "la",
    page_offset: int | None = None,
    blank: set[str] = frozenset(),
    min_score: float = 0.35,
    min_words: int = 12,
) -> dict:
    """Align leaf OCR (single- or multi-column ``<stem>-c1``/``-c2``) to a manifest's
    text-bearing sections in reading order, producing full hierarchical ``section_path``
    rows plus an explicit ``unplaced`` report (#1, #4, #15)."""
    works = manifest.get("works") or []
    if not works:
        return {"entries": [], "unplaced": [], "placed_leaves": 0, "total_leaves": 0}
    work = works[0]
    by_path, _ = section_paths(work.get("sections") or [])
    # Build ordered corpus stream of (word, sec_idx, raw_offset) across text-bearing sections.
    sec_list: list[tuple[str, str]] = []
    for s in work.get("sections") or []:
        # Find this section's resolved full path
        path = next((p for p, node in by_path.items() if node is s), None)
        if not path:
            continue
        content = _section_source_text(s, language)
        if content and content.strip():
            sec_list.append((path, content))

    corpus: list[tuple[str, int, int]] = []
    sec_word_bounds: list[tuple[int, int]] = []
    for s_idx, (_, content) in enumerate(sec_list):
        start_w = len(corpus)
        for w, off in _tokenize_with_offsets(content):
            corpus.append((w, s_idx, off))
        sec_word_bounds.append((start_w, len(corpus)))

    # 3-word shingle index into corpus word positions
    shingle_idx: dict[tuple[str, str, str], list[int]] = defaultdict(list)
    for pos in range(max(0, len(corpus) - 2)):
        shingle_idx[(corpus[pos][0], corpus[pos + 1][0], corpus[pos + 2][0])].append(pos)

    leaves = _group_ocr_leaves(ocr)
    entries: list[dict] = []
    unplaced: list[dict] = []
    seq_by_path: dict[str, int] = defaultdict(int)
    cursor = 0
    placed_count = 0

    for filename, leaf_text in leaves:
        stem = Path(filename).stem
        if stem in blank:
            continue
        words = [w for w, _ in _tokenize_with_offsets(leaf_text)]
        if len(words) < min_words:
            continue
        # Find candidate start positions using 3-word shingles from the leaf's opening window
        probe = words[:min(len(words), 60)]
        votes: Counter[int] = Counter()
        for i in range(max(0, len(probe) - 2)):
            for cpos in shingle_idx.get((probe[i], probe[i + 1], probe[i + 2]), ()):
                est = max(0, cpos - i)
                bucket = (est // 8) * 8
                votes[bucket] += 1
        best_pos: int | None = None
        best_score = 0.0
        for bucket, _ in votes.most_common(8):
            # Refine exact start near bucket and score overlap over probe words
            lo = max(0, bucket - 8)
            hi = min(len(corpus), bucket + len(probe) + 20)
            window_words = {corpus[k][0] for k in range(lo, hi)}
            score = sum(1 for w in probe if w in window_words) / max(len(probe), 1)
            # Slight preference for monotonic forward progress
            adj = score + (0.05 if bucket >= cursor - 20 else 0.0)
            if score >= min_score and adj > best_score:
                best_score = adj
                # Snap to first matching shingle inside [lo, hi]
                snapped = lo
                for i in range(max(0, len(probe) - 2)):
                    hits = [c for c in shingle_idx.get((probe[i], probe[i + 1], probe[i + 2]), ()) if lo <= c <= hi]
                    if hits:
                        snapped = max(0, hits[0] - i)
                        break
                best_pos = snapped

        if best_pos is None or best_pos >= len(corpus):
            unplaced.append({
                "filename": filename,
                "words": len(words),
                "sample": " ".join(words[:12]),
            })
            continue

        placed_count += 1
        cursor = best_pos
        end_pos = min(len(corpus) - 1, best_pos + len(words) - 1)
        # Determine page_label if page_offset is supplied
        label: str | None = None
        if page_offset is not None:
            nums = re.findall(r"\d+", stem)
            if nums:
                label = f"p. {int(nums[-1]) - page_offset}"

        # File this leaf under every section whose span overlaps [best_pos, end_pos]
        start_sec = corpus[best_pos][1]
        end_sec = corpus[end_pos][1]
        for s_idx in range(start_sec, end_sec + 1):
            path = sec_list[s_idx][0]
            if s_idx == start_sec:
                off = corpus[best_pos][2]
                # Snap opening of section to 0 when within the first 5 words of the section
                if best_pos - sec_word_bounds[s_idx][0] <= 5:
                    off = 0
            else:
                off = 0
            seq = seq_by_path[path]
            seq_by_path[path] = seq + 1
            entries.append({
                "filename": filename,
                "section_path": path,
                "sequence": seq,
                "page_label": label,
                "text_offset": off,
            })

    return {
        "entries": entries,
        "unplaced": unplaced,
        "placed_leaves": placed_count,
        "total_leaves": len(leaves),
    }


def align_from_pages(manifest: dict, work_dir: Path, *, language: str = "la") -> dict:
    """File every leaf under its sections from the work's page files, which hold the very
    text the sections were assembled from. An OCR aligner guesses at it (Salmanticenses III:
    44 leaves misfiled or unplaced, their printed text being mostly the dropped Thomas layer).

    The leaves' words and the sections' words are two copies of one stream: anchored on the
    4-grams unique in both, each leaf is matched in the stretch its anchors pin (or between
    its neighbours'), and every section that stretch overlaps gets a row."""
    from exscriptor.shared import anchors
    cfg = json.loads((work_dir / "work.json").read_text(encoding="utf-8")) if (work_dir / "work.json").is_file() else {}
    pages = cfg.get("pages") or {}
    skip = {n for a, b in pages.get("exclude") or [] for n in range(a, b + 1)}
    scans = work_dir / ((cfg.get("page_files") or {}).get("scans") or "pages")
    names = {p.stem: p.name for p in scans.glob("*") if p.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp")}
    works = manifest.get("works") or [{}]
    corpus: list[str] = []
    at: list[tuple[str, int, int]] = []         # per word: (section path, offset, word number in it)
    for path, text in _source_texts(works[0], language).items():
        flat, idx = _norm(text)
        for n, (w, o) in enumerate(_tokenize_with_offsets(flat)):
            corpus.append(w)
            at.append((path, idx[o], n))

    stream: list[str] = []
    leaves: list[tuple[str, int, int]] = []     # (stem, its words' span in stream)
    for page in sorted((work_dir / "edition").glob("*.md")):
        m = LEAF_NUM.match(page.name)
        n = int(m[2]) if m else None
        if n is not None and pages.get("first") is not None and (not pages["first"] <= n <= pages["last"] or n in skip):
            continue
        body = re.sub(r"<!--.*?-->|⟪OMITTED:[^⟫]*⟫", "", leaf_text(work_dir, page), flags=re.S)
        words = [w for w, _ in _tokenize_with_offsets(_norm(re.sub(r"-\n\s*", "", body))[0])]
        if words:                               # a blank leaf is not filed
            leaves.append((page.stem, len(stream), len(stream) + len(words)))
            stream += words

    pinned = anchors(stream, corpus)
    firsts = [i for i, _ in pinned]
    spans = [pinned[bisect.bisect_left(firsts, s):bisect.bisect_left(firsts, e)] for _, s, e in leaves]
    entries, unplaced, prev_end = [], [], 0
    for k, (stem, s, e) in enumerate(leaves):
        words, got = stream[s:e], spans[k]
        if got:
            lo = got[0][1] - (got[0][0] - s) - 20
            hi = got[-1][1] + (e - got[-1][0]) + 20
        else:                                   # nothing unique on it: look between the neighbours
            lo = prev_end - 20
            hi = next((g[0][1] for g in spans[k + 1:] if g), prev_end + 2 * len(words)) + 20
            hi = min(hi, prev_end + 3 * len(words) + 200)
        lo = max(lo, 0)
        blocks = [b for b in difflib.SequenceMatcher(None, words, corpus[lo:hi], autojunk=False).get_matching_blocks()
                  if b.size >= min(3, len(words))]
        if not got and sum(b.size for b in blocks) < max(len(words) / 2, 1):
            blocks = []
        if not blocks:
            unplaced.append({"filename": names.get(stem, f"{stem}.jpg"), "words": len(words), "sample": " ".join(words[:12])})
            continue
        start, prev_end = lo + blocks[0].b, lo + blocks[-1].b + blocks[-1].size
        m = LEAF_NUM.match(stem)
        label = f"p. {int(m[2]) + int(pages.get('printed_offset', 0))}" if m else None
        first_path = None
        for path, off, n in at[start:prev_end]:
            if path == first_path or (entries and entries[-1]["filename"] == names.get(stem, f"{stem}.jpg")
                                      and entries[-1]["section_path"] == path):
                continue
            opening = first_path is None
            first_path = first_path or path
            entries.append({"filename": names.get(stem, f"{stem}.jpg"), "section_path": path, "sequence": 0,
                            "page_label": label, "text_offset": off if opening and n > 5 else 0})
    seq: Counter = Counter()
    for r in entries:
        r["sequence"] = seq[r["section_path"]]
        seq[r["section_path"]] += 1
    return {"entries": entries, "unplaced": unplaced,
            "placed_leaves": len(leaves) - len(unplaced), "total_leaves": len(leaves)}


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

    # An edit batch re-sets a live facsimile: a row with no hash names an image the Custos stored
    # before (scans/<work>/<filename>), which the platform finds in its store or refuses at submit.
    missing_sha = [] if mode == "edit" else [r.get("filename") for r in rows if not r.get("sha256")]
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


def audit(manifest: dict, work_dir: Path, language: str = "la", *,
          store: cache.Store | None = None, use_cache: bool = True) -> list[dict]:
    """One record per checked row: the row, where its leaf opens, and a
    finding when the two differ (``found`` None: the leaf is not in the section)."""
    pages = work_dir / "edition"
    out = []
    if not pages.is_dir():
        return out
    own_store = store is None
    if own_store:
        store = cache.Store(work_dir / "tmp" / "facsimile-cache.json", enabled=use_cache)
    live_keys: set[str] = set()
    leaf_cache: dict[Path, tuple[str, str]] = {}
    for w in manifest.get("works") or []:
        texts = _source_texts(w, language)
        text_shas: dict[str, str] = {}
        norms: dict[str, tuple[str, list[int]]] = {}
        for r in w.get("facsimile") or []:
            off = r.get("text_offset")
            page = pages / (Path(r["filename"]).stem + ".md")
            path = str(r.get("section_path") or "")
            if off is None or not page.exists() or path not in texts:
                continue
            tsha = text_shas.get(path)
            if tsha is None:
                tsha = text_shas[path] = cache.hash_str(texts[path])
            lc = leaf_cache.get(page)
            if lc is None:
                pt = leaf_text(work_dir, page)
                lc = leaf_cache[page] = (pt, cache.hash_str(pt))
            page_text, lsha = lc
            ckey = f"{tsha}:{lsha}:{off}"
            live_keys.add(ckey)
            if store.has("locate", ckey):
                found = store.get("locate", ckey)
            else:
                sn = norms.get(path)
                if sn is None:
                    sn = norms[path] = _norm(texts[path])
                found = locate(texts[path], page_text, off, _section_norm=sn)
                store.set("locate", ckey, found)
            if off == 0 and found != 0:
                continue                    # section begins lower on this leaf
            if found == off:
                continue
            where = f"{r['section_path']} {r['filename']}"
            out.append({"row": r, "found": found,
                        "finding": f"{where}: offset {off}, the leaf opens at {found}" if found is not None
                        else f"{where}: the leaf's opening is not in this section's text"})
    if own_store:
        store.prune("locate", live_keys)
        store.save()
    return out


def gate(manifest: dict, work_dir: Path, language: str = "la", *,
         store: cache.Store | None = None, use_cache: bool = True) -> list[str]:
    return [a["finding"] for a in audit(manifest, work_dir, language, store=store, use_cache=use_cache)]


def leaf_window(ocr: dict, first: int | None, last: int | None) -> dict:
    """The leaves of the body only: a printed index after ``last`` repeats the headings and would claim section openings."""
    if first is None or last is None:
        return ocr
    keep = {}
    for k, v in ocr.items():
        m = re.search(r"(\d+)", Path(k).stem)
        if m and first <= int(m.group(1)) <= last:
            keep[k] = v
    return keep


def fix(manifest: dict, work_dir: Path, language: str = "la", *, use_cache: bool = True) -> dict:
    """Rewrite ``<work>/facsimile-manifest.json`` from the audit."""
    path = work_dir / "facsimile-manifest.json"
    rows = json.loads(path.read_text(encoding="utf-8"))
    store = cache.Store(work_dir / "tmp" / "facsimile-cache.json", enabled=use_cache)
    found = audit(manifest, work_dir, language, store=store, use_cache=use_cache)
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
    reseated = _reseat_early(manifest, work_dir, language, kept, filed, store=store)
    store.save()
    dropped += [r for r in reseated if not r.get("added")]
    for p in {d["section_path"] for d in dropped}:
        for i, r in enumerate(x for x in kept if x["section_path"] == p):
            r["sequence"] = i
    path.write_text(json.dumps(kept, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    report = {"moved": moved, "dropped_misfiled": dropped, "reseated_early": reseated, "unresolved": open_}
    qa = work_dir / "qa-reports"
    qa.mkdir(exist_ok=True)
    (qa / "facsimile-offset-audit.json").write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return report


def _reseat_early(manifest: dict, work_dir: Path, language: str, kept: list[dict], filed: dict,
                  *, store: cache.Store | None = None) -> list[dict]:
    """Drop, from ``kept``, a section's first row whose leaf does not carry its
    opening when the next leaf does and the first leaf is filed elsewhere too.
    A section whose first row is past its opening gets a row on the leaf before,
    when that leaf's page file carries the opening (the aligner filed the leaf
    under the previous section only)."""
    pages, out = work_dir / "edition", []
    page = lambda r: pages / (Path(r["filename"]).stem + ".md")
    leaves = sorted({r["filename"] for r in kept})
    leaf_cache: dict[Path, tuple[str, str]] = {}

    def _check_opens(text: str, tsha: str, p: Path) -> bool:
        lc = leaf_cache.get(p)
        if lc is None:
            pt = leaf_text(work_dir, p)
            lc = leaf_cache[p] = (pt, cache.hash_str(pt))
        pt, lsha = lc
        if store is not None:
            ck = f"{tsha}:{lsha}"
            if store.has("opens_on", ck):
                return bool(store.get("opens_on", ck))
            val = opens_on(text, pt)
            store.set("opens_on", ck, val)
            return val
        return opens_on(text, pt)

    for w in manifest.get("works") or []:
        for path, text in _source_texts(w, language).items():
            rs = sorted((r for r in kept if r["section_path"] == path), key=lambda r: r.get("sequence") or 0)
            i = leaves.index(rs[0]["filename"]) if rs else 0
            if rs and (rs[0].get("text_offset") or 0) > 0 and i > 0:
                prev = next((r for r in kept if r["filename"] == leaves[i - 1]), None)
                p_prev = page(prev) if prev else None  # None: an earlier drop emptied that leaf
                if p_prev is not None and p_prev.exists() and _check_opens(text, cache.hash_str(text), p_prev):
                    kept.insert(kept.index(prev) + 1, {**prev, "section_path": path, "sequence": 0, "text_offset": 0})
                    for n, r in enumerate(rs, 1):
                        r["sequence"] = n
                    filed[prev["filename"]] += 1
                    out.append({**key_dict(prev), "section_path": path, "added": True})
                continue
            if len(rs) < 2 or rs[0].get("text_offset") != 0 or filed[rs[0]["filename"]] < 2:
                continue
            p0, p1 = page(rs[0]), page(rs[1])
            if not (p0.exists() and p1.exists()):
                continue
            tsha = cache.hash_str(text)
            if not _check_opens(text, tsha, p0) and _check_opens(text, tsha, p1):
                kept.remove(rs[0])
                rs[1]["text_offset"] = 0
                filed[rs[0]["filename"]] -= 1
                out.append(key_dict(rs[0]))
    return out


def _report_alignment(rep: dict, dest: Path) -> None:
    print(f"aligned {rep['placed_leaves']}/{rep['total_leaves']} leaves -> {len(rep['entries'])} entries in {dest}")
    if rep["unplaced"]:
        print(f"INSPECT ({len(rep['unplaced'])} unplaced leaf/leaves):")
        for u in rep["unplaced"][:20]:
            print(f"  {u['filename']} ({u['words']} words): {u['sample']}")


def key_dict(r: dict) -> dict:
    return {"filename": r["filename"], "section_path": r["section_path"]}


def main(
    manifest: Annotated[Path, typer.Argument(help="The built manifest carrying (or receiving) the facsimile")],
    work_dir: Annotated[Path | None, typer.Option(help="Work dir (default: the manifests dir's parent)")] = None,
    language: Annotated[str, typer.Option(help="Source language of the offsets")] = "la",
    do_fix: Annotated[bool, typer.Option("--fix", help="Rewrite <work>/facsimile-manifest.json")] = False,
    from_pages: Annotated[bool, typer.Option("--from-pages", help="Write <work>/facsimile-manifest.json from the work's page files (<work>/edition)")] = False,
    align_ocr: Annotated[Path | None, typer.Option("--align", help="For a work without page files: leaf OCR JSON from exscriptor.shared ocr; writes <work>/facsimile-manifest.json")] = None,
    page_offset: Annotated[int | None, typer.Option("--page-offset", help="file_number - printed_page_number (used with --align)")] = None,
    out: Annotated[Path | None, typer.Option("--out", help="Output path for --align (default <work>/facsimile-manifest.json)")] = None,
    no_cache: Annotated[bool, typer.Option("--no-cache", help="Ignore and do not write <work>/tmp/facsimile-cache.json")] = False,
):
    """Check, fix, or align facsimile entries against page files or leaf OCR."""
    from exscriptor.preflight import blank_leaves, default_work_dir
    if not manifest.is_file():
        raise SystemExit(f"REFUSED: no such manifest: {manifest}")
    wd = work_dir or default_work_dir(manifest)
    m = json.loads(manifest.read_text(encoding="utf-8"))
    if from_pages:
        rep = align_from_pages(m, wd, language=language)
        dest = out or (wd / "facsimile-manifest.json")
        dest.write_text(json.dumps(rep["entries"], ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        _report_alignment(rep, dest)
        raise typer.Exit(0)
    if align_ocr is not None:
        if not align_ocr.is_file():
            raise SystemExit(f"REFUSED: no such leaf OCR file: {align_ocr}")
        ocr = json.loads(align_ocr.read_text(encoding="utf-8"))
        cfg = json.loads((wd / "work.json").read_text(encoding="utf-8")) if (wd / "work.json").is_file() else {}
        ocr = leaf_window(ocr, (cfg.get("pages") or {}).get("first"), (cfg.get("pages") or {}).get("last"))
        rep = align_pages(m, ocr, language=language, page_offset=page_offset, blank=blank_leaves(wd))
        dest = out or (wd / "facsimile-manifest.json")
        dest.write_text(json.dumps(rep["entries"], ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        _report_alignment(rep, dest)
        raise typer.Exit(0)
    if do_fix:
        rep = fix(m, wd, language, use_cache=not no_cache)
        print(f"moved {len(rep['moved'])}, dropped {len(rep['dropped_misfiled'])} misfiled, "
              f"unresolved {len(rep['unresolved'])} -> {wd / 'facsimile-manifest.json'}")
        for f in rep["unresolved"]:
            print("  " + f)
        print("next: rebuild the manifest, then python3 -m exscriptor.preflight")
        raise typer.Exit(1 if rep["unresolved"] else 0)
    found = gate(m, wd, language, use_cache=not no_cache)
    for f in found[:20]:
        print("  " + f)
    print(f"{len(found)} offset finding(s)" + (" (fix: --fix, rebuild, preflight)" if found else ""))
    raise typer.Exit(1 if found else 0)


app = typer.Typer(add_completion=False)
app.command()(main)


if __name__ == "__main__":
    app()
