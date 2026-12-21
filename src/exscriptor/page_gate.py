#!/usr/bin/env python3
"""Gate a reader's page readings before they become page files.

Every check is mechanical: a page passes, or it names what is wrong. A
weak agent never judges a page by reading it: it runs this, re-reads a
refused page with the reasons, and sends a page refused twice to
adjudication with the messages. A page the batch reader withheld (finishReason
RECITATION, SAFETY: ``unfinished``) has no reading to refuse: the gate names
the finish, ``reread`` tries it once more with a changed request, and a page
withheld twice is read from its scan by another reader, never requested a
third time.

    python3 -m exscriptor.page_gate check works/<w> --run runs/read --pages 326-646 [--promote]
    python3 -m exscriptor.page_gate reread works/<w> --run runs/read --prompt-file works/<w>/reader-prompt.txt \\
        --model models/<name> --thinking <supported-level> [--max-attempts 2]

``check`` repairs what is mechanical (a stray glyph of another script, an
italic carried over a line break, a code fence around the page, the print's
line breaks and its repeated quotation marks, a superscript ordinal, a bold
drop cap, a space before a stop: ``repair``), checks the
rest, and writes ``<run>/gate.json`` ({page: [problems]}). ``--promote``
copies each passing page to the work's page-file directory, never over an
existing page file: once promoted, the page file is the source of truth and
fixes are edits. ``--title-after REGEX`` names heading lines (whole bold
lines) whose title must follow as one bold line, as the assembler takes it.

``reread`` reads each refused page again (synchronous API, a handful of
pages), with the gate's messages appended to the prompt and never the
refused text, so the reader reads the image again. The refused reading moves
to ``<run>/failed/pg-NNN.vK.md``. A withheld page (no reading file, only
non-STOP rows in ``<run>/usage.jsonl``) has nothing to move and no reasons to
send: one more request at a lower resolution, and ``escalate.json`` from
``--max-attempts`` withheld requests on, with no call. Paid route: ``--model`` is required, on a
job the owner authorized.
"""
from __future__ import annotations

import base64
import json
import re
import subprocess
import unicodedata
from collections import Counter
from pathlib import Path

import typer
from typing_extensions import Annotated

from exscriptor import check_markers as cm
from exscriptor import text_screen

app = typer.Typer(add_completion=False, help=__doc__)

OCR_BAND = (0.80, 1.20)  # page words / OCR-layer words
# Beyond Latin (Extended, Additional and -D: the medieval marks), combining marks and Greek, only these.
ALLOWED = set("⟦⟧⟪⟫–—‘’“”«»†‡§¶·ªºᵃᵉ…′″✠✳✱")  # ✳ ✱: the printer's asterisk ornament, kept as printed
# gemini-3.8-flash replaces a space with one CJK glyph (« vel湯excellenter », Leonine tome V): a lone
# glyph between Latin text and a Latin letter is that glitch and becomes a space; a run of them is a
# loop that lost text, and the foreign-script check fails the page.
STRAY_GLYPH = re.compile(r"(?<=[^\W\d_]|[,.;:])[　-鿿](?=[A-Za-z])")
FENCE = re.compile(r"\A\s*```[a-z]*\n(.*?)\n```\s*\Z", re.S)
LAYER = re.compile(r"^<<<(END )?([A-Z0-9-]+)>>>$")


def _carry_italics(text: str) -> str:
    """An italic span the reader carried over a line break closes on its line and reopens on the
    next. Only a pair of odd lines at most four apart, in one paragraph, with even lines between: a
    lone stray asterisk is left for the check."""
    lines = text.split("\n")
    odd = lambda l: "**" not in l and l.count("*") % 2 == 1
    i = 0
    while i < len(lines):
        if odd(lines[i]):
            j = i + 1
            while j < len(lines) and j - i <= 4 and lines[j].strip() and not lines[j].startswith("<<<") \
                    and not odd(lines[j]):
                j += 1
            if j < len(lines) and j - i <= 4 and lines[j].strip() and odd(lines[j]):
                for k in range(i, j + 1):
                    lines[k] = ("*" if k > i else "") + lines[k] + ("*" if k < j else "")
                i = j + 1
                continue
        i += 1
    return "\n".join(lines)


QMARK = re.compile(r'„|,,|“|”|"|«|»')
STRUCTURAL = re.compile(r"^(\*\*[^*].*\*\*|<<<.*>>>|<!--.*|#.*)$")


