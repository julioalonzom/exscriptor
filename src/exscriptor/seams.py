#!/usr/bin/env python3
"""Paragraph-seam gate: paragraphs wrongly split or cut at a page seam.

A page-file pipeline joins pages mechanically, and the joins that go wrong
look like ordinary paragraphs to every count-based check. This module names
them.

Blocking violations (``seam_violations``; stage nothing until there are 0):

  1. LOWER-START : a non-list, non-heading paragraph starts with a lowercase
     letter (a continuation that was split off, or a miscapitalization).
  2. PAIR-SEAM   : paragraph i does not end with a sentence terminal AND the
     next paragraph (non-list) starts lowercase: one paragraph, split in two.
  3. TAIL-TERMINAL: the LAST paragraph does not end a sentence (or ends in a
     hyphen or an abbreviation such as ``etc.``): the text stops mid-sentence,
     so the next page was not transcribed or a chunk boundary cut it.
  4. NOTE-END (``note_violations``): an inline footnote body does not end
     with a terminal (or a non-Latin-script letter): the note was cut in
     half, usually a note continuing on the next page whose second half
     was parsed as body text.

Lists, structural headings, short bold title lines and colonic lead-ins
(``...las siguientes:``) are exempt; a trailing inline footnote is stripped
before the terminal check.

The strict audit (``paragraph_boundary_findings``, ``--boundary-audit``)
surfaces EVERY lowercase start and EVERY non-terminal ending, each bound to the
paragraph's sha256. A finding passes only with a disposition naming that hash
and a reason, so a disposition cannot outlive an edit to its paragraph.

Usage:

    python3 -m exscriptor.seams FILE [FILE ...]
    python3 -m exscriptor.seams --boundary-audit --dispositions d.json FILE

Dispositions JSON: ``[{"kind": "LOWER-START", "paragraph_sha256": "...",
"reason": "..."}]``. Exits 1 on any unresolved violation.
"""
from __future__ import annotations
import hashlib
import json
import re
import unicodedata
from pathlib import Path

import typer
from typing_extensions import Annotated

# A sentence may end inside emphasis or a quotation: `…Anno Domini 1585.*`.
_TERMINAL = re.compile(r"[.!?…][\s'\"”’»)\]*_]*$")
_FN = re.compile(r"\^\[[^\]]*\]\s*$")
# A citation's target (« [[Rom. 5, 12|epistula-ad-romanos:5:12]] ») is apparatus,
# not text: the reader shows the display only, and every seam rule must read the
# block as the reader does.
def _link_display(text: str) -> str:
    from exscriptor.alignment import link_display  # one parser; alignment imports nothing of this module's
    return link_display(text)


def _strip_trailing_note(text: str) -> str:
    """The block without a trailing inline note, honouring brackets inside it
    (« …est*.^[II Cor. III, 5.] »); the older regex stopped at the first «]»."""
    stripped = text.rstrip()
    if not stripped.endswith("]"):
        return stripped
    depth = 0
    for i in range(len(stripped) - 1, -1, -1):
        if stripped[i] == "]":
            depth += 1
        elif stripped[i] == "[":
            depth -= 1
            if depth == 0:
                if i > 0 and stripped[i - 1] == "^":
                    return stripped[:i - 1].rstrip()
                return stripped
    return stripped
# A footnote *definition* block (`[^4]:	*I. Cor.* 14, 38; vgl. …`) is the
# print's apparatus, not prose: its body legitimately opens with a lower-case
# lemma, a Greek term or a bare citation, and it takes no part in the
# paragraph flow the seam gate measures. Skipped like an inline `^[…]` note.
_NOTE_DEF = re.compile(r"^\[\^[^\]\n]+\]:")
_COLON = re.compile(r":\s*$")
# A block that ends on a word that cannot end a sentence was cut mid-sentence,
# whatever the next block opens with: « infert, quod || Mysterium … » (Bañez
# Ia, 1934 print, a blank line at the column change). Latin, English, Spanish.
_HANGING = re.compile(
    r"(?:^|[\s,(])(?:quod|quia|quoniam|et|ut|sed|nam|enim|cum|si|vel|aut|ac|atque|nec|neque|"
    r"that|and|the|of|which|que|y|de|el|la|los|las|porque)\s*$", re.I)
