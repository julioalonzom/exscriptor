#!/usr/bin/env python3
"""Assemble page files into section texts, failing closed on every seam.

One assembler for every work. Per-work assemblers each re-implemented the same
page loop and each rediscovered the same defects: a sentence split into two
paragraphs at a page break, a footnote whose second half became a body
paragraph, a heading welded onto the previous paragraph, an unterminated
comment that published the notes layer, a missing page joined straight across,
the commented author's text published under the commentator's name. Each is
handled here once, and each failure stops the build rather than printing a
warning someone has to notice.

Pipeline, in order:

1. **Load** the page files of a range. A missing page in the range is an
   error (never joined across). Each page's comment layer, markup and line
   structure are checked (``check_markers``); ``<!-- notes: ... -->`` (or a
   template's ``opens`` / ``formatting`` / ``catchword`` / ``folio`` comment)
   comments are harvested into the report and stripped.
2. **Join** the pages. A hyphen at a page's foot joins the word (also across
   an emphasis marker: ``testimo-*`` / ``*nio``); a page that opens on a
   heading starts a paragraph; a page that ends mid-sentence or whose next
   page opens lowercase continues the paragraph; otherwise a paragraph break.
   A page may declare ``joins-next: hyphen|space|para`` in its notes; the
   mechanical decision wins and a disagreement is reported. With
   ``--join-decisions joins.json``, scan-adjudicated decisions win, bound to
   both input page hashes, and any remaining declared mismatch refuses. A
   hyphen decision may set ``printed_hyphen: false`` when the scan confirms
   adjacent fragments with no printed hyphen.
   **Foot notes between the halves:** when a page ends in a run of ``^[...]``
   note blocks and the paragraph continues on the next page, the continuation
   rejoins the paragraph above the notes and the notes follow it (they never
   absorb the continuation's prose). An inline note after a page-final
   hyphen stays with the completed word: ``spiri-^[...]`` / ``tum`` becomes
   ``spiritum^[...]``, retaining note order and word emphasis.
   **Footnote continuations:** a note cut at a page's foot carries
   ``⟦NOTE-CONTINUES⟧`` at the cut, and its continuation on the next page is a
   block opening ``⟦CONTINUED-NOTE⟧``; the continuation is fused into the note.
   An unmatched sentinel is an error.
   Optionally (``--seam-duplets``) a syllable the print repeats on both sides
   of a page break is dropped, and reported.
3. **Drop layers** the project does not publish (``layer_zones``:
   ``<<<NAME>>>`` ... ``<<<END NAME>>>``). Lines matching ``--keep`` patterns
   (the edition's own words caught inside a dropped zone) are hoisted out in
   place and reported.
4. **Edition rules** (optional): a work's ``edition_rules.py`` exposing
   ``edition(text)`` or ``apply(text)``.
5. **Split** into sections by ``structure.json`` (see below). The split is
   checked to round-trip: section bodies plus removed heading lines rebuild
   the assembled text exactly, so nothing is lost or duplicated.
6. **Publish rubrics**: ``^[⟦M⟧⟦R⟧ Summary]`` moves to the owning
   paragraph's start as ``*Summary*.— `` (after a bold paragraph numeral).
   Ordinary marginal notes keep their anchors and lose only the M marker.
   Multiple rubric items stay separate in print order. A directly attached
   ``^[⟦R-NOTE⟧ Editor's note: ...]`` travels with its title; untagged editor
   notes keep their body anchors. Renumber footnotes 1..N across sections
   (of each work, when the structure names ``work``) after removing the rubric notes.
7. **Invariants** per section: non-empty; no sentinel ``⟦...⟧``, ``<<<``,
   ``<!--`` or ``</content>``; no soft hyphen; ``seams.seam_violations`` clean.

structure.json (the TOC, written at scouting before transcription)::

    {
      "headings": {"quaestio": "^\\*\\*QUAESTIO\\b", "articulus": "^\\*\\*ARTICULUS\\b"},
      "language": "grc",             # the text's script: Greek sentences start lowercase and end on · or ;
      "title_line": true,            # a bold line after a heading is its title, also removed;
                                     # so is the line under it that is the section's own title
      "pre": "prooemium",            # section that owns text before the first heading
      "sections": [{"key": "q1", "type": "quaestio", ...}, ...]
    }

``"body_starts": {"paragraphus": "^Secunda doctrina"}`` also matches a section
start, but keeps the matched line as body text. Use it for unnumbered divisions;
heading patterns take precedence when both match the same line.

Sections whose ``type`` has a heading or body-start pattern are matched to lines by
type in document order; a heading that would skip a structure entry is an
error (the heading is missing from the transcription, or the map is wrong).
``"node_types": ["liber", "pars"]`` declares section types that may have no text of
their own (a book or part whose heading is followed at once by its first chapter): an
empty body is then no error and writes no file. ``"implicit_first": {"distinctio": "caput"}`` declares that the first child of
that type has no heading line of its own (a print that opens the first chapter
straight after the distinction's heading): the text after the parent's heading
belongs to that child, and the parent is a node without text. When the child's
heading follows the parent's at once, the child is matched as usual.
A section entry may declare ``"non_prose": true`` for an imprint or contents
list whose final block has no sentence-ending punctuation. This exempts only
the missing terminal stop, not a cut word, broken note or other shape defect.
The declaration is recorded in the assembly report; it is never inferred from
a section name or type.
A section entry with ``"no_heading": true`` (and ``"node": true``, so the manifest
publishes it without text) is one the print gives no heading: a commentary that
takes articles together (« ARTICVLVS II. & III. ») heads the group with the first,
whose section gets the text; the others are skipped by the split, not refused.
A range may cover part of the structure; sections outside it are not
required. Without ``--structure`` the whole range is one text.

Usage:

    python3 -m exscriptor.assemble --pages 'transcription/pg-{n:03d}.md' \\
        --range 12-85 --structure structure.json --out-dir assembled \\
        [--edition-rules edition_rules.py] [--drop-layer THOMAS] \\
        [--keep 'Conclusio\\b[^.\\n]*\\.'] [--seam-duplets]

A scan-adjudicated join file is an object keyed by input page stems::

    {"pg-012->pg-013": {"join": "space", "left_sha256": "...",
      "right_sha256": "...", "evidence": "Flush-left continuation on the scan."}}

For a word split across pages without a printed hyphen, use ``"join":
"hyphen"`` with ``"printed_hyphen": false``. The field is valid only for
hyphen joins and is bound to the same page hashes and evidence as other
decisions.

A ``space`` decision also reaches a paragraph that runs over the page turn under a
zone's markers (one work of two on the page, the other dropped with ``--drop-layer``).

Use the page hashes reported by ``ASSEMBLY.json``; changed input pages require
fresh adjudication. The decision must match the corrected ``joins-next``
declaration, and its evidence is saved in the new assembly record.

Writes ``<out-dir>/<key>.md`` per section (or ``<out-dir>/assembled.md``) and
``<out-dir>/ASSEMBLY.json`` (pages with sha256, sections, report). Exits 1 on
any failure; nothing is written then.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

import typer
from typing_extensions import Annotated

from exscriptor import check_markers, layer_zones, seams

NOTE_CONTINUES = "⟦NOTE-CONTINUES⟧"
CONTINUED_NOTE = "⟦CONTINUED-NOTE⟧"
MARGINAL = "⟦M⟧"   # printed marginal note; optional R role publishes it as a run-in rubric
RUBRIC = "⟦R⟧"
RUBRIC_NOTE = "⟦R-NOTE⟧"
EDITOR_PREFIX = re.compile(r"(?:\d+\.\s*)?Editor['’]s note\b", re.I)
NOTES_COMMENT = re.compile(rf"<!--\s*(?:{'|'.join(check_markers.COMMENT_KEYS)}):\s*(.*?)-->", re.S)
ANY_COMMENT = re.compile(r"<!--.*?-->", re.S)
JOINS = re.compile(r"joins-next:\s*(hyphen|space|para)\b")
JOINS_ANY = re.compile(r"joins-next:\s*(\S+)")
# A note's serial: « ^[7. ». A note that is only a numeral (« Isaiae liii^[12.] », a verse)
# has no serial to replace; renumbering it would print verse 8 for 12 (Leonine XI, live).
FN_ANY = re.compile(r"\^\[(?:\d+\.(?!\s*\])\s*(?:Editor's note:\s)?|Editor's note:\s)")
TERMINAL = re.compile(r"[.!?…]\s*['\"”’»)\]*_]*\s*$")
LIST_MARK = re.compile(r"[*_]*[a-zα-ωά-ώ]\)[*_]*\s")
RESIDUE = {
    "sentinel ⟦…⟧": re.compile(r"⟦[^⟧]*⟧"),
    "zone marker <<<": re.compile(r"<<<"),
    "HTML comment": re.compile(r"<!--"),
    "wrapper tag": re.compile(r"</?content>"),
    "soft hyphen": re.compile("­"),
}
COMMON_WORDS = {
    "et", "non", "cum", "quam", "quod", "quia", "sed", "ut", "ad", "in", "est",
    "esse", "sunt", "tamen", "enim", "aut", "vel", "nec", "per", "ex", "de",
    "hoc", "haec", "hanc", "hic", "huic", "id", "ita", "sic", "si", "nam", "qui",
    "quae", "que", "etiam", "unde", "ergo", "autem", "atque", "nisi", "quasi",
    "tanquam", "velut", "sicut", "item", "idem",
}


class AssemblyError(Exception):
    """The build refuses: the message lists every reason."""


@dataclass
class Page:
    name: str
    n: int
    path: Path
    body: str
    notes: list[str] = field(default_factory=list)
    declared: str | None = None
    sha256: str = ""


def page_paths(pattern: str, first: int, last: int,
               skipped: set[int] | None = None) -> tuple[list[tuple[int, Path]], list[int]]:
    """(n, path) for each existing page in the range, and the missing numbers.
    ``pattern`` is a format string over ``n``: ``'pages/p{n:03d}.md'``.
    Explicitly skipped leaves are neither loaded nor treated as missing."""
    found, missing = [], []
    skipped = skipped or set()
    for n in range(first, last + 1):
        if n in skipped:
            continue
        p = Path(pattern.format(n=n))
        (found.append((n, p)) if p.exists() else missing.append(n))
    return found, missing


def load_page(path: Path, n: int, *, check_wrap: bool = True) -> tuple[Page, list[str]]:
    raw = path.read_text(encoding="utf-8")
    name = path.stem
    problems = check_markers.comment_issues(raw, name) + check_markers.markup_issues(
        raw, name, apparatus_keys=True
    )
    if check_wrap:
        problems += check_markers.wrap_issues(raw, name)
    notes = [m.group(1).strip() for m in NOTES_COMMENT.finditer(raw)]
    declared = None
    for note in notes:
        for jm in JOINS_ANY.finditer(note):
            val = jm.group(1).rstrip(".,;)")
            if val in ("hyphen", "space", "para"):
                declared = val
            else:
                problems.append(f"{name}: invalid joins-next value {val!r} (expected hyphen, space, or para)")
    body = ANY_COMMENT.sub("", raw).strip()
    page = Page(name, n, path, body, notes, declared,
                hashlib.sha256(raw.encode("utf-8")).hexdigest())
    return page, problems


def _first_letter(s: str) -> str:
    for c in s:
        if c.isalpha():
            return c
    return ""


def _trailing_inline_notes(text: str) -> tuple[str, str]:
    """Separate balanced final inline notes, retaining their order and nested brackets."""
    end = boundary = len(text.rstrip())
    while boundary and text[boundary - 1] == "]":
        depth, start = 1, boundary - 2
        while start >= 0 and depth:
            depth += {"]": 1, "[": -1}.get(text[start], 0)
            start -= 1
        if depth or start < 0 or text[start] != "^":
            break
        boundary = start
        while boundary and text[boundary - 1].isspace():
            boundary -= 1
    return text[:boundary].rstrip(), text[boundary:end].lstrip()


def join_kind(prev: str, nxt: str) -> str:
    """'hyphen' | 'space' | 'para' for a page boundary."""
    tail, head = prev.rstrip(), nxt.lstrip()
    if not tail or not head:
        return "para"
    if re.search(r"[A-Za-zÀ-ÿſͰ-Ͽἀ-῿]-[*_]*$", _trailing_inline_notes(tail)[0]):
        return "hyphen"
    if head.startswith("#"):
        return "para"
    if head.startswith("**") and not head.startswith("***"):
        first_bold_letter = _first_letter(head[2:])
        if not (first_bold_letter and first_bold_letter.islower()):
            return "para"
    if LIST_MARK.match(head):
        return "para"
    first = _first_letter(head)
    if first and first.islower():
        return "space"
    stripped = re.sub(r"\^\[[^\]]*\]\s*$", "", tail).rstrip() or tail
    # A saint initial belongs to the name continued on the next page.
    if re.search(r"\bS\.$", stripped):
        return "space"
    # The full stop is an abbreviation's, not the paragraph's.
    if seams.parts_citation(stripped, head):
        return "space"
    # expand writes the print's 'etc.' as 'et cetera': the paragraph ends where 'etc.' ended.
    if not TERMINAL.search(stripped) and not stripped.endswith(":") and not seams._ETC_END.search(stripped):
        return "space"
    return "para"


def _seam_duplet(prev: str, nxt: str) -> tuple[str, str | None]:
    """Drop a fragment of 4+ letters the print repeats across the break."""
    tail = re.findall(r"([^\W\d_]{4,})\s*[.,;:]?\s*$", prev.rstrip())
    head = re.match(r"\s*([^\W\d_]{4,})", nxt)
    if tail and head and tail[-1].lower() == head.group(1).lower() \
            and tail[-1].lower() not in COMMON_WORDS:
        return nxt[head.end(1):].lstrip(), head.group(1)
    return nxt, None


def _strip_leading_notes(block: str) -> str:
    """Remove leading ^[...] note spans from a block (bracket-depth aware);
    return the remainder. Notes can contain [...] inside, so scan by depth."""
    s = block.lstrip()
    while s.startswith("^["):
        depth = 0
        i = 0
        for i, c in enumerate(s):
            if c == "[":
                depth += 1
            elif c == "]":
                depth -= 1
                if depth == 0:
                    break
        else:
            return ""  # unbalanced: treat whole block as notes
        s = s[i + 1 :].lstrip()
    return s


def _trailing_notes(text: str) -> tuple[str, str]:
    """Split ``text`` into (body, notes): the maximal run of trailing blocks
    that open ``^[`` (a page's foot apparatus). ``notes`` is empty when the
    text does not end in such a run or is nothing but notes. A trailing
    block that fuses note spans with body prose counts as body, not notes:
    holding it past the next page's continuation would move body text."""
    blocks = re.split(r"\n\s*\n", text.rstrip())
    k = len(blocks)
    while k > 0 and blocks[k - 1].lstrip().startswith("^["):
        if _strip_leading_notes(blocks[k - 1]):
            break
        k -= 1
    if k == 0 or k == len(blocks):
        return text.rstrip(), ""
    return "\n\n".join(blocks[:k]), "\n\n".join(blocks[k:])


def join_pages(pages: list[Page], *, duplets: bool = False,
               join_decisions: dict | None = None,
               strict_declared_joins: bool = False) -> tuple[str, list[str], list[str]]:
    """Join page bodies. Returns (text, report lines, errors)."""
    report: list[str] = []
    errors: list[str] = []
    out_blocks: list[str] = []
    prev: Page | None = None
    for page in pages:
        body = page.body
        blocks = [b.strip() for b in re.split(r"\n\s*\n", body) if b.strip()]
        conts = [i for i, b in enumerate(blocks) if b.startswith(CONTINUED_NOTE)]
        for i in reversed(conts):
            cont = blocks.pop(i)[len(CONTINUED_NOTE):].strip()
            hit_idx = next((j for j in range(len(out_blocks) - 1, -1, -1)
                            if NOTE_CONTINUES in out_blocks[j]), None)
            if hit_idx is None:
                errors.append(f"{page.name}: {CONTINUED_NOTE} with no {NOTE_CONTINUES} before it")
                continue
            blk = out_blocks[hit_idx]
            cut = blk.rfind(NOTE_CONTINUES)
            prefix = blk[:cut].rstrip()
            joiner = " "
            if prefix.endswith("-"):
                prefix = prefix[:-1]
                joiner = ""
            rest = blk[cut + len(NOTE_CONTINUES):].lstrip(" ")
            # The note has one closing bracket. A transcriber may write it on
            # both halves (after the cut and at the continuation's end): keep the
            # continuation's, drop the duplicate after the cut. A final « ] »
            # that closes a bracket of the continuation's own (« … [Editor's
            # note: …] ») is not the note's.
            if cont.endswith("]") and cont.count("]") > cont.count("[") and rest.startswith("]"):
                rest = rest[1:]
            out_blocks[hit_idx] = prefix + joiner + cont + rest
            report.append(f"{page.name}: footnote continuation fused into the note on the previous page")
        if prev is None or not out_blocks:
            out_blocks = list(blocks)
            prev = page
            continue
        body = "\n\n".join(blocks)
        if duplets and blocks:
            body, frag = _seam_duplet(out_blocks[-1], body)
            if frag:
                report.append(f"{prev.name}->{page.name}: repeated seam fragment {frag!r} dropped")
                blocks = [b.strip() for b in re.split(r"\n\s*\n", body) if b.strip()]
        boundary = f"{prev.name}->{page.name}"
        chosen = None
        if join_decisions is not None:
            if not isinstance(join_decisions, dict):
                errors.append("join decisions must be an object keyed by page boundary")
            else:
                decision = join_decisions.get(boundary)
                if boundary in join_decisions:
                    # Inspect the trailing block for trailing hyphen check (O(1) instead of copying whole book)
                    k_chk = len(out_blocks)
                    while k_chk > 0 and out_blocks[k_chk - 1].lstrip().startswith("^["):
                        if _strip_leading_notes(out_blocks[k_chk - 1]):
                            break
                        k_chk -= 1
                    chk_block = out_blocks[k_chk - 1] if 0 < k_chk < len(out_blocks) else out_blocks[-1]
                    if not isinstance(decision, dict) or decision.get("join") not in ("hyphen", "space", "para"):
                        errors.append(f"{boundary}: invalid join decision")
                    elif "printed_hyphen" in decision and type(decision["printed_hyphen"]) is not bool:
                        errors.append(f"{boundary}: printed_hyphen must be a boolean")
                    elif "printed_hyphen" in decision and decision["join"] != "hyphen":
                        errors.append(f"{boundary}: printed_hyphen is only valid for a hyphen join")
                    elif not isinstance(decision.get("evidence"), str) or not decision["evidence"].strip():
                        errors.append(f"{boundary}: join decision needs evidence")
                    elif not prev.sha256 or not page.sha256 or (
                            decision.get("left_sha256") != prev.sha256 or
                            decision.get("right_sha256") != page.sha256):
                        errors.append(f"{boundary}: stale join decision page hash")
                    elif prev.declared and decision["join"] != prev.declared:
                        errors.append(f"{boundary}: join decision conflicts with declared {prev.declared}")
                    elif decision["join"] == "hyphen" and decision.get("printed_hyphen", True) is False and re.search(
                            r"-[*_]*$", _trailing_inline_notes(chk_block)[0]):
                        errors.append(f"{boundary}: printed_hyphen false conflicts with printed trailing hyphen")
                    elif decision["join"] == "hyphen" and decision.get("printed_hyphen", True) is not False and not re.search(
                            r"-[*_]*$", _trailing_inline_notes(chk_block)[0]):
                        errors.append(f"{boundary}: hyphen join requires a printed trailing hyphen")
                    else:
                        chosen = decision["join"]
                        report.append(f"{boundary}: adjudicated {chosen}: {decision['evidence']}")
        held_blocks: list[str] = []
        seam_tail = out_blocks[-1]
        if not body.lstrip().startswith("^["):
            k = len(out_blocks)
            while k > 0 and out_blocks[k - 1].lstrip().startswith("^["):
                if _strip_leading_notes(out_blocks[k - 1]):
                    break
                k -= 1
            if 0 < k < len(out_blocks):
                seam_tail = out_blocks[k - 1]
                if (chosen or join_kind(seam_tail, body)) in ("space", "hyphen"):
                    # The page ended in its foot notes and the paragraph goes on
                    # on the next page: the continuation rejoins the paragraph
                    # above the notes, and the notes follow it.
                    held_blocks = out_blocks[k:]
                    out_blocks = out_blocks[:k]
                    report.append(f"{prev.name}->{page.name}: page-foot notes held until the "
                                  f"continued paragraph ends")
        kind = chosen or join_kind(seam_tail, body)
        last_line = out_blocks[-1].rstrip().rsplit("\n", 1)[-1]
        if re.match(r"<<<", body.lstrip()) or re.match(r"^\s*<<<.*>>>\s*$", last_line):
            # A page that opens on, or follows, a layer-marker line (an omitted
            # plate, a dropped zone): never glue text onto the marker, or the
            # marker stops matching ^...$ and the zone survives the drop.
            if chosen == "space":
                # The paragraph runs on under the markers (one work of two on the page): the decision
                # waits as its own block and is applied where the zone boundaries are joined.
                out_blocks.append(_JOIN)
            elif chosen and chosen != "para":
                errors.append(f"{boundary}: join decision cannot glue a layer marker")
            kind = "para"
        if blocks:
            first_block = blocks[0]
            rest_blocks = blocks[1:]
            tail = out_blocks[-1].rstrip()
            if kind == "hyphen":
                tail, inline_notes = _trailing_inline_notes(tail)
                m = re.search(r"-([*_]*)$", tail)
                if m:
                    closing = m.group(1)
                    tail = tail[:m.start()]
                else:
                    # A scan-adjudicated unprinted-hyphen join can still have
                    # page-local emphasis delimiters around the joined word.
                    m = re.search(r"([*_]+)$", tail)
                    closing = m.group(1) if m and first_block.lstrip().startswith(m.group(1)) else ""
                    if closing:
                        tail = tail[:-len(closing)]
                head = first_block.lstrip()
                if closing and head.startswith(closing):
                    head, closing = head[len(closing):], ""
                # An italic the foot closed after the hyphen (« ſacramen-* ») that the next page does not
                # reopen ends with the word: the closer goes after the completed word, never away
                # (Billuart IV, a stray star on the review page).
                if inline_notes or closing:
                    fragment = re.match(r"(?:[^\W\d_]|[\u0300-\u036f])+", head)
                    if fragment:
                        # A note anchored at the print's split belongs after the whole word.
                        head = head[:fragment.end()] + closing + inline_notes + head[fragment.end():]
                    else:
                        if inline_notes:
                            errors.append(f"{boundary}: inline-note hyphen needs a word continuation")
                        head = closing + inline_notes + head
                out_blocks[-1] = tail + head
            elif kind == "space":
                head = first_block.lstrip()
                # An italic that runs across the page break: the page's foot closes
                # it and the next page's head reopens it, because each page must
                # balance its own markers. Joined with a space, that leaves « * * »
                # in the middle of one italic — two spans where the print has one
                # (Leonine tome X: « assument* *pennas »). The two markers cancel.
                m = re.search(r"(?<![.:;!?])([*_])$", tail)
                if m and head.startswith(m.group(1)) and not head.startswith(m.group(1) * 2):
                    tail = tail[:-1]
                    head = head[1:]
                    report.append(f"{prev.name}->{page.name}: italic reopened across the break, joined into one span")
                out_blocks[-1] = tail + " " + head
            else:
                out_blocks[-1] = tail
                out_blocks.append(first_block.lstrip())
            if held_blocks:
                out_blocks.extend(held_blocks)
            if rest_blocks:
                out_blocks.extend(rest_blocks)
        elif held_blocks:
            out_blocks.extend(held_blocks)
        if prev.declared and prev.declared != kind:
            report.append(f"{boundary}: declared {prev.declared}, joined as {kind}")
            if strict_declared_joins:
                errors.append(f"{boundary}: declared {prev.declared}, inferred {kind}; adjudication required")
        prev = page
    out = "\n\n".join(out_blocks)
    if isinstance(join_decisions, dict):
        boundaries = {f"{a.name}->{b.name}" for a, b in zip(pages, pages[1:])}
        for boundary in join_decisions.keys() - boundaries:
            errors.append(f"unknown join decision boundary: {boundary}")
    if NOTE_CONTINUES in out:
        errors.append(f"{out.count(NOTE_CONTINUES)} {NOTE_CONTINUES} with no continuation on the next page")
    return out, report, errors


_GAP = "\x00GAP\x00"  # placeholder for one dropped zone span
_JOIN = "\x00JOIN\x00"  # an adjudicated 'space' join waiting at a zone boundary


def _gap_zones(text: str, zones: tuple[str, ...]) -> tuple[str, list[str], int]:
    """Replace each balanced marked span with a GAP placeholder line.

    Returns (text, zone names in order, dropped nonblank line count).
    Unbalanced markers are left in place for filter_layers to report.
    """
    markers = [(z, layer_zones._marker_re(z)) for z in zones]
    out: list[str] = []
    gaps: list[str] = []
    buf: list[str] = []
    open_name: str | None = None
    dropped = 0
    for line in text.split("\n"):
        hit = next(((z, m) for z, rx in markers if (m := rx.match(line))), None)
        if hit:
            if hit[1].group("kind"):  # close marker
                if open_name == hit[0]:
                    out.append(_GAP)
                    gaps.append(hit[0])
                    dropped += sum(1 for b in buf if b.strip())
                    buf, open_name = [], None
                else:  # stray close: leave it for filter_layers to report
                    out.extend(buf)
                    buf, open_name = [], None
                    out.append(line)
            elif open_name is None:
                open_name, buf = hit[0], [line]
            else:  # nested open: flush, leave it for filter_layers to report
                out.extend(buf)
                buf, open_name = [line], hit[0]
            continue
        if open_name is None:
            out.append(line)
        else:
            buf.append(line)
    out.extend(buf)  # unclosed span: left in place, reported downstream
    return "\n".join(out), gaps, dropped


def _join_gaps(text: str, gaps: list[str]) -> tuple[str, list[str]]:
    """Join the text around each dropped-zone placeholder with join_kind.

    A dropped zone is transparent: the neighbours join as if adjacent, so a
    sentence running across omitted plates stays one paragraph. Joins are
    reported; paragraph breaks stay breaks.
    """
    parts = text.split(_GAP)
    out = parts[0]
    report: list[str] = []
    forced = False
    for name, following in zip(gaps, parts[1:]):
        if following.strip() == _JOIN:
            forced = True
            continue
        kind = "space" if forced else join_kind(out, following)
        forced = False
        tail, head = out.rstrip(), following.lstrip()
        if kind == "hyphen":
            m = re.search(r"-([*_]*)$", tail)
            closing = m.group(1) if m else ""
            tail = tail[:m.start()] if m else tail
            if closing and head.startswith(closing):
                head = head[len(closing):]
            out = tail + head
            report.append(f"hyphen-joined across dropped {name}")
        elif kind == "space":
            out = tail + " " + head
            report.append(f"joined across dropped {name}")
        else:
            out = tail + "\n\n" + head
    return out, report


def drop_layers(text: str, zones: tuple[str, ...], keep: tuple[str, ...] = ()) -> tuple[str, list[str], list[str]]:
    """Drop marked zones; lines matching a ``keep`` pattern inside a zone are
    hoisted out in place. Returns (text, report, errors)."""
    if not zones:
        return text, [], (["a join decision at a layer marker needs the layers dropped"] if _JOIN in text else [])
    keep_res = [re.compile(k) for k in keep]
    hoisted: list[str] = []
    if keep_res:
        lines, open_name = [], None
        markers = [(z, layer_zones._marker_re(z)) for z in zones]
        for line in text.split("\n"):
            hit = next(((z, m) for z, rx in markers if (m := rx.match(line))), None)
            if hit:
                open_name = None if hit[1].group("kind") else hit[0]
                lines.append(line)
                continue
            if open_name:
                found = [m.group(0).strip() for rx in keep_res for m in rx.finditer(line)]
                if found:
                    # close the zone, emit the edition's words, reopen
                    lines += [f"<<<END {open_name}>>>", "", *found, "", f"<<<{open_name}>>>"]
                    hoisted += found
                    rest = line
                    for f in found:
                        rest = rest.replace(f, "")
                    if rest.strip():
                        lines.append(rest)
                    continue
            lines.append(line)
        text = "\n".join(lines)
    text, gaps, n_gap = _gap_zones(text, zones)
    # A zone that is kept is the edition's own text (one work of two printed on a page, the
    # other dropped): its markers are boundaries like a dropped zone's, so its text joins
    # across them by the same rule, and a run of boundaries is one.
    kept_marker = re.compile(r"(?m)^<<<(?:END )?(?!(?:%s)>>>)[A-Z][A-Z0-9-]*>>>[ \t]*$" % "|".join(map(re.escape, zones)))
    if kept_marker.search(text):
        text = re.sub(r"%s(?:\s*%s)+" % (_GAP, _GAP), _GAP, kept_marker.sub(_GAP, text))
        gaps = [", ".join(zones)] * text.count(_GAP)
    res = layer_zones.filter_layers(text, zones)
    errors = [f"layer markers: {u}" for u in res["unbalanced"]]
    report = [f"dropped {n_gap + len(res['dropped_nonblank'])} lines of {', '.join(zones)}"]
    report += [f"hoisted out of a dropped zone: {h[:70]}" for h in hoisted]
    kept = re.sub(r"\n{3,}", "\n\n", res["kept"])
    kept, joins = _join_gaps(kept, gaps)
    report += joins
    if _JOIN in kept:
        errors.append("a join decision at a layer marker met no zone boundary to join across")
    return kept, report, errors


def publish_rubrics(text: str) -> str:
    """Move an explicitly classified marginal rubric to its owning paragraph.

    Each rubric keeps its words and print order. A directly following
    R-NOTE editorial note explicitly belongs to that title and travels with it.
    Nested notes remain unsupported rather than guessing their attachment.
    """
    blocks = re.split(r"(\n\s*\n)", text)
    for index, block in enumerate(blocks):
        if RUBRIC not in block and RUBRIC_NOTE not in block:
            continue
        notes, i = [], 0
        while (i := block.find("^[", i)) >= 0:
            depth, end = 1, i + 2
            while end < len(block) and depth:
                depth += {"[": 1, "]": -1}.get(block[end], 0)
                end += 1
            note = block[i + 2:end - 1] if not depth else block[i + 2:]
            if RUBRIC in note:
                prefix = MARGINAL + RUBRIC
                if depth or not note.startswith(prefix) or "[" in note or "]" in note:
                    raise AssemblyError("rubric: incomplete, nested or misplaced role marker")
                title = note.removeprefix(prefix).strip()
                if title.count("*") % 2 or "⟦" in title or "⟧" in title:
                    raise AssemblyError("rubric: incomplete emphasis or unresolved marker")
                title = title.replace("*", "").strip().removesuffix(".").rstrip()
                if not title:
                    raise AssemblyError("rubric: empty title")
                if EDITOR_PREFIX.match(title):
                    raise AssemblyError("rubric: editorial note is not printed summary text")
                notes.append((i, end, title, ""))
            elif RUBRIC_NOTE in note:
                attached = note.removeprefix(RUBRIC_NOTE).lstrip()
                if (depth or not note.startswith(RUBRIC_NOTE) or "[" in note or "]" in note
                        or not EDITOR_PREFIX.match(attached) or not notes or notes[-1][1] != i):
                    raise AssemblyError("rubric: R-NOTE must directly follow its title and contain an editorial note")
                begin, _, title, attachments = notes[-1]
                notes[-1] = (begin, end, title, attachments + "^[" + attached + "]")
            i = end
        if not notes or block.count(RUBRIC) != len(notes):
            raise AssemblyError("rubric: misplaced role marker")
        body = block
        for begin, end, _, _ in reversed(notes):
            body = body[:begin] + body[end:]
        body = body.strip()
        if not body:
            raise AssemblyError("rubric: no owning paragraph body")
        numeral = re.match(r"\*\*(?:\d+|[IVXLCDM]+)[.]?\*\*(?=\s|\^\[|$)", body)
        at = numeral.end() if numeral else 0
        if numeral:
            # Notes anchored to the numeral must stay attached to it.
            while body.startswith("^[", at):
                depth, at = 1, at + 2
                while at < len(body) and depth:
                    depth += {"[": 1, "]": -1}.get(body[at], 0)
                    at += 1
                if depth:
                    raise AssemblyError("rubric: incomplete note anchored to paragraph numeral")
            while at < len(body) and body[at].isspace():
                at += 1
        prefix = body[:at].rstrip() + " " if at else ""
        titles = "".join(f"*{title}*{attachments}.— " for _, _, title, attachments in notes)
        blocks[index] = prefix + titles + body[at:]
    return "".join(blocks)


def renumber_footnotes(text: str, *, numbered_author_notes: bool = True, start: int = 0) -> str:
    counter = start

    def repl(m: re.Match) -> str:
        nonlocal counter
        counter += 1
        if "Editor's note" in m.group(0):
            return f"^[{counter}. Editor's note: "
        return f"^[{counter}. "

    # With unnumbered author notes, a leading numeral belongs to the citation.
    pattern = FN_ANY if numbered_author_notes else re.compile(r"\^\[(?:\d+\.\s*)?Editor's note:\s*")
    return pattern.sub(repl, text)


def load_edition_rules(path: Path):
    spec = importlib.util.spec_from_file_location(f"edition_rules_{abs(hash(str(path)))}", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    fn = getattr(mod, "edition", None) or getattr(mod, "apply", None)
    if fn is None:
        raise AssemblyError(f"{path}: defines neither edition(text) nor apply(text)")
    return fn


def _pdf_end(section: dict, structure: dict) -> int | None:
    """Return a section's inclusive end in the PDF-leaf coordinate system."""
    pdf_end = section.get("pdf_end")
    if isinstance(pdf_end, int):
        return pdf_end
    printed_end = section.get("printed_end")
    if isinstance(printed_end, int):
        offset = structure.get("printed_to_pdf_offset", 0)
        return printed_end + offset if isinstance(offset, int) else printed_end
    return None


def _letters(s: str) -> str:
    # ae/oe fold: the edition spells « caeli » where structure.json kept the print's « coeli », and
    # the title line stayed in the body (Correctorium art. 110, 2026-12-11)
    return re.sub(r"[ao]e", "e", re.sub(r"[^a-z]", "", s.lower().replace("ſ", "s").replace("æ", "ae").replace("œ", "oe")))


def split_sections(text: str, structure: dict,
                   last_page: int | None = None) -> tuple[dict[str, str], list[str]]:
    """Cut the text at heading lines matched to structure entries in order.
    Returns ({key: body}, errors). Round-trips by construction and by check.

    ``last_page``: the range's last page. A structure section after the last
    matched heading that ends before it lies wholly inside the range, so its
    heading should have been read: when none matched, the text past the last
    heading went to the wrong section (Alvarez IX-XII, 2026-10-30: one run over
    four books emitted Book IX's 23 sections and folded X-XII into the last)."""
    patterns = {t: re.compile(p, re.M) for t, p in (structure.get("headings") or {}).items()}
    body_starts = {t: re.compile(p, re.M) for t, p in (structure.get("body_starts") or {}).items()}
    if not patterns and not body_starts:
        raise AssemblyError("structure.json has no 'headings' or 'body_starts' patterns")
    # "no_heading": the print gives the section no heading of its own (a commentary that takes
    # articles 2 and 3 together under « ARTICVLVS II. & III. »): never matched, never skipped in error.
    ordered = [s for s in structure["sections"]
               if (s.get("type") in patterns or s.get("type") in body_starts) and not s.get("no_heading")]
    title_line = structure.get("title_line", False)
    heads = []
    for m in re.finditer(r"^.*$", text, re.M):
        line = m.group(0)
        typ = next((t for t, rx in patterns.items() if rx.match(line)), None)
        keep_body = typ is None
        if keep_body:
            typ = next((t for t, rx in body_starts.items() if rx.match(line)), None)
        if typ is None:
            continue
        # An unnumbered division starts at its body, without a printed heading to remove.
        end = m.start() if keep_body else m.end()
        if not keep_body and line.startswith("**"):
            # A page join can glue body text onto a bold heading's line
            # ("**Cap. XXII. ...** lationes ..."). The heading ends at its
            # closing "**"; anything after that is body and must stay in
            # the section, or it is silently lost from the assembly.
            # « **ARTICULUS III. *Quae sit…*** »: the closing run is « *** », the bold's
            # « ** » after the italic's « * »; cut after the whole run, or a « * » is left as body.
            close = re.compile(r"\*{2,}").search(line, 2)
            if close and line[close.end():].strip():
                end = m.start() + close.end()
        if title_line and not keep_body:
            # A page join can glue the next page's first paragraph onto the title's line
            # (« **MATERIA ET SUBIECTUM…** 1. Quia liber… », a lemma page whose heading
            # block ends the page): the title ends at its closing « ** » and what follows
            # it is body, which must stay in the section, not be swallowed with the title.
            t = re.match(r"\n\s*\n?(\*\*[^\n]+?\*\*(?!\*))[ \t]*", text[end:])
            # Never swallow a line that is itself a section heading or a body
            # start: it belongs to the next section, and removing it here both
            # duplicates it (the next head starts inside it) and breaks the
            # round-trip.
            own_headings = list(patterns.values()) + list(body_starts.values())
            if t and not any(rx.match(t.group(1)) for rx in own_headings):
                end += t.end()
        heads.append((m.start(), end, typ, line.strip()))
    errors: list[str] = []
    out: dict[str, str] = {}
    pieces: list[str] = []
    first = heads[0][0] if heads else len(text)
    pre = text[:first]
    pointer = 0
    if pre.strip():
        key = structure.get("pre")
        if not key:
            errors.append(f"{len(pre.split())} words before the first heading and no 'pre' section")
        else:
            out[key] = pre.strip()
            keys = [s["key"] for s in ordered]
            if key in keys:
                pointer = keys.index(key) + 1
    pieces.append(pre)
    for i, (start, end, typ, label) in enumerate(heads):
        found = next((j for j in range(pointer, len(ordered)) if ordered[j]["type"] == typ), None)
        if found is None:
            errors.append(f"no structure entry left for heading {label[:60]!r}")
            break
        if found > pointer and out:
            skipped = [s["key"] for s in ordered[pointer:found]]
            errors.append(f"heading {label[:60]!r} matched {ordered[found]['key']!r} but skips {skipped}")
        stop = heads[i + 1][0] if i + 1 < len(heads) else len(text)
        key = ordered[found]["key"]
        if title_line:
            # The line under the heading that is the section's own title is the heading's too,
            # however it is set: italic (« **SECTIO I.** » then « *Utrum…?* »), or plain where
            # the reader lost the print's bold (« **DISSERTATIO I.** » then « De Poenitentia… »).
            t = re.match(r"\s*([^\n]+?)[ \t]*(?=\n|$)", text[end:stop])
            if t and _letters(t.group(1)) == _letters(str(ordered[found].get("title") or "")):
                end += t.end()
        body = text[end:stop]
        pieces += [text[start:end], body]
        child = ordered[found + 1] if found + 1 < len(ordered) else None
        if (child and body.strip() and child.get("parent") == key
                and child["type"] == (structure.get("implicit_first") or {}).get(typ)):
            # The print gives the first child no heading of its own: the text
            # after the parent's heading is the child's (the parent is a node).
            key, pointer = child["key"], found + 2
        else:
            pointer = found + 1
            if not body.strip() and (typ in (structure.get("implicit_first") or {})
                                     or typ in (structure.get("node_types") or [])
                                     or ordered[found].get("node")):
                continue  # a parent that is only a node: its first child follows at once
        out[key] = (out[key] + "\n\n" if key in out else "") + body.strip()
    if last_page is not None:
        unmatched = [s["key"] for s in ordered[pointer:]
                     if _pdf_end(s, structure) is not None and _pdf_end(s, structure) < last_page]
        if unmatched:
            after = repr(ordered[pointer - 1]["key"]) if pointer else "the start"
            errors.append(f"{len(unmatched)} section(s) the structure puts inside the range "
                          f"(ending before p. {last_page}) matched no heading after {after}: "
                          f"{unmatched[:5]}{' ...' if len(unmatched) > 5 else ''}")
    if not errors and "".join(pieces) != text:
        errors.append("split does not round-trip: text lost or duplicated")
    return out, errors


def invariants(key: str, body: str, allow_open_tail: bool = False, *,
               non_prose: bool = False, language: str = "") -> list[str]:
    """Shape defects in one section's text. ``allow_open_tail`` suppresses
    TAIL-TERMINAL: the section is cut by the range, not by the print (see
    ``truncated_tail``)."""
    errs = []
    if not body.strip():
        errs.append(f"{key}: empty section")
    for label, rx in RESIDUE.items():
        n = len(rx.findall(body))
        if n:
            errs.append(f"{key}: {n} × {label}")
    for kind, at in check_markers.note_defects(body):
        errs.append(f"{key}: {kind} inline note near {body[max(0, at - 30):at + 40]!r}")
    for idx, kind, snip in seams.seam_violations(body, language=language):
        if kind == "TAIL-TERMINAL" and (allow_open_tail or (
                non_prose and snip.startswith("no sentence-terminal:"))):
            continue
        errs.append(f"{key}: seam {kind} at block {idx}: {snip[:90]!r}")
    return errs


def truncated_tail(sections: dict[str, str], structure: dict | None,
                   pages: list[Page]) -> str | None:
    """The last section key the range cuts in the middle, if any.

    Wave-by-wave reading assembles a growing prefix: the range then ends
    inside a section, and that section's text stops mid-sentence because the
    pages after it are not read yet — not because the print stops there. Two
    measured signals say so, and either is enough:

    - the range's last page declares ``joins-next: space`` or ``hyphen``: it
      hands its paragraph to a page the range does not have; and
    - the structure's ``printed_end`` for that section lies beyond the range's
      last page.

    At the end of a whole work neither holds, so the open-tail check is not
    weakened: a section that runs past the last read page is never the last
    section of the work.
    """
    if not sections or not pages:
        return None
    last = max(pages, key=lambda p: p.n)
    key = list(sections)[-1]
    if (last.declared or "").strip().lower() in ("space", "hyphen"):
        return key
    if structure:
        by_key = {s["key"]: s for s in structure.get("sections", []) if "key" in s}
        end = _pdf_end(by_key.get(key, {}), structure)
        if end is not None and end > last.n:
            return key
    return None


@dataclass
class Assembly:
    sections: dict[str, str]
    pages: list[Page]
    report: list[str]
    errors: list[str]
    # the last section the range cut in the middle, whose open tail is not a
    # defect (None when the range ends where the structure says a section ends)
    truncated_tail: str | None = None


def assemble(pages: list[Page], *, structure: dict | None = None, zones: tuple[str, ...] = (),
             keep: tuple[str, ...] = (), edition=None, duplets: bool = False,
             numbered_author_notes: bool = True, join_decisions: dict | None = None,
             strict_declared_joins: bool = False) -> Assembly:
    non_prose = set()
    for section in (structure or {}).get("sections", []):
        declared = section.get("non_prose", False)
        if not isinstance(declared, bool):
            raise AssemblyError(f"{section.get('key')}: non_prose must be a boolean")
        if declared:
            non_prose.add(section["key"])
    text, report, errors = join_pages(
        pages, duplets=duplets, join_decisions=join_decisions,
        strict_declared_joins=strict_declared_joins,
    )
    text, r, e = drop_layers(text, zones, keep)
    report += r
    errors += e
    if edition is not None:
        text = edition(text)
    text = re.sub(r"(?m)([ \t]+)\n", lambda m: m[0] if m[1].endswith("  ") else "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip() + "\n"
    if structure:
        sections, e = split_sections(text, structure,
                                     last_page=max(p.n for p in pages) if pages else None)
        errors += e
    else:
        sections = {"assembled": text.strip()}
    cut = truncated_tail(sections, structure, pages)
    note_count = 0
    section_meta = {s["key"]: s for s in (structure or {}).get("sections", [])}
    emitted_keys = list(sections)
    work = None
    for index, (key, body) in enumerate(sections.items()):
        if (now := section_meta.get(key, {}).get("work")) != work:
            work, note_count = now, 0  # one job, two works: each work's notes start at 1
        try:
            body = publish_rubrics(body)
        except AssemblyError as exc:
            errors.append(f"{key}: {exc}")
        # Renumber while a marginal note still carries its mark: a margin note is never a
        # numbered footnote, and its leading numeral (« ^[⟦M⟧ 12. Cf. …] ») is the citation's.
        body = renumber_footnotes(body, numbered_author_notes=numbered_author_notes, start=note_count)
        note_count += len(FN_ANY.findall(body)) if numbered_author_notes else len(
            re.findall(r"\^\[\d+\. Editor's note: ", body))
        body = re.sub(r"\^\[" + MARGINAL + r"\s*", "^[", body)
        sections[key] = body
        if key in non_prose:
            report.append(f"{key}: declared non-prose; no sentence-terminal stop required")
        child = emitted_keys[index + 1] if index + 1 < len(emitted_keys) else None
        has_child = any(s.get("parent") == key for s in section_meta.values())
        if not body.strip() and has_child:
            continue  # node-only parent section (e.g. a single-article quaestio)
        introduces_child = (body.rstrip().endswith((":", ",")) and child is not None
                            and section_meta.get(child, {}).get("parent") == key)
        errors += invariants(key, body, allow_open_tail=(key == cut or introduces_child),
                             non_prose=key in non_prose, language=(structure or {}).get("language", ""))
    return Assembly(sections, pages, report, errors, cut)


SEAM_ERROR = re.compile(r"(?P<key>\S+): seam (?P<kind>\S+) at block (?P<i>\d+): (?P<snip>.*)", re.S)


def seam_finding(error: str, language: str = "la") -> str | None:
    """An assembler seam refusal in preflight's words: the ``finding`` a seams waiver names."""
    m = SEAM_ERROR.fullmatch(error)
    return f"{m['key']} [{language}] block {int(m['i']) + 1}: {m['kind']}: {m['snip']}" if m else None


def _waive_seams(errors: list[str], waivers_path: Path) -> list[str]:
    """Drop the seam refusals ``preflight-waivers.json`` waives (gate ``seams``, with a reason):
    the assembler and preflight honour one record."""
    try:
        rows = json.loads(waivers_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return errors
    waived = {seams.waiver_key(re.sub(r" \[[^\]]*\] block", " [la] block", w.get("finding", ""))) for w in rows
              if isinstance(w, dict) and w.get("gate") == "seams" and str(w.get("reason", "")).strip()}
    kept = [e for e in errors if seams.waiver_key(seam_finding(e) or e) not in waived]
    for e in errors:
        if e not in kept:
            print(f"   waived ({waivers_path.name}): {e}")
    return kept


def parse_range(spec: str) -> tuple[int, int]:
    a, _, b = spec.partition("-")
    return int(a), int(b or a)


def parse_skipped_pages(specs: list[str] | None, first: int, last: int) -> set[int]:
    """Expand explicitly excluded page numbers/ranges, bounded by the build range."""
    skipped: set[int] = set()
    for spec in specs or []:
        try:
            start, end = parse_range(spec)
        except ValueError as exc:
            raise AssemblyError(f"invalid skipped page range {spec!r}") from exc
        if start > end or start < first or end > last:
            raise AssemblyError(
                f"skipped page range {spec!r} must be ordered and inside {first}-{last}"
            )
        skipped.update(range(start, end + 1))
    return skipped


def main(
    pages: Annotated[str, typer.Option(help="Page path pattern over n, e.g. 'transcription/pg-{n:03d}.md'")],
    range_: Annotated[str, typer.Option("--range", help="First-last page number, e.g. 12-85")],
    out_dir: Annotated[Path, typer.Option(help="Directory for section files and ASSEMBLY.json")],
    skip_range: Annotated[list[str] | None, typer.Option("--skip-range", help="Page number/range deliberately excluded from this build (repeatable)")] = None,
    structure: Annotated[Path | None, typer.Option(help="structure.json (TOC with heading patterns)")] = None,
    edition_rules: Annotated[Path | None, typer.Option(help="Python file exposing edition(text)")] = None,
    drop_layer: Annotated[list[str], typer.Option(help="Zone name to drop (repeatable)")] = None,
    keep: Annotated[list[str], typer.Option(help="Regex of edition text to hoist out of dropped zones")] = None,
    seam_duplets: Annotated[bool, typer.Option(help="Drop a fragment repeated across a page break")] = False,
    unnumbered_author_notes: Annotated[bool, typer.Option(help="Preserve leading citation numerals; renumber only editor notes")] = False,
    no_wrap_check: Annotated[bool, typer.Option(help="Skip the hard-wrap check (verse, tables)")] = False,
    join_decisions: Annotated[Path | None, typer.Option(help="Hash-bound scan join decisions overriding inferred joins")] = None,
    strict_declared_joins: Annotated[bool, typer.Option("--strict-declared-joins", help="Refuse any page boundary whose reader-declared joins-next differs from the inferred join")] = False,
    record_name: Annotated[str, typer.Option("--record", help="Assembly record filename under out_dir (default: ASSEMBLY.json)")] = "ASSEMBLY.json",
):
    """Assemble page files into section texts; refuse on any seam or shape defect."""
    first, last = parse_range(range_)
    errors = []
    try:
        skipped = parse_skipped_pages(skip_range, first, last)
    except AssemblyError as exc:
        skipped = set()
        errors.append(str(exc))
    found, missing = page_paths(pages, first, last, skipped)
    errors.extend(f"missing page {n}: {pages.format(n=n)}" for n in missing)
    loaded = []
    for n, p in found:
        page, problems = load_page(p, n, check_wrap=not no_wrap_check)
        loaded.append(page)
        errors += problems
    if not loaded:
        errors.append("no page files in range")
    result = None
    decisions = None
    if join_decisions is not None:
        try:
            decisions = json.loads(join_decisions.read_text(encoding="utf-8"))
            if not isinstance(decisions, dict):
                errors.append("join decisions must be an object keyed by page boundary")
        except (OSError, json.JSONDecodeError) as exc:
            errors.append(f"invalid join decisions: {exc}")
    if not errors:
        try:
            result = assemble(
                loaded,
                structure=json.loads(structure.read_text(encoding="utf-8")) if structure else None,
                zones=tuple(drop_layer or ()), keep=tuple(keep or ()),
                edition=load_edition_rules(edition_rules) if edition_rules else None,
                duplets=seam_duplets, numbered_author_notes=not unnumbered_author_notes,
                join_decisions=decisions, strict_declared_joins=strict_declared_joins)
        except AssemblyError as exc:
            errors.append(str(exc))
        else:
            errors += result.errors
    if result:
        for line in result.report:
            print("  ", line)
        for page in result.pages:
            for note in page.notes:
                print(f"   note {page.name}: {note[:110]}")
    errors = _waive_seams(errors, out_dir.parent / "preflight-waivers.json")
    if errors:
        print(f"ASSEMBLY REFUSED: {len(errors)} problem(s)")
        for e in errors:
            print("  ", e)
            if f := seam_finding(e):
                # a seam the print itself makes (a sentence run into the next heading) is
                # waived once, for this gate and preflight's, with what the print shows
                print(f"      the print's own? waive in preflight-waivers.json: "
                      f"{json.dumps({'gate': 'seams', 'finding': f, 'reason': '<what the scan shows>'}, ensure_ascii=False)}")
        raise typer.Exit(1)
    out_dir.mkdir(parents=True, exist_ok=True)
    for key, body in result.sections.items():
        (out_dir / f"{key}.md").write_text(body.strip() + "\n", encoding="utf-8")
    record = {
        "pages": [{"name": p.name, "path": str(p.path), "sha256": p.sha256} for p in result.pages],
        **({"skipped_pages": sorted(skipped)} if skipped else {}),
        "sections": {k: {"words": len(v.split()),
                         "sha256": hashlib.sha256(v.strip().encode("utf-8")).hexdigest()}
                     for k, v in result.sections.items()},
        "report": result.report,
        "drop_layers": list(drop_layer or ()),
    }
    if result.truncated_tail:
        record["truncated_tail"] = result.truncated_tail
    if join_decisions is not None:
        record["join_decisions"] = decisions
    (out_dir / record_name).write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n",
                                       encoding="utf-8")
    words = sum(s["words"] for s in record["sections"].values())
    print(f"assembled {len(result.pages)} pages -> {len(result.sections)} section(s), {words} words -> {out_dir}")
    if skipped:
        print(f"skipped {len(skipped)} explicitly excluded page(s)")
    if result.truncated_tail:
        print(f"note: the range ends inside '{result.truncated_tail}': its open tail is "
              f"the range's edge (its last page hands the text on, or the structure "
              f"puts the section's end beyond page {max(p.n for p in result.pages)})")


app = typer.Typer(add_completion=False)
app.command()(main)


if __name__ == "__main__":
    app()