def _reflow(text: str) -> str:
    """Join the print's line breaks the reader kept inside a paragraph. Two cases are certain: a line
    that opens with a quotation mark right under a line of the same block (old prints repeat the mark
    at every line a quotation covers: Billuart 1754), and every line of a page the reader hard-wrapped
    throughout (``wrap_issues``). Blank lines stay paragraph breaks; heading, layer and comment lines
    stay lines. A line-end hyphen joins the word, and a repeated mark after it goes."""
    head, sep, tail = text.partition("<!-- notes:")
    wrapped = bool(cm.wrap_issues(head, "page"))
    out = []
    for block in head.split("\n\n"):
        lines = block.split("\n")
        acc = [lines[0]]
        for line in lines[1:]:
            prev, s = acc[-1].rstrip(), line.strip()
            if not s or not prev or STRUCTURAL.match(s) or STRUCTURAL.match(prev.strip()) \
                    or not (wrapped or re.match(r'(„|,,)\s', s)
                            or (re.match(r'«\s', s) and not re.search(r'[.?!:»]\**$', prev))):
                acc.append(line)
                continue
            if prev.endswith("-") and re.match(r"(?:(?:„|,,|«)\s*)?[a-zæœſà-ÿ]", s):
                acc[-1] = prev[:-1] + re.sub(r"^(„|,,|«)\s*", "", s)
            else:
                acc[-1] = prev + ("" if prev.endswith("-") else " ") + s
        out.append("\n".join(acc))
    return "\n\n".join(out) + sep + tail


def _quotes(text: str, quote_open: bool = False) -> str:
    """The print's quotation marks, as the contract keeps them: the quotation's opening and closing
    mark, never the repeats. Old prints open with a low mark (``„``, which readers also write ``,,``)
    and repeat it where each printed line starts; once the lines are joined, a mark inside an open
    quotation is such a repeat and goes. The low opener is written ``“`` and its close ``”`` (a
    straight ``"`` included); ``«…»`` stay. ``quote_open``: the page starts inside a quotation the
    previous page opened."""
    head, sep, tail = text.partition("<!-- notes:")
    paras = head.split("\n\n")
    for i, para in enumerate(paras):
        is_open = {"low": quote_open and i == 0, "guil": False}  # the two families nest: «a “b” c»

        def mark(m: re.Match) -> str:
            c = m[0]
            fam = "guil" if c in "«»" else "low"
            if c in ("„", ",,", "“", "«") or (c == '"' and not is_open["low"]):
                if is_open[fam]:
                    return " "
                is_open[fam] = True
                return "«" if c == "«" else "“"
            is_open[fam] = False
            return "»" if c == "»" else "”"
        para = QMARK.sub(mark, para)
        # an italic the reader closed just inside the opener (dicit: ,,* Non) closes before it
        para = re.sub(r"(\s?)“\*(?=\s)", r"*\1“", para)
        para = re.sub(r"“\s+", "“", re.sub(r"\s+”", "”", para))
        paras[i] = re.sub(r"(?m)^[ \t]+", "", re.sub(r"(?<=\S)  +(?=\S)", " ", para))
    return "\n\n".join(paras) + sep + tail


def open_quote(text: str) -> bool:
    """Does the page end inside a quotation (its last paragraph opens more “ than it closes)?"""
    last = re.sub(r"<!--.*?-->", "", text, flags=re.S).strip().split("\n\n")[-1]
    return last.count("“") > last.count("”")


def _join_intra_page_hyphens(text: str) -> str:
    """Join a word broken across a line break inside the same paragraph (``carẽ-\\ntibus``),
    leaving page-final hyphens (followed by a comment or EOF) and structural lines untouched."""
    return re.sub(
        r"([a-zſæœãẽĩõũāēīōūęꝰꝫ])-[ \t]*\n[ \t]*([a-zſæœãẽĩõũāēīōūę])",
        r"\1\2",
        text,
    )


def strip_duplicate_catchword(prev_text: str, text: str) -> tuple[str, str | None]:
    """If the previous page declared a catchword and already ended with that word/fragment
    (without a trailing hyphen), drop an exact duplicate copy at the start of this page."""
    cm = re.search(r"catchword:\s*([^\s;]+)", prev_text)
    if not cm or cm[1].lower() == "none":
        return text, None
    catch = cm[1]
    prev_body = re.sub(r"<!--.*?-->", "", prev_text, flags=re.S).strip()
    prev_words = prev_body.split()
    if not prev_words or prev_words[-1].endswith("-"):
        return text, None
    if not prev_words[-1].lower().rstrip(".,;:!?").endswith(catch.lower().rstrip(".,;:!?")):
        return text, None
    m = re.match(r"^(\s*(?:<<<[^>]+>>>\s*)?)(" + re.escape(catch) + r")([ \t]+)", text, flags=re.I)
    if not m:
        return text, None
    return m[1] + text[m.end():], catch