_LIST = re.compile(
    # Numeric items include lettered sub-items such as `241 a.` / `241 b.`.
    # Ordinal labels include masculine `1º`, feminine `1ª` (Merkelbach numbers
    # his points and sub-points `1ª est prudentia`), and superscript forms
    # handled in _first_letter.
    r"^\s*\*{0,2}(?:\d+[.)]|\d+\s+[a-z][.)]|\d+[°ºª]\*{0,2}(?:\.|\s)|[a-z]\*{0,2}\)|[α-ω]{1,2}\*{0,2}\)|[ivxlcdm]+\)|\((?:[ivxlcdm]+|[a-z]|\d+)\)\s|[•\-\u2013\u2014·]\s|"
    r"(?:Primero|Segundo|Tercero|Cuarto|Quinto)\s*[:.]|"
    # Scholastic reply labels: `ad 2. Deus Israel…`, `ad b) dist.: …`.
    r"ad\s+(?:\d+|[a-z])\*{0,2}[.)]|"
    r"\*{1,2}\s)")
# A leading ellipsis marks a DELIBERATE mid-phrase continuation (the print's
# dot-glyph convention in Felder's intro, pp. 2-3: '…de Deo rebusque
# divinis.'), not an accidental seam split — exempt from lowercase-start.
# « …considerantur. Nam || a) … » : a sentence that runs into its list
_FIRST_ITEM = re.compile(r"^\s*\*{0,2}(?:1[.)ºª]|[aα]\))")
_ELLIPSIS = re.compile(r"^\s*…")
# A block that OPENS a quotation carries the printed paragraph boundary in the
# mark: Merkelbach sets a syllogism's premises as indented lines each opening
# « (p. 97: '« Quod, omnibus … licitum.' / '« Atqui … prohibita :' / '« certum
# enim est …'), so the third premise starts lowercase although the sentence
# runs on. Like a list label, the « is the boundary the words do not state; it
# is exempt from the lowercase-start screens in both their strict and their
# refusing form. ASCII '"' is NOT exempt: a block starting '"novam"' is a
# lowercase start whose first character happens to be a quote.
# The English translation sets the same mark as “ (house style: English quotation marks), so a
# translated premise carries its boundary the same way (Scotus quotes, 2026-11-30).
_QUOTE_OPEN = re.compile(r"^\s*[«“]")
# A block that OPENS with an italic lemma (`*providentia* est «ratio…»`, a
# term-by-term gloss) carries its boundary in the italics, like a list label:
# exempt from both lowercase-start screens.
# A block that opens with a bare citation (`1 q. 23 de praedestinatione …`,
# the print's `S. Theol.` left implicit) starts lowercase on the letter `q`.
_CITE_OPEN = re.compile(r"^\s*\d+\s+q\.\s*\d")
# An italic run-in summary (`*impugnatur*.— Opinio…`, a marginal rubric the
# print sets lowercase) carries its boundary in the italics and the dash too.
_TERM_OPEN = re.compile(r"^\s*\*[^*\n]{1,80}\*(?:\s+\w|[.:]?\s*[—–])")
# Superscript ordinal marks: the Latin ordinals a print writes after a figure
# — '1ᵐ', '3ⁱᵒ', '1ª', '2º', and Merkelbach's '1ᵘˢ est consiliari' (primus,
# secundus). Letters by Unicode, but list labels in prose. The modifier-letter
# blocks (U+02B0-02FF spacing modifiers, U+1D00-1DBF phonetic extensions,
# U+2070-209F super/subscripts) are all of them list marks after a digit.
_ORDINAL_MARK = re.compile(r"[ªº\u02B0-\u02FF\u1D00-\u1DBF\u2070-\u209F]")
_ENGLISH_ORDINAL = re.compile(r"^[\W_]*\d+(st|nd|rd|th)\b")
_STRUCT = re.compile(r"^\*{1,2}(?:SECCION|CAPITULO|EP[IÍ]LOGO|PR[OÓ]LOGO)", re.I)
_SHORT_BOLD = re.compile(
    r"^\*{1,2}[0-9IVXa-zA-ZÁÉÍÓÚÜÑáéíóúüñ\s.,;:\"'«»()\-\u2014\u2013]+\*{1,2}$")


def _heading(b: str) -> bool:
    return (bool(re.match(r"^\s*#{1,6}\s", b)) or bool(_STRUCT.match(b))
            or bool(b.startswith("*") and len(b) < 130
                    and (_SHORT_BOLD.match(b) or
                         (b.startswith("*") and b.endswith("*") and
                          not b.startswith("**")))))


