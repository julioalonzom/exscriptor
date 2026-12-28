"""Read a First1KGreek TEI of the *Commentaria in Aristotelem Graeca* (Berlin 1882-1909) into an editable text, and
cut that text at the lemmata.

The files were made from an OCR of the volumes. They carry what stands round the text on a CAG page: the apparatus
(tagged as a note, or left loose at the foot of a page), the numbers of two line counts (the page's own, and an older
edition's in the other margin), that edition's folio marks (``|`` in the line, ``81r`` in the margin), and the page and
line of Bekker's Aristotle beside each lemma. Words divided at a line's end are joined on the first line, but the
second half is often printed again. All of it is stripped, except Bekker's numbers: they say what each part comments on.

    python3 -m exscriptor.cag extract <file.xml> --out <work>/text/grc.txt [--relabel 107:104]
    python3 -m exscriptor.cag cut <work>/text/grc.txt [--base <commented work's text, with {{16a3}} milestones>]

``extract`` writes the text once, print line by print line. From then on the text file is the source: it is read
against the page images and corrected by hand. Its notation:

    {{17}}       page 17 of the volume begins
    == 16a3      a lemma begins: the paragraph after it is Aristotle's text, commented on from there to the next lemma
    (blank)      a new paragraph
    > ...        a line of verse, set on a line of its own in the print
    | ... |      a row of a printed table

A page number in the file is not proof of the page: Ammonius on the *De interpretatione* has two pages 105 and no 104.

``cut`` lists the sections with their span of the commented work. With ``--base`` it looks each lemma's first words up
in that work and prints every lemma whose printed number is not the line they stand on: a misprint, a misreading of
the file (« 32b32 » for « 23b32 »), or a reading of the commentator's own.
"""
from __future__ import annotations

import argparse
import re
import sys
import unicodedata
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from pathlib import Path

TEI = "{http://www.tei-c.org/ns/1.0}"
BEKKER = re.compile(r"\bp\.\s*(\d{1,4})\s*([ab])\s*(\d{1,2})\b")
LEMMA = re.compile(r"== (\d{1,4}[ab]\d{1,2})$")
PAGE = re.compile(r"\{\{(\d+)\}\}$")
MILESTONE = re.compile(r"\{\{(\d{1,4}[ab]\d{1,2})\}\}")
_GREEK = "\u0370-\u03ff\u1f00-\u1fff\u0300-\u036f"
_SIGLA = re.compile(r"\S\]|\b(?:om|add|suppl|colloc|superscr|scripsi|libri|cf|corr|conieci)\b\.?|(?<![^\s\d])[AΑFGMabPQV]{1,5}[12]?(?=[\s.:,]|$)")
_ELIDED = "δτκπρλφθχ"                       # a word cut by elision ends in one of these (δι aside; in verse also in μ, γ, ν, σ)


# A line may rightly begin with the end of the word before it (« αὐτῆς / τῆς »).
_WHOLE_WORDS = set("τησ των τον τουσ τασ τοισ ταισ ουν μεν ωσ ειναι εστι εστιν ουσαν ουσα οντα οντων".split())


def tidy(line: str) -> str:
    """One print line without line numbers and folio marks, its signs in the forms the library uses."""
    line = unicodedata.normalize("NFC", line.replace("\u00a0", " "))
    line = re.sub(r"^\s*\d{1,2}\s+(?=\S)", "", line)                       # a line number left in the text
    line = re.sub(rf"(?<=[{_GREEK}])\|(?=[{_GREEK}])", "", line)            # a folio mark inside a word
    line = re.sub(r"\s*\|\s*", " ", line)
    line = re.sub(r"(?<![^\s(‘“])[᾿’̓᾽]\s?(?=[ΑΕΗΙΟΥΩ])", "\u1fbf", line)   # a breathing before its capital
    line = re.sub(r"(?<![^\s(‘“])[῾‘]\s?(?=[ΑΕΗΙΟΥΩΡ](?![\u0300-\u036f]))", "\u1ffe", line)
    line = re.sub("[\u1fbf\u1ffe]([ΑΕΗΙΟΥΩΡ])", lambda m: unicodedata.normalize(
        "NFC", m[1] + ("\u0313" if m[0][0] == "\u1fbf" else "\u0314")), line)
    line = re.sub(r"[῾‛](?=\s?\w)\s?", "‘", line)
    line = re.sub(rf"(?<=[{_ELIDED}])[᾿’᾽'](?=[\s,.·;)’”]|$)|(?<=\b[δΔ]ι)[᾿’᾽']", "\u02bc", line)  # elision; a quotation ends in a vowel, ν, ς
    line = re.sub(rf"(?<=[{_GREEK}.;·])[᾿᾽']", "’", line)
    return " ".join(re.sub(r"\s+([,.;·)])", r"\1", line).split())


def apparatus(line: str) -> bool:
    """Is this loose line part of the critical apparatus?"""
    return len(_SIGLA.findall(line)) >= 2


@dataclass
class Extract:
    lines: list[str] = field(default_factory=list)
    report: list[str] = field(default_factory=list)