_NOTE_SPAN = re.compile(r"\^\[(?:[^\[\]]|\[[^\[\]]*\])*\]")


def _words(text: str) -> list[str]:
    """A page's running text as tokens: no comment, layer line or note."""
    return _NOTE_SPAN.sub(" ", re.sub(r"(?m)<!--(?s:.*?)-->|^<<<.*>>>$", "", text)).split()


def seam_double(prev_text: str, text: str) -> str | None:
    """A word printed once and written twice at a page break: the catchword at the foot taken into the
    body (« a causa: ‖ causa: », about 100 a tome in Salmanticenses, all with « catchword: none »), a
    word completed at the foot with its tail repeated at the head (« intrinseco, ‖ seco, »), or a
    hyphen fragment before the whole word (« in- ‖ intellectualibus »). None when the seam is clean.
    « quid- ‖ quid » is quidquid and stays."""
    a, b = _words(prev_text), _words(text)
    if not a or not b:
        return None
    last, first = a[-1].rstrip("*_"), b[0].lstrip("*_“«(\"")
    left, right = (re.sub(r"[\W_]", "", w.lower().replace("ſ", "s")) for w in (last, first))
    # a catchword of two or three words, or with its number: « § XIII. ‖ § XIII. », « Objic. 2. ‖ Objic. 2. »
    for k in (2, 3):
        foot, head = (re.sub(r"[\W_]", "", "".join(w).lower().replace("ſ", "s")) for w in (a[-k:], b[:k]))
        if len(a) > k <= len(b) and foot == head and foot:
            return (f"ends {' '.join(a[-k:])!r} and the next page begins with the same words: a catchword printed "
                    "once is written twice. Look at the page foot and keep it once (delete the foot's copy)")
    if not (left.isalpha() and right.isalpha() and len(left) > 1) or re.fullmatch(r"[IVXL]+", last.strip(".,")):
        return None
    if last.endswith("-"):
        twice = len(right) > len(left) and right.startswith(left)
    else:
        twice = left == right or (len(right) >= 3 and first[:1].islower() and left.endswith(right))
    if not twice:
        return None
    return (f"ends {a[-1]!r} and the next page begins {b[0]!r}: a catchword or word-ending printed once is "
            "written twice. Look at the page foot and keep it once (delete the foot's copy, or write the "
            "broken word with its hyphen and joins-next: hyphen)")


def note_splits(text: str, freq: Counter) -> list[str]:
    """A margin note anchored inside a word (« logica ^[…] lis » for logicalis, 16 in one work): the
    two halves join into a word the work writes elsewhere, and one half is no word of its own."""
    out = []
    for m in re.finditer(rf"([^\W\d_]{{2,}})[ \t]*{_NOTE_SPAN.pattern}[ \t]*([^\W\d_]+)(?![\w-])",
                         re.sub(r"<!--.*?-->", "", text, flags=re.S)):
        a, b = fold(m[1]), fold(m[2])
        if m[2].islower() and freq[a + b] >= 2 and min(freq[a], freq[b]) <= 1:
            out.append(f"a note splits the word {m[1] + m[2]!r}: write it whole, the note after it")
    return out