def is_list_label(line: str) -> bool:
    """True when a block OPENS with a list label rather than with prose.

    A page file records no indents, so the print's own item start has to be
    recognised from the label: `a) opinio aliquando vocatur dubium late dictum`
    begins a real item even when the sentence before it runs on
    (`…ideo` / `a) …`), and so does `1ᵘˢ est *consiliari*`. Consumers that
    must not treat such a start as a mid-sentence line break (the hard-wrap
    screen) ask this instead of re-deriving the label set.
    """
    if _LIST.match(line):
        return True
    # Superscript ordinals (Merkelbach's '1ᵘˢ', '1ᵐ') are in _ORDINAL_MARK,
    # not in _LIST's '°ºª' class: a digit followed by one is a label.
    head = line.lstrip()[:4]
    return any(c.isdigit() for c in head) and bool(_ORDINAL_MARK.search(head))


def _first_letter(s: str) -> str:
    """First alphabetic character of a block, skipping leading quotes,
    brackets, dashes, bold markers, etc. The lowercase-start checks must
    look at the first LETTER: a block starting with '\"novam\"' is a
    lowercase start even though its first char is a quote. A superscript
    ordinal after a digit ('1ᵐ *Testimonium*', '3ⁱᵒ. Deus') is a list label,
    not a lowercase letter."""
    if _ENGLISH_ORDINAL.match(s):
        # an English list label: '1st *Testimony*', '*5th Testimony:*'
        return ""
    after_digit = False
    marked = False
    for c in s:
        if c.isdigit():
            after_digit = True
            marked = False
        elif after_digit and _ORDINAL_MARK.match(c):
            marked = True
        elif c.isalpha():
            return "" if marked else c
        elif marked and c in ".,;:*)\u2014\u2013 \t":
            return ""
        else:
            after_digit = False
            marked = False
    return ""


def _nterm(b: str) -> bool:
    strip = (_strip_trailing_note(b).strip() or b)
    strip = re.sub(r"\s*[—–]+\s*$", "", strip)
    # Latin abbreviations are not sentence terminals (e. g. / i. e. / v. g.
    # / sc. / scil. / etc.) — a block ending in one is mid-sentence. The
    # corpus spells 'e. g.' with a space between the letters, and 'etc.' as the
    # edition's expansion 'et cetera' (expand, BUILTIN_ABBREVIATIONS).
    strip = re.sub(r"\b(?:e\. ?g\.|i\. ?e\.|v\. ?g\.|sc\.|scil\.|etc\.|et ca?etera)\s*$", "", strip)
    if _COLON.search(strip):
        return True          # colonic lead-in is a legitimate non-terminal end
    return bool(_TERMINAL.search(strip))


# 'et cetera' is expand's built-in expansion of the print's 'etc.' (BUILTIN_ABBREVIATIONS):
# a block ending there ends where 'etc.' ends.
_ETC_END = re.compile(r"\b(?:etc\.|et ca?etera)\s*$")


def _ends_on_etc(strip: str) -> bool:
    """The block ends in 'etc.' or its expansion, inside emphasis or a closing quote."""
    return bool(_ETC_END.search(re.sub(r"[*_\"'”’») \]]+$", "", strip).rstrip()))


def _closes_on_etc(block: str, nxt: str | None) -> bool:
    """A paragraph that ends 'ergo etc.' and is followed by a block starting
    with a capital is complete: the author broke the paragraph there. A page
    seam cut mid-sentence continues in lower case, which stays flagged."""
    if not nxt or not _ends_on_etc(_strip_trailing_note(block).strip() or block):
        return False
    first = _first_letter(nxt)
    return bool(first) and first.isupper()


# Two print conventions that end a complete note without a terminal: a margin label set as
# a note (« Divisio summae », Torquemada: 2,147 waivers), at most six words opening in a
# capital; and a citation ending on its number (« art. 2 », « Pa VII, 100b »). A note cut in
# two ends on a comma or mid-clause, and stays flagged.
_LABEL_NOTE = re.compile(r"^[*_\s]*[A-ZÀ-Ý][^,;:\n]*$(?<![,;])")
# (arabic, or a capital roman after « capítulo », « Luc. » or a comma: « chapter VI », « Matth. IX, XII »)
_CITATION_END = re.compile(r"\d+[a-z]?$|\b[IVXL]{2,}$|(?:[.,]|\bchapter|\bcapítulo|\bbook|\blibro) [IVX]$")