def extract(xml: str, relabel: dict[int, int] | None = None) -> Extract:
    """The text of the edition, print line by print line, and a report of everything dropped or doubtful."""
    out, relabel = Extract(), relabel or {}
    root = ET.fromstring(xml)
    ed = next(d for d in root.iter(TEI + 'div') if d.get('type') in ('edition', 'commentary'))  # First1K types some commentaries by genre
    flat: list[tuple[str, str]] = []                                     # ("text" | "page" | "para" | "verse" | "ref", value)

    def walk(el, verse=False):
        tag = el.tag.removeprefix(TEI) if isinstance(el.tag, str) else ""
        if tag == "note":
            ref = BEKKER.search("".join(el.itertext()).replace("l", "1"))
            if ref and el.get("type") == "marginal" and len("".join(el.itertext())) < 24:
                flat.append(("ref", "".join(ref.groups())))
        elif tag == "pb":
            if (n := el.get("n") or "").isdigit():                       # a preface's « xxii » is not a page of the text
                flat.append(("page", str(relabel.get(int(n), int(n)))))
        elif tag == "div" and el.get("n") == "indices" or tag == "head":
            pass
        else:
            if tag in ("p", "l"):
                flat.append(("para" if tag == "p" else "verse", ""))
            if tag not in ("lb",) and el.text:
                flat.append(("text", el.text))
            for c in el:
                walk(c)
                if c.tail:
                    flat.append(("text", c.tail))
            if tag == "l":
                flat.append(("prose", ""))
            if tag == "p":
                flat.append(("para", ""))
            return

    walk(ed)
    page, buf, started = 0, "", False
    ref: str | None = None
    para, verse = True, False

    def flush():
        nonlocal buf, para, ref
        for raw in buf.split("\n"):
            line = tidy(raw)
            if not line:
                continue
            m = BEKKER.match(line.replace("ai9", "a19"))
            if m:
                ref, line, para = "".join(m.groups()), line[m.end():].strip(), True
                if not line:   # the number on a line of its own: the lemma is the next line
                    continue
            if apparatus(line):
                out.report.append(f"p. {page}: loose apparatus dropped: {line[:90]}")
                continue
            if ref:
                out.lines += ["", f"== {ref}"]
                para, ref = False, None
            elif para:
                out.lines.append("")
                para = False
            prev = next((x for x in reversed(out.lines) if x and not x.startswith(("{{", "=="))), "")
            first, last = line.split()[0], prev.split()[-1] if prev else ""
            if (len(first) >= 3 and len(last) > len(first) and last.endswith(first) and out.lines[-1]
                    and plain(first) not in _WHOLE_WORDS):
                out.report.append(f"p. {page}: second half of « {last} » printed again, dropped")
                line = line[len(first):].strip()
                if not line:
                    continue
            if re.search(r"\w\]$", line):
                out.report.append(f"p. {page}: a word torn by the page's foot: « {line[-40:]} »")
            if verse:
                line = "> " + line
            out.lines.append(line)
        buf = ""

    for kind, value in flat:
        if kind == "text":
            if started:
                buf += value
            continue
        flush()
        if kind == "page":
            page, started = int(value), True
            if out.lines and para:
                out.lines.append("")
            out.lines.append("{{%d}}" % page)
            if len(out.lines) > 1 and out.lines[-2] == "":               # the paragraph break goes after the page mark
                out.lines[-2:] = ["{{%d}}" % page]
                para = True
        elif kind == "para":
            para = True
        elif kind == "ref":
            ref = value
        elif kind in ("verse", "prose"):
            verse = kind == "verse"
    flush()
    for i, line in enumerate(out.lines):
        for bad in re.findall(rf"\S*[^\s{_GREEK}ʼ‘’“”(),.;·—\-⟨⟩\[\]\d>=\{{\}}|ab]\S*", line):
            out.report.append(f"line {i + 1}: a sign that is not Greek: « {bad} »")
    return out


@dataclass
class Section:
    ref: str | None                        # the Bekker line the lemma is printed against; None: before the first lemma
    paragraphs: list[str]                  # the first is the lemma, if there is one
    first: tuple[int, int]                 # (page, line) of its first line
    last: tuple[int, int]


def cut(text: str) -> list[Section]:
    """The sections of the text file: what stands before the first lemma, then one for each lemma."""
    out = [Section(None, [], (0, 0), (0, 0))]
    page = n = 0
    fresh = True
    for raw in text.splitlines():
        line = raw.strip()
        if m := PAGE.match(line):
            page, n = int(m[1]), 0
            continue
        if m := LEMMA.match(line):
            out.append(Section(m[1], [], (0, 0), (0, 0)))
            fresh = True
            continue
        if not line:
            fresh = True
            continue
        n += 1
        s, verse = out[-1], line.startswith("> ")
        line = line.removeprefix("> ")
        if not s.paragraphs:
            s.first = (page, n)
        s.last = (page, n)
        if fresh or not s.paragraphs:
            s.paragraphs.append(line)
        elif line.startswith("|"):                                       # a printed table, a Markdown row to a line
            s.paragraphs[-1] += "\n" + line
        elif verse or s.paragraphs[-1].endswith("\0"):                   # a verse line keeps its own line
            s.paragraphs[-1] = s.paragraphs[-1].removesuffix("\0") + "  \n" + line
        elif re.search(rf"[{_GREEK}]-$", s.paragraphs[-1]):              # a word divided at the line's end
            s.paragraphs[-1] = s.paragraphs[-1][:-1] + line
        else:
            s.paragraphs[-1] += " " + line
        if verse:
            s.paragraphs[-1] += "\0"
        fresh = False
    for s in out:
        s.paragraphs = [p.removesuffix("\0") for p in s.paragraphs]
    return [s for s in out if s.paragraphs]