def repair(text: str, title_after: str | None = None, vocab: set | None = None,
           quote_open: bool = False) -> tuple[str, int]:
    """Mechanical fixes, never judgement. Returns (text, stray glyphs replaced).

    With ``title_after``, a heading's title set as one italic or bold-italic line (as the print sets
    it: Bañez, 30 pages) becomes the bold line the assembler takes; without it, a bold-italic title
    line under a heading becomes the italic the print sets (Billuart). With ``vocab``, a word kept
    mid-line with its line-end hyphen (with or without a space after the hyphen) is joined when the
    joined form is a known word. ``quote_open``: the previous page ended inside a quotation."""
    if m := FENCE.match(text):
        text = m[1] + "\n"
    text = _quotes(_reflow(text), quote_open)
    # an italic the reader closed and reopened at a line-end hyphen (« Prae-* *dicatorum ») is one word
    text = re.sub(r"(?<=[^\W\d_])-\*(?!\*)[ \t]+\*(?!\*)(?=[^\W\d_])", "", text)
    # a superscript o, zero or degree sign after a figure is the ordinal (2⁰., Dico 2ᵒ., 2°.);
    # a letter o is not (lib. 1o. may be 10)
    text = re.sub(r"(?<=\d)[⁰ᵒ°]", "º", text)
    # the work's last page: nothing joins next, which the assembler reads as a paragraph end
    text = re.sub(r"(joins-next:\s*)none\b", r"\1para", text)
    # a decorated initial set bold (**A**ccipitur, **D**E impedimento) is one word, plain
    text = re.sub(r"\*\*([A-ZÆŒ])\*\*(?=[^\W\d_])", r"\1", text)
    # the space a reader puts before a stop (est : quod; dicit , inquit), never in the final comment
    head, sep, tail = text.partition("<!-- notes:")
    # a bold paragraph numeral glued to the next word (**366.**Pro -> **366.** Pro) fails CommonMark
    # closing-delimiter rules and renders as stray stars on the platform
    head = text_screen.GLUED_BOLD_NUMERAL.sub(r"\1 ", head)
    head = re.sub(r"(?<=[\w)\]*»”])[ \t]+([,;:])(?!\d)", r"\1", head)
    head = re.sub(r"(?<=[\w)»”])[ \t]+\.(?=\s|$)", ".", head)
    # the space a reader drops after a stop where the print is set tight (eſſemus,nec; operari.Idcoq;
    # abiiciatur(ait)): without it two words are one token to expand and to collation. A stop between
    # single letters (q.d., i.e.), one inside a figure (1,000) and a link's target stay.
    def tight(part: str) -> str:
        part = re.sub(r"(?<=[^\W\d_])([,;:)])(?=[^\W\d_&])", r"\1 ", part)
        part = re.sub(r"(?<=[^\W\d_]{2})\.(?=[^\W\d_]{2}|\d)|(?<=\d)\.(?=[^\W\d_]{2})", ". ", part)
        return re.sub(r"(?<=[^\W\d_])\((?=[^\W\d_])", " (", part)
    head = "".join(x if i % 2 else tight(x) for i, x in enumerate(re.split(r"(\]\([^)\s]*\)|<[^>\n]*>)", head)))
    text = head + sep + tail
    if not title_after:
        text = re.sub(r"(?m)^(\*\*[^*\n]+\*\*[ \t]*\n\s*)\*\*\*([^*\n]+)\*\*\*[ \t]*$", r"\1*\2*", text)
    text = _carry_italics(text)
    text = _join_intra_page_hyphens(text)
    # Stray combining acute on enclitic q; (q́; -> q;) breaks expand's QUE_MARK rule. So does the
    # vowel's accent set one letter late, on the consonant before the enclitic (genuinuḿq;, cæteriśq;,
    # id́q; for -úmq; -ísq; ídq;): no fount has that sort, and the build splits the word at it.
    text = re.sub(r"q\u0301;", "q;", unicodedata.normalize("NFC", text))
    text = unicodedata.normalize("NFC", re.sub("(?<=[b-df-hj-np-tv-xzſ])\u0301(?=q(?:;|ue\\b))", "",
                                               unicodedata.normalize("NFD", text)))
    # Footnote opener missing stop after digits (^[71 text -> ^[71. text) and stray space before ^[.
    text = re.sub(r"\^\[(\d{1,3})[ \t]+(?!\.)", r"^[\1. ", text)
    text = re.sub(r"(?<=[^\s(\[—–])[ \t]+\^\[", "^[", text)
    # Two paragraphs on consecutive lines (a sentence end, then a capital: Bañez pg-400's two summary
    # paragraphs) are one paragraph to the assembler: the contract's blank line goes between them.
    text = re.sub(r"(?m)([.?!:]\*{0,2})\n(?=\*{0,2}[A-ZÆŒ])", r"\1\n\n", text)
    # the final comment on a line of its own (Bañez pg-326 glued it to the last word)
    text = re.sub(r"(?<=\S)[ \t]*(<!--(?:(?!<!--).)*-->\s*)\Z", r"\n\1", text, flags=re.S)
    text = re.sub(r"\n{3,}", "\n\n", text)
    # the contract's comment form, which the assembler requires
    text = re.sub(r"<!--(?!\s*notes:)\s*", "<!-- notes: ", text)
    if title_after:
        text = re.sub(rf"(?m)^(\*\*(?:{title_after})\*\*[ \t]*\n\s*)\*{{1,3}}([^*\n]+?)\*{{1,3}}[ \t]*$",
                      r"\1**\2**", text)
    if vocab:
        text = "\n".join(SPLIT.sub(lambda m: m[1] + m[2] if _joinable(m, vocab) else m[0], line)
                         for line in text.split("\n"))
        # the ij ligature read as y (ſubycio, abyciat): written ij where that is a known word. The y
        # form may be "known" only because this very page has it, so it is not asked about.
        text = Y_FOR_IJ.sub(lambda m: m[0].replace("y", "ij") if fold(m[0].replace("y", "ii")) in vocab else m[0], text)
    return STRAY_GLYPH.subn(" ", text)