def _note_end_ok(body: str) -> bool:
    """A footnote body is complete when it ends in a sentence terminal
    (possibly inside emphasis/quotes), or in a non-Latin-script letter
    (Greek/Hebrew/Syriac quotations carry no terminal punctuation).
    A body ending in a comma, a conjunction or a lowercase Latin word was
    cut in half: the rest of the note was parsed as body text."""
    strip = body.strip()
    strip = re.sub(r"[\*\_»\"'’”“„‘‚‹\)\]]+$", "", strip).rstrip()  # German closes with “
    if not strip:
        return True
    if (_LABEL_NOTE.match(strip) and len(strip.split()) <= 6) or _CITATION_END.search(strip):
        return True
    if _TERMINAL.search(strip) or strip.endswith(":") or strip.endswith(";"):
        return True
    last = strip[-1]
    while len(strip) > 1 and not last.isalpha():
        # a trailing vowel point or other combining mark belongs to the
        # letter before it (Hebrew pointings end many notes)
        if unicodedata.category(last) not in ("Mn", "Me"):
            break
        strip = strip[:-1]
        last = strip[-1]
    return last.isalpha() and not last.isascii()


_OPEN_NOTE = re.compile(r"\^\[(?:\d+\.\s*)?")


def _note_bodies(block: str):
    """Yield footnote bodies, honouring nested [...] brackets."""
    for m in _OPEN_NOTE.finditer(block):
        depth = 1
        i = m.end()
        while i < len(block) and depth:
            if block[i] == "[":
                depth += 1
            elif block[i] == "]":
                depth -= 1
            i += 1
        if depth == 0:
            yield block[m.end():i - 1]


def note_violations(text: str):
    """Flag inline footnotes whose body does not end (NOTE-END).

    Catches the classic cut-note: a note starting on one page and
    continuing on the next whose second half was parsed as body text,
    leaving the first half ending mid-sentence. Only closed notes are
    examined; unclosed ones belong to the expand layer.
    Returns [(block_index, "NOTE-END", snippet)]."""
    text = _link_display(text)
    out = []
    blocks = [x.strip() for x in text.split("\n\n") if x.strip()]
    for i, b in enumerate(blocks):
        if _LIST.match(b) or _heading(b):
            continue
        for body in _note_bodies(b):
            if not _note_end_ok(body):
                out.append((i, "NOTE-END", f"note ends {body[-40:]!r}"))
    return out


def _markdown_table(block: str) -> bool:
    """Recognize a complete Markdown pipe table as a non-prose block."""
    lines = block.splitlines()
    if len(lines) < 2 or not all(line.strip().startswith("|") and line.strip().endswith("|") for line in lines):
        return False
    cells = lines[1].strip()[1:-1].split("|")
    return bool(cells) and all(re.fullmatch(r":?-{3,}:?", cell.strip()) for cell in cells)


def _attribution_line(prev: str, b: str) -> bool:
    """A short sentence under a bold name is the print's attribution, set on
    its own line and lowercase by the author's usage: `**LUDOVICUS MOLINA**`
    then `e Societate Iesu.` (a dedication signature). Only a short block
    that ends a sentence, right after a bold line, is exempt."""
    return (prev.startswith("**") and _SHORT_BOLD.match(prev) is not None
            and len(b.split()) <= 6 and b.endswith("."))


# Greek editions do not capitalize a sentence's first word, and Greek ends a
# question with « ; » (U+003B or U+037E) and pauses with « · »: the lower-case
# tests do not apply, and those marks end a block (live audit 2026-12-05:
# 1,588 of 3,635 LOWER-START findings were Greek, all legitimate).
_GREEK_END = re.compile(r"[;;··][\s'\"”’»)\]*_]*$")
# A blockquote that continues the sentence before it (« …inquit, » then
# « > nemo promittat… »): the « > » carries the boundary, as « « » does.
_BLOCKQUOTE = re.compile(r"^\s*>")
# A citation cut at the book's abbreviation: « …ad Eph. || I, 11 » (live in eight works, 2026-12-19).
_BOOK_END = re.compile(r"\b(?:Eph|Rom|Io|Ioan|Matth|Psal|Tim|Dan|Cor|Luc|Marc|Act|Heb|Gal|Phil)\.$")
_LOCUS_START = re.compile(r"^(?:[IVXL]+[.,]\s*\d|\d+\s*[,:|]\s*\d|[IVXL]+\|)")


# A reference-number milestone (« {{89b23}} », Bekker's or Stephanus's) is markup, not a word: its letter is
# no lower-case start (live audit 2026-12-14: 553 false seams on four Aristotle works after the Bekker rollout)
_MILESTONE = re.compile(r"\{\{[^{}\n]*\}\}")