def key(ref: str) -> tuple[int, str, int]:
    p, c, n = re.fullmatch(r"(\d+)([ab])(\d+)", ref).groups()
    return int(p), c, int(n)


def plain(word: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", word.casefold()) if c.isalpha()).replace("ς", "σ")


def lines_of(base: str) -> tuple[list[str], list[str]]:
    """The words of a text with Bekker milestones, and for each the line it begins on."""
    words, refs, ref = [], [], ""
    for part in re.split(r"(\{\{\d{1,4}[ab]\d{1,2}\}\})", base):
        if m := MILESTONE.fullmatch(part):
            ref = m[1]
            continue
        for w in part.split():
            if plain(w):
                words.append(plain(w))
                refs.append(ref)
    return words, refs


def locate(lemma: str, words: list[str], refs: list[str], size: int = 8) -> tuple[str, str, float]:
    """(first line, last line, likeness) of the place in the base text that this lemma repeats."""
    want = [w for w in map(plain, lemma.split()) if w]
    head = want[:size]
    score = lambda i: SequenceMatcher(None, " ".join(head), " ".join(words[i:i + len(head)]), autojunk=False).ratio()
    likely = [i for i in range(len(words)) if set(head) & set(words[i:i + 3])] or range(len(words))
    best = max(likely, key=score)
    m = SequenceMatcher(None, want, words[best:best + len(want) + 12], autojunk=False)
    end = max((b.b + b.size for b in m.get_matching_blocks() if b.size), default=1)
    return refs[best], refs[min(best + end - 1, len(refs) - 1)], score(best)


def spans(sections: list[Section], base: str | None = None, last: str | None = None) -> list[tuple[Section, str | None, str]]:
    """[(section, its span of the commented work, a warning or "")]. A lemma runs to the line before the next one, or,
    where the base text shows that the next begins inside a line, into that line; ``last`` closes the final one."""
    words, refs = lines_of(base) if base else ([], [])
    order = [r for i, r in enumerate(refs) if r and (i == 0 or refs[i - 1] != r)]
    lem = [s for s in sections if s.ref]
    out = []
    for s in sections:
        if not s.ref:
            out.append((s, None, ""))
            continue
        note, i = "", lem.index(s)
        nxt = lem[i + 1] if i + 1 < len(lem) else None
        end = last or s.ref
        if words:
            start, stop, like = locate(s.paragraphs[0], words, refs)
            if start != s.ref:
                note = f"printed {s.ref}, found at {start} ({like:.2f})"
            if nxt:
                begin = nxt.ref
                before = order[order.index(begin) - 1] if begin in order and order.index(begin) else begin
                end = begin if key(stop) >= key(begin) else before
            elif not last:
                end = order[-1]
        elif nxt:
            p, c, n = key(nxt.ref)
            end = f"{p}{c}{n - 1}" if n > 1 else nxt.ref
        out.append((s, s.ref if end == s.ref else f"{s.ref}-{end}", note))
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("extract")
    e.add_argument("xml", type=Path)
    e.add_argument("--out", type=Path, required=True)
    e.add_argument("--relabel", action="append", default=[], metavar="WRONG:RIGHT", help="a page number the file gets wrong")
    c = sub.add_parser("cut")
    c.add_argument("text", type=Path)
    c.add_argument("--base", type=Path)
    a = ap.parse_args(argv)
    if a.cmd == "extract":
        if a.out.exists():
            sys.exit(f"REFUSED: {a.out} exists; it is corrected by hand, and extracting again would undo that")
        got = extract(a.xml.read_text(encoding="utf-8"), dict(map(int, r.split(":")) for r in a.relabel))
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text("\n".join(got.lines).strip() + "\n", encoding="utf-8")
        print("\n".join(got.report))
        print(f"{a.out}: {sum(1 for x in got.lines if PAGE.match(x))} pages, {sum(1 for x in got.lines if LEMMA.match(x))} lemmata, "
              f"{sum(len(x.split()) for x in got.lines if not PAGE.match(x) and not LEMMA.match(x))} words, {len(got.report)} to look at")
        return 0
    bad = 0
    for s, span, note in spans(cut(a.text.read_text(encoding="utf-8")), a.base.read_text(encoding="utf-8") if a.base else None):
        bad += bool(note)
        print(f"{span or '(before the first lemma)':18} p. {s.first[0]},{s.first[1]}-{s.last[0]},{s.last[1]}  {len(s.paragraphs)} par.  "
              f"{s.paragraphs[0][:60]}{'   ' + note if note else ''}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