SPLIT = re.compile(r"(?<![\w-])([^\W\d_]{2,})-[ \t]*([^\W\d_]{2,})(?![\w-])")
# one y inside a word of five letters or more (never first or last: ydea, Moyses keep theirs by the lexicon)
Y_FOR_IJ = re.compile(r"(?<![\w-])(?=[^\W\d_]{5,}(?![\w-]))[^\W\d_y]+y[^\W\d_y]+(?![\w-])")


def _joinable(m: re.Match, vocab: set) -> bool:
    """Mid-line (a hyphen on the line's last word is the print's own seam), and a known word joined."""
    return (bool(m.string[m.end():].strip()) or " " in m[0] or "\t" in m[0]) \
        and fold(m[1] + m[2]) in vocab and not re.fullmatch(r"[IVXL]+", m[1])


def fold(word: str) -> str:
    """A form comparable across a diplomatic page and the (normalized) corpus lexicon."""
    w = unicodedata.normalize("NFD", word.lower().replace("ſ", "s"))
    w = "".join(c for c in w if not unicodedata.combining(c))
    return w.replace("æ", "ae").replace("œ", "oe").replace("ę", "ae").replace("v", "u").replace("j", "i")


def split_words(text: str, vocab: set) -> list[str]:
    """A word the print breaks at a line end, kept mid-line with its hyphen (« diſtin-ctio » or
    « carẽ- tibus »). A compound the print hyphenates is not a word in the vocabulary, and stays."""
    out = []
    for n, line in enumerate(text.splitlines(), 1):
        body = re.sub(r"\^\[[^\]]*\]|<!--.*", "", line).rstrip()
        for m in SPLIT.finditer(body):
            if (m.end() < len(body) or " " in m[0] or "\t" in m[0]) \
                    and fold(m[1] + m[2]) in vocab and not re.fullmatch(r"[IVXL]+", m[1]):
                out.append(f"line {n}: {m[0]!r} is a word broken at a line end in the print: "
                           f"write it whole, {m[1] + m[2]!r}")
    return out


# What a print's margins hold, declared at scouting in work.json ``margins``: "none", or the kinds
# present. The page-file contract fixes each kind's treatment: a rubric (a whole-paragraph summary,
# ``^[⟦M⟧⟦R⟧ …]``) is published as the paragraph's italic run-in opener; a note (a local label, a
# citation, a gloss, ``^[⟦M⟧ …]``) stays a note at its anchor; a numeral becomes ``**N.**``.
MARGIN_KINDS = {"rubric", "note", "numeral"}


def margin_spec(work: dict) -> str | set:
    """work.json's ``margins``, refused when scouting has not decided it."""
    spec = work.get("margins")
    if spec == "none" or (isinstance(spec, list) and spec and set(spec) <= MARGIN_KINDS):
        return spec if spec == "none" else set(spec)
    raise typer.BadParameter(
        f"work.json margins is {spec!r}: scouting declares what the print's margins hold, "
        f'"none" or a list of {sorted(MARGIN_KINDS)} (reconnaissance §4)')


def margin_issues(text: str, spec: str | set) -> list[str]:
    body = re.sub(r"<!--.*?-->", " ", text, flags=re.S)  # a comment may name ⟦M⟧ in a doubt (Molina pg-081)
    tags, rubrics = body.count("⟦M⟧"), body.count("⟦R⟧")
    m = re.search(r"<!-- notes:.*?\bmargins:\s*(\d+)", text, re.S)
    if spec == "none":
        return [f"{tags} marginal notes ⟦M⟧, but work.json declares the print has no margins"] if tags else []
    if not m:
        return ["the final comment has no « margins: N » (the number of printed marginal items, 0 if none)"]
    out = []
    if int(m[1]) != tags:
        out.append(f"the final comment says margins: {m[1]}, the page has {tags} ⟦M⟧: "
                   "one ⟦M⟧ per printed marginal item, none dropped or doubled")
    if rubrics and "rubric" not in spec:
        out.append(f"{rubrics} rubric ⟦R⟧, but work.json margins has no rubric: write them as ^[⟦M⟧ …]")
    return out