# a « [[ » with no « ]] » after it (« ^[[essentiae]] … » is a note opening on a bracket, not a link)
_OPEN_LINK = re.compile(r"(?<!\^)\[\[(?:(?!\]\]).)*$", re.S)


def _cut_mid_citation(text: str):
    """A link or a book-and-locus citation that runs over a paragraph break."""
    blocks = [x.strip() for x in _MILESTONE.sub("", text).split("\n\n")
              if x.strip() and not x.strip().startswith("^[")]
    for i, (b, nxt) in enumerate(zip(blocks, blocks[1:])):
        if _OPEN_LINK.search(b) or (
                _BOOK_END.search(_link_display(b)) and _LOCUS_START.match(_link_display(nxt))):
            yield i, "PAIR-SEAM", f"{b[-40:]} || {nxt[:40]}"


def seam_violations(text: str, *, has_children: bool = False, language: str = ""):
    cuts = list(_cut_mid_citation(text))
    text = _MILESTONE.sub("", _link_display(text))
    blocks = [x.strip() for x in text.split("\n\n")
              if x.strip() and not x.strip().startswith("^[")]
    greek = language.startswith("grc")
    out = []
    for i, b in enumerate(blocks):
        if not b or _heading(b) or _markdown_table(b) or _NOTE_DEF.match(b):
            continue
        # a list item cut on a conjunction is cut too (« **10.** …probatur. Et || Probari », Scotus)
        if _LIST.match(b):
            if i + 1 < len(blocks) and not _nterm(b) and _HANGING.search(_strip_trailing_note(b).strip() or b) \
                    and not _heading(blocks[i + 1]) and not _FIRST_ITEM.match(blocks[i + 1]) \
                    and not blocks[i + 1].startswith("<!--") and not (greek and _GREEK_END.search(b)):
                out.append((i, "PAIR-SEAM", f"{b[-40:]} || {blocks[i + 1][:40]}"))
            continue
        # 1) lower-start
        fl = _first_letter(b)
        if fl and fl.islower() and not greek and not _ELLIPSIS.match(b) and not _QUOTE_OPEN.match(b) \
                and not _TERM_OPEN.match(b) and not _CITE_OPEN.match(b) \
                and not _BLOCKQUOTE.match(b) \
                and not _attribution_line(blocks[i - 1] if i else "", b):
            out.append((i, "LOWER-START", b[:80]))
            continue
        # 2) pair-seam: this block doesn't end with a terminal, next starts lowercase
        if i + 1 < len(blocks) and not _nterm(b) and not (greek and _GREEK_END.search(b)):
            nxt = blocks[i + 1]
            nfl = _first_letter(nxt) if nxt else ""
            if _markdown_table(nxt):
                out.append((i, "PAIR-SEAM", f"{b[-40:]} || table"))
                continue
            if nxt and not _heading(nxt) and _HANGING.search(_strip_trailing_note(b).strip() or b):
                out.append((i, "PAIR-SEAM", f"{b[-40:]} || {nxt[:40]}"))
                continue
            if nxt and nfl and nfl.islower() and not greek and not _ELLIPSIS.match(nxt) \
                    and not _BLOCKQUOTE.match(nxt) \
                    and not _LIST.match(nxt) and not _heading(nxt) and not _markdown_table(nxt) \
                    and not _QUOTE_OPEN.match(nxt) and not _TERM_OPEN.match(nxt) and not _CITE_OPEN.match(nxt):
                out.append((i, "PAIR-SEAM", f"{b[-40:]} || {nxt[:40]}"))
    # 3) tail-terminal: the last block must end a sentence (unless heading/list,
    #    or a parent section's transitional lead-in ending in ':' or ',' before its first child)
    if blocks:
        last = blocks[-1]
        if not _LIST.match(last) and not _heading(last) and not _markdown_table(last):
            strip = _strip_trailing_note(last).strip() or last
            if _nterm(strip):
                strip = re.sub(r"\s*[—–]+\s*$", "", strip)
            if strip.endswith("-"):
                out.append((len(blocks) - 1, "TAIL-TERMINAL",
                            f"ends with hyphen: {strip[-60:]}"))
            elif not (_TERMINAL.search(strip) or _ends_on_etc(strip)) \
                    and not (greek and _GREEK_END.search(strip)) \
                    and not (has_children and re.search(r"[:,][\"'”’»\)\]]*$", strip)):
                out.append((len(blocks) - 1, "TAIL-TERMINAL",
                            f"no sentence-terminal: {strip[-60:]}"))
    seen = {i for i, k, _ in out if k == "PAIR-SEAM"}
    return out + [c for c in cuts if c[0] not in seen]