def check(text: str, ocr_words: int | None = None, vocab: set | None = None,
          title_after: str | None = None, margins: str | set | None = None) -> list[str]:
    """The problems of one reading (after ``repair``); [] when it passes."""
    problems = margin_issues(text, margins) if margins else []
    if "```" in text:
        problems.append("code fence in the reading")
    body = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    if tags := sorted(set(re.findall(r"</?(?:span|small|sc|textsc|p|b|i|em|strong|font|div|br|sup|sub|u|center)\b[^<>\n]*>", body))):
        problems.append(f"HTML in the reading: {' '.join(tags[:4])}: small capitals are plain capitals, "
                        "letter-spacing and size are not written")
    if not re.search(r"<!-- notes:.*-->\s*\Z", text, re.S):
        problems.append("no final comment: the last line is « <!-- notes: … --> »")
    elif not re.search(r"joins-next:\s*(space|hyphen|para)\b", text):
        problems.append("the final comment has no « joins-next: space|hyphen|para »")
    open_ = None
    for n, line in enumerate(text.splitlines(), 1):
        if mk := LAYER.match(line.strip()):
            end, name = bool(mk[1]), mk[2]
            if end and open_ != name:
                problems.append(f"line {n}: END {name} closes {open_ or 'nothing'}")
            elif not end and open_:
                problems.append(f"line {n}: {name} opens inside {open_}")
            open_ = None if end else name
    if open_:
        problems.append(f"layer {open_} never closed")
    if title_after:
        for m in re.finditer(rf"(?m)^\*\*(?:{title_after})\*\*[ \t]*\n\s*(\S.*)$", text):
            if not re.fullmatch(r"\*\*[^*]+\*\*", m[1].strip()):
                problems.append(f"the title under {m[0].splitlines()[0]!r} is not one bold line: {m[1][:60]!r}; "
                                "set the whole title as **…** on one line")
    body = re.sub(r"<!--.*?-->", " ", text, flags=re.S)
    foreign = sorted({c for c in body if ord(c) > 0x024F and not (0x0370 <= ord(c) <= 0x03FF
                      or 0x1E00 <= ord(c) <= 0x1FFF or 0x0300 <= ord(c) <= 0x036F
                      or 0xA720 <= ord(c) <= 0xA7FF) and c not in ALLOWED})
    if foreign:
        problems.append(f"characters of another script: {' '.join(foreign)}")
    problems += [x.split(": ", 1)[-1] for x in cm.comment_issues(text, "page") + cm.markup_issues(text, "page")
                 + cm.wrap_issues(text, "page")]
    # Shift-left platform screen checks: stray literal asterisks (e.g. glued *italic*word,
    # including *italic*& which becomes *italic*et after expand) and mid-paragraph bare
    # ordered-list lines (1. ...) that CommonMark splits into <ol>.
    stars = text_screen.stray_stars(body.replace("&", "et"), "la", mask_marginal_key=True)
    if stars:
        problems.append(f"stray asterisk rendered literally by Markdown ({len(stars)}): {stars[0]!r}")
    for m in text_screen.BARE_LIST_LINE.finditer(body):
        problems.append(f"mid-paragraph numbered line ({m.group(1)[:40]!r}) renders as an HTML list: "
                        "join onto the previous line or separate with a blank line")
    # Body-tail catchword / signature leak: reader declared catchword/signature in notes AND left it in body.
    body_stripped = body.rstrip()
    if body_stripped:
        if sm := re.search(r"<!-- notes:.*?\bsignature:\s*([^;\n>]+)", text, re.S):
            sig = sm.group(1).strip().split("|")[0].strip()
            if sig and sig.lower() != "none" and (len(sig) >= 2 or any(c.isdigit() for c in sig)):
                if re.search(rf"(?:^|[\s\n]){re.escape(sig)}\s*$", body_stripped):
                    problems.append(f"body ends with declared signature {sig!r}: drop signature from body")
        if cm_ := re.search(r"<!-- notes:.*?\bcatchword:\s*([^;\n>]+)", text, re.S):
            cw = cm_.group(1).strip().split("|")[0].strip()
            cw_letters = re.sub(r"\W+", "", cw)
            if cw and cw.lower() != "none" and len(cw_letters) >= 4:
                if re.search(rf"(?:^|[\s\n]){re.escape(cw)}\s*$", body_stripped):
                    problems.append(f"body ends with declared catchword {cw!r}: drop catchword from body")
    if vocab:
        problems += split_words(body, vocab)
    if ocr_words:
        # ponytail: under 150 words either side the ratio is noise (a page's tail, an OCR layer that
        # sees only the running head), so a short page is not counted.
        words = len(re.findall(r"\w+", re.sub(r"(?m)^<<<.*>>>$", "", body)))
        ratio = words / ocr_words
        if min(words, ocr_words) >= 150 and not OCR_BAND[0] <= ratio <= OCR_BAND[1]:
            problems.append(f"word count {words} is {ratio:.2f} of the OCR layer's {ocr_words}: text lost or repeated")
    return problems


def ocr_word_count(pdf: Path, page: int) -> int:
    out = subprocess.run(["pdftotext", "-f", str(page), "-l", str(page), "-layout", str(pdf), "-"],
                         capture_output=True, text=True).stdout
    return len(re.findall(r"\w+", out))


def unfinished(*runs: Path) -> dict[int, list[str]]:
    """{page: finish reasons} for pages the runs' usage.jsonl shows requested and never finished (no STOP).
    Rows without an int ``page`` (a translation run keys by ``id``) are ignored."""
    seen: dict[int, list[str]] = {}
    for run in runs:
        try:
            lines = (run / "usage.jsonl").read_text().splitlines()
        except OSError:
            continue
        for line in lines:
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict) and type(row.get("page")) is int:
                seen.setdefault(row["page"], []).append(str(row.get("finish")))
    return {p: f for p, f in seen.items() if "STOP" not in f}


def _work(work: Path) -> dict:
    return json.loads((work / "work.json").read_text())


def _pages(spec: str) -> list[int]:
    out = []
    for part in spec.split(","):
        lo, _, hi = part.partition("-")
        out += range(int(lo), int(hi or lo) + 1)
    return out


@app.command("check")
def check_cmd(work: Path,
              pages: Annotated[str, typer.Option(help="e.g. 326-646 or 326,400")],
              run: Annotated[str, typer.Option(help="The reading run, under the work")] = "runs/read",
              promote: Annotated[bool, typer.Option(help="Copy passing pages to the page-file directory")] = False,
              title_after: Annotated[str, typer.Option(help="Regex of heading lines whose title follows as one bold line")] = "",
              lexicon: Annotated[Path, typer.Option(help="Corpus lexicon JSON, for words split at a line end")] = None):
    w = _work(work)
    margins = None  # declared by work.json; read at the first reading to check, a withheld page has none
    pdf = work / w["source_pdf"] if w.get("source_pdf") else None
    offset = int(w.get("pages", {}).get("pdf_offset", 0))
    pf = work / w.get("page_files", {}).get("dir", "diplomatic")
    vocab = {fold(x) for x in json.loads(lexicon.read_text())["forms"]} if lexicon else set()
    rd, report = work / run, {}
    # the work's own words, from its page files and the run being checked (a first promote has no page files)
    vocab |= {fold(x) for f in [*pf.glob("pg-*.md"), *rd.glob("pg-*.md")]
              for x in re.findall(r"[^\W\d_]+", re.sub(r"\w-\s*\w", " ", f.read_text()))}
    freq = Counter(fold(x) for f in {f.name: f for f in [*rd.glob("pg-*.md"), *pf.glob("pg-*.md")]}.values()
                   for x in re.findall(r"[^\W\d_]+", _NOTE_SPAN.sub(" ", f.read_text())))
    prev_text = ""
    withheld = unfinished(rd)
    for p in _pages(pages):
        f, dest = rd / f"pg-{p:03d}.md", pf / f"pg-{p:03d}.md"
        if promote and dest.exists():
            report[p] = []  # promoted: the page file is the source of truth; audit it with --run <dir>
            prev_text = dest.read_text()
            continue
        if not f.exists():
            report[p] = ["no reading"]
            if fin := withheld.get(p):
                why = f"the reader withheld the page (finishReason {', '.join(fin)})"
                report[p] = [f"no reading: {why}; page_gate reread tries it once more" if len(fin) == 1 else
                             f"no reading: {why}, {len(fin)} requests; another reader reads the page from its scan "
                             f"into {run}/pg-{p:03d}.md, and it is not submitted again"]
            prev_text = ""
            continue
        margins = margins or margin_spec(w)
        text, n_glyphs = repair(f.read_text(), title_after or None, vocab,
                                quote_open=bool(prev_text) and open_quote(prev_text))
        dup_catch = None
        if prev_text:
            text, dup_catch = strip_duplicate_catchword(prev_text, text)
        ocr_n = ocr_word_count(pdf, p + offset) if pdf and pdf.exists() else None
        report[p] = check(text, ocr_n, vocab, title_after or None, margins) + note_splits(text, freq)
        if prev_text and (double := seam_double(prev_text, text)):
            report[p].append(f"pg-{p - 1:03d}: {double}")
        if promote and not report[p]:
            pf.mkdir(exist_ok=True)
            dest.write_text(text)
            if n_glyphs or dup_catch:
                entry = {"page": p}
                if n_glyphs:
                    entry["stray_glyphs_to_space"] = n_glyphs
                if dup_catch:
                    entry["duplicate_catchword_stripped"] = dup_catch
                with (rd / "repairs.jsonl").open("a") as fh:
                    fh.write(json.dumps(entry) + "\n")
        prev_text = text
    (rd / "gate.json").write_text(json.dumps(report, indent=1, ensure_ascii=False))
    bad = {p: v for p, v in report.items() if v}
    for p, v in bad.items():
        typer.echo(f"pg-{p:03d}: " + " | ".join(v))
    typer.echo(f"{len(report) - len(bad)} pages pass, {len(bad)} fail")
    raise typer.Exit(1 if bad else 0)