def paragraph_boundary_findings(text: str):
    """Strict staging audit: surface every lowercase start and every
    non-terminal prose-block ending. Findings require correction or an exact,
    reasoned disposition; they are not all automatic defects.
    """
    text = _link_display(text)
    blocks = [x.strip() for x in text.split("\n\n")
              if x.strip() and not x.strip().startswith("^[")]
    out = []
    for i, block in enumerate(blocks):
        if _LIST.match(block) or _heading(block) or _markdown_table(block) or _NOTE_DEF.match(block):
            continue
        first = _first_letter(block)
        digest = hashlib.sha256(block.encode("utf-8")).hexdigest()
        if first and first.islower() and not _ELLIPSIS.match(block) \
                and not _QUOTE_OPEN.match(block) and not _TERM_OPEN.match(block) \
                and not _CITE_OPEN.match(block):
            out.append({"index": i, "kind": "LOWER-START", "sha256": digest,
                        "snippet": block[:100]})
        if i + 1 < len(blocks) and not _nterm(block) \
                and not _closes_on_etc(block, blocks[i + 1]) \
                and not (_QUOTE_OPEN.match(block) and _QUOTE_OPEN.match(blocks[i + 1])):
            # A run of «-opening blocks is the print's own display (a syllogism
            # whose premises end ':' / ';' and continue one into the next): the
            # boundary is the mark's, so the non-terminal end is the print's
            # too and needs no disposition.
            out.append({"index": i, "kind": "NONTERMINAL-END", "sha256": digest,
                        "snippet": f"{block[-60:]} || {blocks[i + 1][:60]}"})
        elif i + 1 == len(blocks) and not _nterm(block):
            out.append({"index": i, "kind": "NONTERMINAL-END", "sha256": digest,
                        "snippet": block[-100:]})
    return out


def check_files(paths: list[Path], strict: bool = False,
                dispositions: list[dict] | None = None) -> int:
    """Print findings per file; return the number of unresolved ones."""
    dispositions = list(dispositions or [])
    bad = 0
    for path in paths:
        text = Path(path).read_text(encoding="utf-8")
        vs = paragraph_boundary_findings(text) if strict else seam_violations(text)
        print(f"== {path}: {len(vs)} violation(s)")
        for v in vs:
            if strict:
                matches = [d for d in dispositions if d.get("kind") == v["kind"]
                           and d.get("paragraph_sha256") == v["sha256"]
                           and d.get("reason", "").strip()]
                if matches:
                    dispositions.remove(matches[0])
                    print(f"   [{v['index']}] REVIEWED {v['kind']:16s} {v['snippet']!r}")
                else:
                    bad += 1
                    print(f"   [{v['index']}] UNRESOLVED {v['kind']:14s} sha256={v['sha256']} {v['snippet']!r}")
            else:
                bad += 1
                idx, kind, snip = v
                print(f"   [{idx}] {kind:12s} {snip!r}")
    if strict and dispositions:
        bad += len(dispositions)
        print(f"   UNMATCHED DISPOSITIONS: {len(dispositions)}")
    print("TOTAL VIOLATIONS:", bad)
    return bad


def main(
    files: Annotated[list[Path], typer.Argument(help="Assembled text files")],
    boundary_audit: Annotated[bool, typer.Option(help="Strict audit: every lowercase start and non-terminal end")] = False,
    dispositions: Annotated[Path | None, typer.Option(help="JSON list of hash-bound dispositions")] = None,
):
    """Fail on paragraphs split or cut at a page seam."""
    disp = []
    if dispositions:
        disp = json.loads(dispositions.read_text(encoding="utf-8"))
        if not isinstance(disp, list):
            raise typer.BadParameter("dispositions must be a JSON list")
    if check_files(files, boundary_audit, disp):
        raise typer.Exit(1)


app = typer.Typer(add_completion=False)
app.command()(main)


if __name__ == "__main__":
    app()


def waiver_key(finding: str) -> str:
    """A seam finding as a waiver matches it: without its block number, which any
    change above it in the section (a title line removed, a paragraph joined) shifts."""
    return re.sub(r" block \d+:", " block:", finding)