@app.command()
def reread(work: Path,
           prompt_file: Annotated[Path, typer.Option(help="The reader prompt")],
           model: Annotated[str, typer.Option(help="Model resource name, models/<name>; no default")],
           run: Annotated[str, typer.Option()] = "runs/read",
           max_attempts: Annotated[int, typer.Option()] = 2,
           thinking: Annotated[str, typer.Option(help="Thinking setting; 3.8 Flash requires explicit low, medium, or high")] = "off"):
    from exscriptor.gemini_batch_run import call, make_config
    config = make_config(thinking=thinking, model=model)
    rd = work / run
    images = work / _work(work).get("page_files", {}).get("scans", "pages")
    gate = json.loads((rd / "gate.json").read_text())
    withheld = unfinished(rd)
    failed = rd / "failed"
    failed.mkdir(exist_ok=True)
    escalate = {}
    for page, problems in sorted(gate.items(), key=lambda kv: int(kv[0])):
        if not problems:
            continue
        name = f"pg-{int(page):03d}"
        # no reading file: only a page the reader withheld has anything to try again
        no_file = not (rd / f"{name}.md").exists()
        if no_file and int(page) not in withheld:
            continue
        tries = len(withheld[int(page)]) if no_file else len(list(failed.glob(f"{name}.v*.md")))
        if tries >= max_attempts:
            escalate[page] = problems
            continue
        feedback = ""
        if not no_file:
            (rd / f"{name}.md").rename(failed / f"{name}.v{tries + 1}.md")
            feedback = ("\n\n# This page was read before, and the reading was refused for these reasons:\n"
                        + "\n".join(f"- {p}" for p in problems)
                        + "\nRead the page again from the image, following every rule above.")
        req = {"contents": [{"role": "user", "parts": [
                   {"text": prompt_file.read_text() + feedback},
                   {"inline_data": {"mime_type": "image/jpeg",
                                    "data": base64.b64encode((images / f"{name}.jpg").read_bytes()).decode()}}]}],
               "generationConfig": {**config, "maxOutputTokens": 32000,
                                    # a second refusal changes the input too: the same image at the same
                                    # resolution looped twice (Leonine pg-071); a withheld page's trigger
                                    # is the request, so its retry changes it too
                                    "mediaResolution": "MEDIA_RESOLUTION_HIGH" if tries == 0 and not no_file else "MEDIA_RESOLUTION_MEDIUM"}}
        r = call(f"{model}:generateContent", req, method="POST", timeout=600)
        cand = (r.get("candidates") or [{}])[0]
        um = r.get("usageMetadata", {})
        with (rd / "usage.jsonl").open("a") as fh:
            fh.write(json.dumps({"page": int(page), "finish": cand.get("finishReason"), "reread": tries + 1, "sync": True,
                                 "prompt_tokens": um.get("promptTokenCount"),
                                 "candidates_tokens": um.get("candidatesTokenCount"),
                                 "thoughts_tokens": um.get("thoughtsTokenCount")}) + "\n")
        if cand.get("finishReason") != "STOP":
            typer.echo(f"{name}: finishReason {cand.get('finishReason')}, not written")
            continue
        (rd / f"{name}.md").write_text("".join(p.get("text", "") for p in cand["content"]["parts"]
                                               if not p.get("thought")) + "\n")
        typer.echo(f"{name}: read again (attempt {tries + 1})")
    (rd / "escalate.json").write_text(json.dumps(escalate, indent=1, ensure_ascii=False))
    if escalate:
        typer.echo(f"{len(escalate)} page(s) refused {max_attempts} times: {rd / 'escalate.json'}")


if __name__ == "__main__":
    app()
