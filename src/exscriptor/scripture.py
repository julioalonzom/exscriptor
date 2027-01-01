"""Scriptural citations as `[[display|target]]` links into the Vulgate works.

The corpus holds the whole Latin Bible as one work per book (`biblia-sacra-
vulgata`): a section per chapter (`canonical_locus: caput.N`) and a verse
milestone per verse (`{{N:M}}`, `reference_scheme: "verse"`). So a citation
in any work can point at the exact verse:

    [[Rom. 5, 12|epistula-ad-romanos:5:12]]

`parse_span_locus` resolves the span to the chapter section and returns the
verse as `ref`, which the reader scrolls to; a chapter with no verse is a
canonical locus (`epistula-ad-romanos:caput.5`).

Rules (house style; tested in tests/test_scripture.py):

- **The display never changes.** Only the target is new: `plain(new) ==
  plain(old)`, as in every cross-work link.
- **A candidate is linked only when the Vulgate has the address**: the book
  chapter exists and, when a verse is read, the chapter has that many verses.
  A reference the corpus cannot settle stays plain text — never a guessed
  target.
- **An ambiguous abbreviation never links without a verse.** "Num. II." is
  "number 2" in this corpus, not Numbers 2; "Pet. III." is not a letter of
  Peter; "Jud." is Judges or Jude; "Tit." is Titus or a heading. Those books
  are marked `needs_verse`, so only `Num. 12, 3` links. Where an editor's note
  or an apparatus entry opens with it (« ibidem^[Num. 3.] », « ^[Leonine
  edition: Num. 8, 10.] »), « Num. » counts the paragraphs of the work just
  cited, with or without a second number, and never links.
- **Numbered books need their numeral.** "Cor. 13" does not say which letter;
  "I Cor. 13" does. "Reg." alone is not a book.
- **The numerals are the print's.** Roman or Arabic, as printed; the Vulgate's
  own numbering (Psalms included) is what a verse is checked against.

The module is work-agnostic: it knows the 73 books and the shape of a
citation, never a work or a page. Its address space, `verse-index.json` beside
it, is {book work key: {chapter: last verse}} read from the live Vulgate
(`python3 -m exscriptor.scripture index` refreshes it); a verse the file lacks
is not linked, so stale data leaves a citation plain, never wrongly linked.

Every builder links a manifest's texts before writing it (`link_manifest`),
and preflight's `scripture` gate fails on a citation that is still plain:

    python3 -m exscriptor.scripture link <manifest> [--source <live.json>]
"""
from __future__ import annotations

import dataclasses
import functools
import json
import re
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

import typer
from typing_extensions import Annotated

from exscriptor import alignment, ledger

# --------------------------------------------------------------------------
# The 73 books, by corpus work key.
#
# `tokens` are lowercase, without a trailing dot. A numbered book lists the
# tokens that carry its numeral separately (`ordinal`); `needs_verse` marks an
# abbreviation that is also an ordinary word or numeral in these prints, so a
# chapter-only match would be a false link.
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Book:
    key: str
    ordinal: int
    tokens: tuple[str, ...]
    needs_verse: bool = False
    # A chapter written in Arabic only: "Num." is the book when it reads
    # "Num. 16", and a paragraph reference when it reads "Num. II." (number 2).
    chapter_arabic: bool = False
    # Extra tokens that only match with this book's ordinal ("regum" for
    # "II Regum"); folded into the same (ordinal, token) lookup.
    extra: tuple[str, ...] = ()


BOOKS: tuple[Book, ...] = (
    Book("genesis", 0, ("gen", "genes", "genesis", "gn")),
    Book("exodus", 0, ("ex", "exod", "exodus")),
    Book("leviticus", 0, ("lev", "levit", "leviticus", "levitici")),
    # "Num." is "number" in prints that number their paragraphs ("Num. II." = n. 2)
    # and the book in others ("Num. 16. dicitur: Recedite…"): an Arabic chapter is
    # the book, a Roman one the print's own numbered paragraph.
    Book("numeri", 0, ("num", "numeri", "numbers"), chapter_arabic=True),
    Book("deuteronomium", 0, ("deut", "deuter", "deuteron", "deuteronomium", "deuteronomii", "dt")),
    Book("iosue", 0, ("jos", "ios", "josue", "iosue", "joshua"), needs_verse=True),
    Book("iudices", 0, ("judic", "iudic", "judices", "iudices", "judg", "judges")),
    Book("ruth", 0, ("ruth", "rt")),
    Book("regum-i", 1, ("reg", "regum", "reges", "kings", "samuel", "sam", "rg")),
    Book("regum-ii", 2, ("reg", "regum", "reges", "kings", "samuel", "sam", "rg")),
    Book("regum-iii", 3, ("reg", "regum", "reges", "kings", "rg")),
    Book("regum-iv", 4, ("reg", "regum", "reges", "kings", "rg")),
    Book("paralipomenon-i", 1, ("par", "paral", "paralipomenon", "chronicles", "chron", "chr")),
    Book("paralipomenon-ii", 2, ("par", "paral", "paralipomenon", "chronicles", "chron", "chr")),
    Book("esdras", 1, ("esdr", "esdras", "ezra"), needs_verse=True),
    Book("nehemias", 2, ("esdr", "esdras", "nehemias", "nehemiah"), needs_verse=True),
    Book("tobias", 0, ("tob", "tobias", "tobit")),
    Book("iudith", 0, ("jdt", "iudith", "judith")),
    Book("esther", 0, ("est", "esther"), needs_verse=True),
    Book("iob", 0, ("job", "iob")),
    Book("psalmi", 0, ("ps", "psalm", "psal", "psalmi", "psalmus", "psalmum", "psalmo", "psalms", "psalmorum")),
    Book("proverbia", 0, ("prov", "proverb", "proverbia", "proverbiorum", "proverbs", "pr")),
    Book("ecclesiastes", 0, ("eccl", "eccle", "eccles", "ecclesiastes", "ecclesiastae", "qohelet")),
    Book("canticum-canticorum", 0, ("cant", "cantic", "canticum", "canticles", "canticorum", "song")),
    Book("sapientia", 0, ("sap", "sapient", "sapientia", "sapientiae", "wis", "wisd", "wisdom")),
    Book("ecclesiasticus", 0, ("eccli", "ecclus", "ecclesiasticus", "sirach", "sir",
                              "eccl", "eccle", "eccles")),
    Book("isaias", 0, ("is", "isa", "isai", "isaias", "isaiae", "isaiah", "esaias", "esa")),
    Book("ieremias", 0, ("jer", "ier", "jerem", "ierem", "jeremias", "ieremias", "ieremiae", "jeremiah")),
    Book("lamentationes", 0, ("lam", "lament", "lamentationes", "lamentations", "thren", "threni")),
    Book("baruch", 0, ("bar", "baruch"), needs_verse=True),
    Book("ezechiel", 0, ("ez", "ezech", "ezechiel", "ezechielis", "ezek", "ezekiel")),
    Book("daniel", 0, ("dan", "daniel", "danielis")),
    Book("osee", 0, ("os", "osee", "oseae", "oseas", "hosea"), needs_verse=True),
    Book("ioel", 0, ("joel", "ioel")),
    Book("amos", 0, ("am", "amos"), needs_verse=True),
    Book("abdias", 0, ("abd", "abdias", "obadiah", "obad")),
    Book("ionas", 0, ("jon", "jonas", "ionas", "jonah"), needs_verse=True),
    Book("michaeas", 0, ("mich", "michaeas", "micah", "mch"), needs_verse=True),
    Book("nahum", 0, ("nah", "nahum")),
    Book("habacuc", 0, ("hab", "habacuc", "habakkuk")),
    Book("sophonias", 0, ("soph", "sophonias", "zeph", "zephaniah"), needs_verse=True),
    Book("aggaeus", 0, ("agg", "aggaeus", "hag", "haggai")),
    Book("zacharias", 0, ("zach", "zacharias", "zech", "zechariah"), needs_verse=True),
    Book("malachias", 0, ("mal", "malachias", "malachi"), needs_verse=True),
    Book("machabaeorum-i", 1, ("mach", "machab", "macab", "macc", "machabaeorum", "maccabees")),
    Book("machabaeorum-ii", 2, ("mach", "machab", "macab", "macc", "machabaeorum", "maccabees")),
    Book("matthaeus", 0, ("mt", "matt", "matth", "matthaeus", "matthew", "math", "mathei", "matthaei")),
    Book("marcus", 0, ("mc", "marc", "marcus", "mark", "mk", "marci")),
    Book("lucas", 0, ("lc", "luc", "lucas", "luke", "lk", "lucae")),
    # « Io. VIII. 44 », « 1. Io. V. 7 »: a common abbreviation of John in these prints (some 300
    # citations in ten works' assemblies, 2026-12-11); « Iob » is its own token, so no book is ambiguous.
    # « Ioann. XVII » (Glorieux 1927). The genitive « Ioannis » is only an epistle's, with its numeral:
    # « Ioannis XXII » is a pope.
    Book("ioannes", 0, ("jo", "jn", "joan", "ioan", "joann", "ioann", "ioannes", "john", "joh", "io")),
    Book("actus-apostolorum", 0, ("act", "actor", "actus", "acta", "acts", "apostolorum")),
    Book("epistula-ad-romanos", 0, ("rom", "romanos", "romans"), needs_verse=False),
    Book("epistula-i-ad-corinthios", 1, ("cor", "corr", "corinth", "corinthios", "corinthians")),
    Book("epistula-ii-ad-corinthios", 2, ("cor", "corr", "corinth", "corinthios", "corinthians")),
    Book("epistula-ad-galatas", 0, ("gal", "galat", "galatae", "galatas", "galatians"), needs_verse=False),
    Book("epistula-ad-ephesios", 0, ("eph", "ephes", "ephesios", "ephesians"), needs_verse=False),
    Book("epistula-ad-philippenses", 0, ("phil", "philip", "philipp", "philippenses", "philippians"), needs_verse=True),
    Book("epistula-ad-colossenses", 0, ("col", "coloss", "colossenses", "colossians"), needs_verse=True),
    Book("epistula-i-ad-thessalonicenses", 1, ("thess", "thessalonicenses", "thessalonians")),
    Book("epistula-ii-ad-thessalonicenses", 2, ("thess", "thessalonicenses", "thessalonians")),
    Book("epistula-i-ad-timotheum", 1, ("tim", "timoth", "timotheum", "timothy")),
    Book("epistula-ii-ad-timotheum", 2, ("tim", "timoth", "timotheum", "timothy")),
    Book("epistula-ad-titum", 0, ("tit", "titum", "titus"), needs_verse=True),
    Book("epistula-ad-philemonem", 0, ("phlm", "philem", "philemon", "philemonem")),
    Book("epistula-ad-hebraeos", 0, ("hebr", "heb", "hebraeos", "hebrews")),
    Book("epistula-catholica-iacobi", 0, ("jac", "iac", "jacob", "iacob", "iacon", "james"), needs_verse=True),
    Book("epistula-i-petri", 1, ("pet", "petr", "pt", "peter", "petri")),
    Book("epistula-ii-petri", 2, ("pet", "petr", "pt", "peter", "petri")),
    Book("epistula-i-ioannis", 1, ("jo", "jn", "joan", "ioan", "joann", "ioann", "ioannis", "joannis", "ioannes", "john", "joh", "io")),
    Book("epistula-ii-ioannis", 2, ("jo", "jn", "joan", "ioan", "joann", "ioann", "ioannis", "joannis", "ioannes", "john", "joh", "io")),
    Book("epistula-iii-ioannis", 3, ("jo", "jn", "joan", "ioan", "joann", "ioann", "ioannis", "joannis", "ioannes", "john", "joh", "io")),
    Book("epistula-iudae", 0, ("judae", "iudae", "jude", "iudas"), needs_verse=True),
    Book("apocalypsis-ioannis", 0, ("apoc", "apc", "apocalypsis", "revelation", "rev", "ap")),
)


def _lookup() -> dict[tuple[int, str], list[Book]]:
    table: dict[tuple[int, str], list[Book]] = {}
    for book in BOOKS:
        for token in book.tokens + book.extra:
            table.setdefault((book.ordinal, token), []).append(book)
    return table


_LOOKUP = _lookup()
_TOKENS = {token for _, token in _LOOKUP}

# Forms this module refuses on purpose, so a caller can report them instead of
# silently treating them as non-scriptural: a bare "Jud." is Judges or Jude,
# and a bare "Jud." is far more often a person than a book.
AMBIGUOUS = {
    "jud": "Iudices or Iudae; write Judic. or Iudae",
    "iud": "Iudices or Iudae; write Iudic. or Iudae",
}

_NUM = r"(?:[0-9]{1,3}|[IVXLCivxlc]{1,7})"
_ORDINAL_WORDS = {"prima": 1, "secunda": 2, "tertia": 3, "quarta": 4}

BOOK_RE = re.compile(
    r"(?<![\w])"
    # The numeral of a numbered book: "I Cor.", "1. Cor.", "1a. Cor.", "1ae Ioannis", "Prima ad Cor."
    r"(?:(?P<ord>[1-4](?:ae|[aª])?|[IVX]{1,3}|Prima|Secunda|Tertia|Quarta)(?:\.\s*|\s+))?"  # « 1.Io. » too: set tight
    r"(?:(?P<prep>[Aa]d|[Ii]n|[Ee]x)\s+)?"  # "ad Rom." / "in Ps." / "ex Ps."
    # The book's own token, then a separator: a dot ("Rom. 5", "Rom.5") or
    # whitespace ("Rom 5"). Without one there is no citation — "Isai." is not
    # "Isa" + the numeral "i".
    r"(?P<book>[A-Z][A-Za-z]{1,14})(?:\.\s*|\s+)"
    # "Act. Apost." / "Act. Ap.": the book's own second word.
    r"(?:(?:Apost(?:olorum)?|Ap)\.\s+)?"
    # "cap."/"caput" may drop the dot; a bare "c" is only "caput" with one,
    # or "Ps. cxv" would read as "Ps. c. xv" (and Psalm 118 as Psalm 18).
    r"(?:(?:c\.\s*|(?:cap|caput|capitulum)\.?\s*))?"
    r"(?P<chap>" + _NUM + r")(?![\w°])"
    # « Isa. 7. 3° His coming »: a number with its ° (or º, a letter) counts the list, it is no verse.
    # A verse: after ",", ":" or "."; the print usually labels it "v.",
    # "vers." or "nu." ("Act. II. v. 24" is verse 24, never verse 5).
    r"(?:"
    r"(?:\s*[,:.]\s*(?:(?:vers|verse|vv|v|n|nu|num)\.?\s*)?"
    r"|\s+(?:vers|verse|vv|v|n|nu|num)\.?\s*"
    # Some apparatus write chapter and verse apart, with no mark
    # between them: « Deut. XXXII 40 », « I Cor. II 10 ». Only a number that
    # the Vulgate has as a verse in that chapter is read as one.
    r"|\s+)"
    r"(?P<verse>" + _NUM + r")(?![\w°])"
    r"(?:\s*[-–]\s*(?P<verse2>" + _NUM + r")(?![\w°]))?"
    r")?"
)


def roman_value(numeral: str) -> int | None:
    """A Roman numeral's value, or None if it is not one (strict order: a
    numeral written IVIIL resolves to nothing rather than to a guess)."""
    if not numeral or not re.fullmatch(r"[IVXLCivxlc]{1,7}", numeral):
        return None
    values = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100}
    total, previous = 0, 0
    for character in reversed(numeral.upper()):
        value = values[character]
        if value < previous:
            total -= value
        else:
            total += value
            previous = value
    if total <= 0:
        return None
    # A numeral the strict parser accepts must also spell itself: "IIII" is
    # four in old prints, but "IC" is nobody's hundred and ninety-nine.
    canonical = _format_roman(total)
    if numeral.upper() not in (canonical, *_format_roman_weak(total)):
        return None
    return total


def _format_roman(value: int) -> str:
    out = []
    for letter, amount in (("C", 100), ("XC", 90), ("L", 50), ("XL", 40),
                           ("X", 10), ("IX", 9), ("V", 5), ("IV", 4), ("I", 1)):
        while value >= amount:
            out.append(letter)
            value -= amount
    return "".join(out)


def _format_roman_weak(value: int) -> tuple[str, str]:
    """The additive spellings old prints also use: IIII for four, VIIII for
    nine, XXXX for forty, LXXXX for ninety; and a bare run of I up to twelve."""
    run = "I" * value if value <= 12 else ""
    out = []
    for letter, amount in (("C", 100), ("L", 50), ("X", 10), ("V", 5), ("I", 1)):
        count, value = divmod(value, amount)
        out.append(letter * count)
    return "".join(out), run


def to_number(text: str) -> int | None:
    """A citation numeral, Arabic or Roman, as a number."""
    if text.isdigit():
        return int(text)
    return roman_value(text)


def _ordinal_value(text: str | None) -> int:
    if not text:
        return 0
    lowered = text.lower()
    if lowered in _ORDINAL_WORDS:
        return _ORDINAL_WORDS[lowered]
    value = to_number(re.sub(r"(?<=\d)(?:ae|[aª])$", "", text))
    return value if value in (1, 2, 3, 4) else 0


@dataclass(frozen=True)
class Candidate:
    """One scriptural citation found in a text."""

    start: int
    end: int
    display: str
    book: str
    chapter: int
    verse: int | None
    verse_end: int | None
    # The address the reader should land on, in the platform's own syntax.
    target: str

    @property
    def link(self) -> str:
        return f"[[{self.display}|{self.target}]]"


# A citation does not run on into the next paragraph: « [[Eph.⏎⏎I. 11| » is a seam in the text, or the number
# that opens the next paragraph read as the chapter (« Ethicorum.⏎⏎III. In responsione »). Either way, no link.
ACROSS_PARAGRAPHS = re.compile(r"\n[ \t]*\n")
# « ^[Editor's note: the print reads 1. Io. VI. 19; read 1. Io. V. 19.] »: the reading the note quotes is the print's
# slip, not a citation (house style rule 4: the print's numeral is never linked); the place it names after is.
PRINTS_READING = re.compile(r"\bthe print (?:reads|has)\s*[\"“«*]?\s*$", re.I)


def kept(candidates: list[Candidate], text: str) -> list[Candidate]:
    """The candidates that are citations: none runs into the next paragraph, none is the print's reading a note quotes."""
    return [c for c in candidates
            if not ACROSS_PARAGRAPHS.search(c.display) and not PRINTS_READING.search(text, max(0, c.start - 40), c.start)]


def find(
    text: str,
    chapter_verses: dict[str, dict[int, int]],
) -> list[Candidate]:
    """Every scriptural citation in ``text`` the Vulgate can settle.

    ``chapter_verses`` is {work key: {chapter: last verse}} from the live
    Vulgate outlines (``index()``). A reference to a
    chapter or verse the corpus does not hold is not returned: it stays text.
    """
    candidates: list[Candidate] = []
    position = 0
    while match := BOOK_RE.search(text, position):
        candidate = _candidate(match, text, chapter_verses)
        if candidate is not None:
            candidates.append(candidate)
        # « Thus 1 John 3 », « Et 1. Cor. 13 »: a capitalised word that is no book has taken the numeral of the book
        # after it as its chapter. Read on from that word, so the numeral is the book's (the Gospel is not the letter).
        # « Rom. IX, I. Cor. X »: the numeral the citation left out opens the next one. Read on from the citation's
        # own end, or linking the text a second time finds what the first pass skipped.
        if candidate is not None:
            position = candidate.end
        else:
            position = match.end() if match.group("book").lower() in _TOKENS else match.end("book")
    return _drop_overlaps(kept(candidates, text))


# « Num. » is also an editor's « number »: the paragraph of the work just cited, or a note of the apparatus.
# Where a note opens: after « ^[ » (and the note's own number, and the house's « (Printed p. 64) »), after a
# dash, after the label of an edition's notes.
_NOTE_OPENS = re.compile(
    r"(?:\^\[|[-–—]|(?P<label>(?:Leonine edition|Apparatus):))[\s*]*(?:\d+\.\s*)?(?:\(Printed p\. \d+\)\s*)?$"
)
# An apparatus that numbers its entries bare: « 3 Num. 49 (PL 42, 939). 4 Num. 36 et 41. »
_ENTRY_NUMBER = re.compile(r"(?:^|[\s\]])(?:\d{1,3}|[⁰¹²³⁴⁵⁶⁷⁸⁹]+)\s+$")
_RANGE_OR_COLON = re.compile(r"\s*(?:[-–]\s*\d|:)")


_SUMMARY_ENTRY = re.compile(r"[A-Za-zÀ-ÿ]{3}[.?]\*?[ \t]+Num\.\s*\d+\.?\*?[ \t]*(?:$|\*)", re.M)


def _counts_paragraphs(match: re.Match[str], text: str) -> bool:
    """Whether this « Num. » is a number and not the book.

    At the head of a note it is the paragraph of the work just cited, with a second number or none:
    « ibidem^[Num. 3.] », « VI *Ethic.*, cap. I^[Num. 5, 6. – S. Th. lect. I.] », « ^[48. Num. 23 (PL 10, 92 A).] »,
    « auct. Iordano a Saxon. - Num. 1. », « ^[Leonine edition: Num 1.] ». Without a verse it is a number too after
    an apparatus's entry number (« 4 Num. 36 et 41. ») and before a range or a colon that it heads
    (« **Num. 5–7:** *Summa sententiarum* », « Num. 4: *Prothemata* »).

    The book is cited in a sentence (« illud Num. 24. ubi refertur… », « (Num. 11.) »), with its verse in an
    apparatus (« 2 Num. 14, 18; Deut. 5, 9. »), or by its siglum, which has no stop (« ^[25. Num 23, 24.] »).
    """
    start = match.start("book")  # an entry's number before it was read as a book's numeral: Numbers has none
    before = text[max(0, start - 60):start]
    verse = bool(match.group("verse"))
    if opening := _NOTE_OPENS.search(before):
        siglum = match.group("book").lower() == "num" and text[match.end("book"):match.end("book") + 1] != "."
        return bool(opening.group("label")) or not (siglum and verse)
    if verse:
        return False
    if _ENTRY_NUMBER.search(before):
        return True
    heads = start == 0 or before.endswith(("\n", "*", ". "))
    # A question's summary points to its paragraphs: « *Refutatio Ludovici Molina.* Num. 1. » closing each entry.
    # ponytail: two such entries make a summary; a text that closes two paragraphs on the book loses those links
    if (re.search(r"[A-Za-zÀ-ÿ]{3}[.?]\*?[ \t]+$", before) and re.match(r"\.?\*?[ \t]*(?:\n|$|\*)", text[match.end("chap"):])
            and len(_SUMMARY_ENTRY.findall(text)) >= 2):
        return True
    # « …refellendis immorari. Num. 6. ait: «Si unusquisque Apostolorum… »: the author answered, in his number 6
    if heads and re.match(r"\.\s+(?:ait|inquit|dicit|addit|scribit|pergit|obiicit|respondet)\s*[:,]?\s*[«\"“*]",
                          text[match.end("chap"):]):
        return True
    if (start == 0 or before.endswith("\n")) and re.match(r"\.\s+[A-Z]", text[match.end("chap"):]):
        return True  # « Num. 1. Quia Prooemium… »: a paragraph opens on its own number
    return heads and bool(_RANGE_OR_COLON.match(text, match.end("chap")))


# An abbreviation a book shares with another work, known by the word before it.
_JOHN = {"jo", "jn", "joan", "ioan", "joann", "ioann", "ioannis", "joannis", "ioannes", "john", "joh", "io"}
# The office of a man who bears a book's name and a number: « Pope John IV », « the deacon John. I pray… »
_OFFICE = re.compile(r"(?i)\b(?:pope|papa[em]?|antipope|king|emperor|patriarch|bishop|abbot|deacon|under)\s+\(?$")
# What only a pope does, after the name: « John III, in his sole Letter », « Ioannes I. *Epist. ad Episcopos* »,
# « Ioann. II. Papa in epist. », « *Ioannes II* approved it »; and the decree before it: « ex decreto Ioan. VIII ».
_POPE_AFTER = re.compile(
    r"(?i)[.*,\s]*(?:papae?\b|(?:in\s+(?:an?|his|the)\s+(?:\w+\s+)?|in\s+)?(?:letter|ep\.|epist)|(?:eam\s+)?approv|(?:eam\s+)?approb)")
_DECREE = re.compile(r"(?i)\b(?:decreto|decree\s+of)\s+$")
_ANOTHER_WORK = (
    ({"act"}, re.compile(r"\b(?:Synod\w*|Concil\w*|Conc)\.?[\s*]*$")),  # « in VII. Synodo Act. 6 »: a council's session
    ({"rom"}, re.compile(r"\b(?:Synod\w*|Concil\w*|Conc)\.?[\s*]*$")),  # « Concil. Rom. V, can. XII »: a council held at Rome
    ({"marc"}, re.compile(r"(?i)\b(?:adv|advers\w*|contra|contr|cont|c)\.?[\s*]*$")),  # Tertullian against Marcion
    ({"ap", "apoc"}, re.compile(r"\bAct\.?\s*$")),  # « Act Ap 16, 31 »: the Acts of the Apostles
    ({"gen"}, re.compile(r"(?i)\b(?:contra|contr|cont|con|c)\.?[\s*]*$")),  # « S. Th. 4. con. Gen. c. 7 »: Contra Gentiles
    # « Augustinus lib. X. De Genes. cap. 23 », « et lib. VIII Gen. cap. 1 »: De Genesi ad litteram by its own books
    ({"gen", "genes", "genesis"}, re.compile(r"(?i)\blib(?:er|ri|ro|r|\.)?\.?[\s*]*(?:\d+|[ivxlc]+)\.?[\s*]*(?:de[\s*]+)?$")),
    (_JOHN, re.compile(r"\bepist\w*\.?[\s*]*$")),  # « in priori epist. Joann. cap. V »: a letter of his, not the Gospel
)
# « Concilium Chalcedonense Act. 11 », « in Sexta Synodo^[Act. IV » : a council's session (actio), wherever the
# council is named in the words before; the council of the Apostles is in the book (« Concilium Hierosolymitanum, Act. XV »).
_COUNCIL = re.compile(r"(?i)\b(?:synod|concil|conc\.|council)")
_OF_THE_APOSTLES = re.compile(r"(?i)apostol|[hi]ierosol|jerusal|\bluc")
# A work by its own books and chapters on a book of Scripture: « Augustinus 4. super Genes. c. 23 » (De Genesi ad
# litteram IV), « Gregorius in praefatione libri Iob cap. 2 » (the Moralia's preface), « Magister Histor., Liber
# Deut. c. 6 », « Magister Histor. (Petrus Comestor), I. Reg. c. 6 » (the Historia scholastica on that book).
_ON_THE_BOOK = re.compile(
    r"(?:\b(?:\d+|[IVXLC]+)\.?[\s*]*super|(?i:\bpr(?:ae|e)fat\w*\.?(?:[\s*]*libr\w*)?"
    r"|\bhistor\w*\.?(?:\s*\([^)]*\))?,?(?:\s*lib(?:er|ro|\.))?))[\s*]*(?:(?:[1-4]|[IV]{1,3})\.?\s*)?(?:[Ii]n\s+)?$")
# An edition's tome before the words: « ^[Le III. Ap. XX.] », « Pa XVI. 353 » (Reiser's sigla for the Leonine and
# Parma editions of St Thomas): what follows is a place in that edition, not a book of Scripture.
_EDITION_TOME = re.compile(r"\b(?:Le|Pa)\s+[IVXLC]+\.[\s*]*$")
# A work in numbered pieces on a book: the number after the book is the piece's.
_NUMBERED_PIECE = re.compile(r"\b(?:serm|hom|homil|tract|orat|enarr|quaest)\w*\.?[\s*]*(?:super[\s*]+)?$")


def _entry_number(match: re.Match[str], text: str) -> bool:
    """« ^[Apparatus: 1 I Tim. 2, 4. 2 Ioan. 1, 9. 3 *De sacramentis*… »: in an apparatus that numbers its entries
    bare, the 2 before « Ioan. » may be the entry's. Known by the entry before it."""
    number, start = int(match.group("ord")), match.start("ord")
    note = text[text.rfind("^[", 0, start) + 2:start]
    if not note.startswith("Apparatus:") or text[match.end("ord"):match.end("ord") + 1] == ".":
        return False
    if number == 1:
        return note.strip() == "Apparatus:"
    return bool(re.search(rf"[.)\]]\s+$", note) and re.search(rf"(?:Apparatus:|[.)\]])\s+{number - 1}\s+\S", note))


def _candidate(
    match: re.Match[str], text: str, chapter_verses: dict[str, dict[int, int]]
) -> Candidate | None:
    token = match.group("book").lower()
    ordinal = _ordinal_value(match.group("ord"))
    if token in AMBIGUOUS:
        return None
    books = _LOOKUP.get((ordinal, token)) or _LOOKUP.get((0, token)) or []
    # "Eccl. 3, 5" is Ecclesiastes or Ecclesiasticus; only the address decides.
    # A numbered book written without its numeral ("Cor. 13") names none.
    if not books or any(book.ordinal for book in books) and not ordinal:
        return None
    chapter = to_number(match.group("chap"))
    if chapter is None:
        return None
    if any(book.chapter_arabic for book in books) and not match.group("chap").isdigit():
        # A Roman chapter is the print's own numbered paragraph ("Num. II."),
        # unless a verse follows after a period: "Num. XXIV. 2" is Scripture.
        between = text[match.end("chap"):match.start("verse")] if match.group("verse") else ""
        if not (match.group("verse") and "." in between and "," not in between):
            return None
    # "Is. l. III" is Isaiah, book III: a bare « l. » is liber/lectio in these
    if any(book.chapter_arabic for book in books) and _counts_paragraphs(match, text):
        return None
    start = match.start("ord") if match.group("ord") else match.start("prep") if match.group("prep") else match.start("book")
    before = text[max(0, start - 40):start]
    if any(token in tokens and governor.search(before) for tokens, governor in _ANOTHER_WORK):
        return None
    if not match.group("verse") and not match.group("ord") and (_OFFICE.search(before) or re.search(
            rf"(?i)\b(?:pope|papa[em]?)\s+{re.escape(match.group('book'))}\.?\s+{re.escape(match.group('chap'))}(?![\w])", text)):
        return None  # « Pope John IV. », « papa Ioan. 2. in extravaganti », and « John IV. » wherever the text names that pope
    if token in _JOHN and not match.group("verse") and not match.group("ord") and (
            _DECREE.search(before) or _POPE_AFTER.match(text, match.end("chap"))):
        return None
    if not match.group("verse") and re.match(r"[,.]?\s*lect(?:ure|\.)", text[match.end():]):
        return None  # « Sanctus Thomas I Cor. xi, lect. 3 », « In 1 Cor c. 13 lect. 4 »: his lecture on the chapter
    if _EDITION_TOME.search(text[max(0, match.start("book") - 20):match.start("book")]):
        return None  # « Le III. Ap. XX »: the Leonine edition's tome III (not the ordinal of a book), its appendix XX
    if token == "eccles" and re.search(r"\b(?:unit|[Hh]ist)\w*\.?[\s*]*$", before):
        return None  # « Aug. de unit. Eccles. c. 19 », « Eusebius lib. III hist. Eccles. cap. 21 »: of the Church
    if _ON_THE_BOOK.search(before) and books[0].key != "psalmi":
        return None  # the chapter after the book is that work's own
    if match.group("chap").islower() and (
            match.group("book") == "Ex" and text[match.end("book"):match.end("book") + 1] != "."
            or match.group("chap") == "v" and re.match(r"\.\s*g\.", text[match.end("chap"):])
            or match.group("chap") == "v" and not match.group("verse")
            and re.match(r"\.\s+[A-Z][a-zà-ÿ]+,\s*\*", text[match.end("chap"):])):
        # « Ex vi primi miraculi » (by force of), « iudex Ecclesiasticus v. g. dimittit » (verbi gratia),
        # « Cf. Joh. v. Müller, *Allg. Gesch.* » (von: an author and his book)
        return None
    # « locus satis tractatus ad Rom. 9 » is the passage treated: a piece is ON a book (« tract. in Ioan. »)
    if ((piece := _NUMBERED_PIECE.search(before)) and (match.group("prep") in ("in", "In") or "super" in piece.group(0))
            and books[0].key != "psalmi"):
        return None  # « Bern. serm. in Cant. 1, n. 8 »: his first sermon, not the first chapter (a psalm names its sermon)
    if match.group("book") == "MT" and not text[:start].split()[-1:] == [w for w in text[:start].split()[-1:] if w.isupper()]:
        return None  # « seraphim MT. 6 Seraph] » : two manuscripts of an apparatus; Matthew in capitals only in a line of capitals
    if (
        token in _JOHN
        and re.match(r"[1-3]\.", match.group(0))
        and text[max(0, start - 2):start] == "^["
        and text[match.end("book"):match.end("book") + 1] != "."
    ):
        # « veritatis."^[3. Io 1, 14.] »: where notes are numbered and books go by their sigla, note 3 on the
        # Gospel or the third letter; the text does not say. (« ^[1. Ioan. 2.] » in an old margin is the letter.)
        return None
    if token in _JOHN and (match.group("ord") or "").isdigit() and _entry_number(match, text):
        return None  # entry 2 on the Gospel, or the second letter with its entry's number lost: the text does not say
    if match.group("prep") in ("in", "In") and (
            match.group("ord") and re.search(r"(?i)\b(?:lib|l)\.\s*$", before)
            or re.search(r"(?i)\b(?:lib|l)\.\s*(?:\d+|[IVXLC]+)\.?\s*$", before)
            ) or not match.group("prep") and re.search(r"(?i)\b(?:lib|l)\.\s*(?:\d+|[IVXLC]+)\.?\s+in\s+$", before):
        return None  # « Cyrillus lib. XI in Jo. cap. 20 », « lib. 6. in Ioan. cap. 14 »: book and chapter of his commentary
    if match.group("prep") in ("in", "In") and match.group("verse") and re.match(r"\.?\s*c\.\s*\d", text[match.end():]):
        return None  # « Cyrill. Alex. in Io. IX. 1. c. 10 »: his commentary by its own book and chapter, no verse of John
    wide = text[max(0, start - 90):start]
    if (token == "act" and _COUNCIL.search(wide) and not _OF_THE_APOSTLES.search(wide)
            and not (match.group("chap").isdigit() and (match.group("verse") or "").isdigit())):
        return None
    # "Is. l. III" is Isaiah, book III: a bare « l. » is liber/lectio in these
    # prints, not the numeral 50. (The same guard as « c. » for caput.)
    if match.group("chap").lower() == "l" and text[match.end("chap"):match.end("chap") + 1] == ".":
        return None
    verse = to_number(match.group("verse")) if match.group("verse") else None
    verse_end = to_number(match.group("verse2")) if match.group("verse2") else None
    if match.group("verse") == "l" and text[match.end("verse"):match.end("verse") + 1] == ".":
        verse = verse_end = None  # « in Io. VI. l. V »: lectio V on the chapter, not its fiftieth verse

    def places(books: list[Book]) -> tuple[list, list]:
        settled, chapter_only = [], []
        for book in books:
            chapters = chapter_verses.get(book.key)
            if not chapters or chapter not in chapters:
                continue
            limit = chapters[chapter]
            if verse is not None and 1 <= verse <= limit and (
                    verse_end is None or verse <= verse_end <= limit):
                settled.append((book, verse, verse_end))
            elif not book.needs_verse:
                chapter_only.append((book, None, None))
        return settled, chapter_only

    settled, chapter_only = places(books)
    # « Church.  3. Io 21, 15-17 », « probat 1. ex Ioan. v. v. 43 »: a numeral that counts the arguments, not the
    # letters of John. « 1. in », « 1. ex » never number a book (« In 1 ad Cor. » does). Otherwise the numeral is the
    # book's, unless it opens a sentence, that book has no such place and the Gospel has the very verse. A chapter
    # alone settles nothing: « 2. Io. 9 » is the ninth verse of the second letter, not the Gospel's ninth chapter.
    if ordinal and books[0].ordinal:
        plain = places(_LOOKUP.get((0, token), []))
        if (match.group("prep") or "").lower() in ("in", "ex"):
            settled, chapter_only = plain
        # (« Eph. VI. 12; 1. Io. VI. 19; 1. Cor. II. 6 »: in a list the numeral is the book's, whatever the place)
        elif not settled and not chapter_only and plain[0] and re.search(r"(?:^|[.:—\n])\s*$", text[:match.start()]):
            settled, chapter_only = plain
    # « 2. Io. 9 », « Iudae 6 »: a book of one chapter is cited by the verse alone, so the chapter it lacks is the
    # verse (« 2. ex Io. 9 » is argument 2 on John 9, and its « ex » says so).
    if (not settled and not chapter_only and verse is None and len(books) == 1
            and (match.group("prep") or "").lower() not in ("in", "ex")
            and set(only := chapter_verses.get(books[0].key, {})) == {1} and 1 < chapter <= only[1]):
        start = match.start("ord") if books[0].ordinal else match.start("book")
        return Candidate(start, match.end("chap"), text[start:match.end("chap")], books[0].key, 1, chapter, None,
                         f"{books[0].key}:1:{chapter}")
    # A verse the Vulgate does not hold there leaves the chapter; an address
    # two books can carry is no link at all.
    candidates = settled or chapter_only
    if len({book.key for book, _, _ in candidates}) != 1:
        return None
    book, verse, verse_end = candidates[0]
    # The number was read but the chapter has no such verse: it is not a verse
    # of this citation, so it stays outside the link (« Rom. 5, 99 »).
    end = match.end() if verse is not None else match.end("chap")
    # « Act. II. V. 24. »: a small Roman numeral before another number is the
    # print's verse label (« V. » = « vers. »), not verse 5. Link the chapter.
    if (verse is not None and not match.group("verse").isdigit() and verse <= 5
            and re.match(r"[\s.,:;]*\d", text[end:])):
        verse = verse_end = None
        end = match.end("chap")
    # « Matt. 16: I will give », « Gal. II: I live »: a capital I before a lower-case word
    # opens the English quotation; it is not verse 1.
    # « … Rom. XI.⏎⏎8. Praeterea »: a number past a line break numbers the next paragraph.
    if verse is not None and (
            "\n" in text[match.end("chap"):match.start("verse")]
            or match.group("verse") == "I" and re.match(r"\s+[a-z]", text[match.end("verse"):])):
        verse = verse_end = None
        end = match.end("chap")

    # « August. in Ps. 134. n. 4 », "Hilary on Ps. II, n. 2": the number of a paragraph of his commentary on the
    # psalm, not a verse. (« Io. cap. 6. n. 45 », with no « in », is the verse.) Under an exposition named nearby
    # (« Enarrationes in Psalmos, Psalmus XVIII, n. 7 », « in Ps. 118. litt. 2. n. 6; Ps. 129. n. 7 ») it is too.
    if (verse is not None and re.search(r"\bn\w*\.?\s*$", text[match.end("chap"):match.start("verse")])
            and (match.group("prep") in ("in", "In") or re.search(r"(?i)\bon\s+$", before)
                 or book.key == "psalmi" and re.search(r"(?i)\b(?:enarr\w*|in\s+Ps\w*)", wide))):
        verse = verse_end = None
        end = match.end("chap")

    # « Enarr. in Ps. 49, 2; ML 36, 565 », « Tractatus in Ps 118, 14 »: a Father's exposition is cited by the psalm
    # and its own paragraph. (« Enarrat. in Psalm. ciii, vers. 14 » names the verse; so does « Enarr. in Ps. 68, 3,
    # sermo 1, n. 4 » and « Enarrat. in Ps. 57, 9. n. 18 », where the paragraph follows.)
    if (verse is not None and match.group("prep") in ("in", "In") and book.key == "psalmi"
            and re.search(r"(?i)\b(?:enarr|tract)\w*\.?[\s*]*$", before)
            and not re.search(r"(?i)\bv\w*\.?\s*$", text[match.end("chap"):match.start("verse")])
            and not re.match(r"[,.]\s*(?:serm|n\.)", text[match.end():])):
        verse = verse_end = None
        end = match.end("chap")

    # « Heb. VIII. IX. », « Iosue cap. III, IV », « Ephes. I. III. IV. V. »: after a Roman chapter a Roman numeral
    # in the same case, with no « vers. », is the next chapter cited. A verse is in Arabic, labelled, or in the
    # other case (« Rom. V, xii »).
    if (verse is not None and not match.group("chap").isdigit() and not match.group("verse").isdigit()
            and match.group("chap").isupper() == match.group("verse").isupper()
            and not re.search(r"[a-z]", text[match.end("chap"):match.start("verse")])):
        verse = verse_end = None
        end = match.end("chap")

    # « Coloss. 3. 1. Petri 1 », « Rom. 9. 1. Cor. 10 »: the numeral of the numbered book that follows, not a verse
    if (verse is not None and verse <= 4 and verse_end is None
            and (after := re.match(r"\.?\s*(?:ad\s+)?([A-Z][A-Za-z]{1,14})(?:\.\s*|\s+)(?:c(?:ap)?\.\s*|ch(?:ap(?:ter)?)?\.?\s*)?(?:\d+|[IVXLCivxlc]+)(?![\w])",
                                text[match.end():]))
            and any(b.ordinal for b in _LOOKUP.get((verse, after[1].lower()), []))):
        verse = None
        end = match.end("chap")

    # « Levit. 4, 5 et 6 », "John 14, 15, and 16": three numbers running on are chapters, and the link is the first
    # (« Cantic. VI, 7 et 8 » is a chapter and two verses: the print changes numerals for the verse)
    # « Levitici 15. 18. 20. et Ezech. 18 », « Genesis 18. 19. 28. 32. »: numbers set off by stops alone are chapters
    # or verses (« 1 Petr. 1. 18. 19. »), and the chapter is the link that is true of both
    if (verse is not None and verse_end is None and match.group("chap").isdigit() and match.group("verse").isdigit()
            and (verse == chapter + 1
                 and (more := re.match(r"\.?,?\s*(?:et|and|y|&)\s+(\d+)(?![\w])", text[match.end():]))
                 and int(more[1]) == verse + 1
                 or re.fullmatch(r"\.\s*", text[match.end("chap"):match.start("verse")])
                 and re.match(r"\.\s*\d+\.(?!\s*\d+\s*[,:])", text[match.end():]))):
        verse = None
        end = match.end("chap")

    if verse is not None:
        span = f"{chapter}:{verse}"
        if verse_end is not None and verse_end > verse:
            span = f"{span}-{chapter}:{verse_end}"
        target = f"{book.key}:{span}"
    else:
        target = f"{book.key}:caput.{chapter}"
    # A numeral before an unnumbered book is the note's own number ("3 Gen.
    # 2, 17" in a footnote list), never part of the citation.
    start = match.start()
    if match.group("ord") and not book.ordinal:
        start = match.start("prep") if match.group("prep") else match.start("book")
    display = text[start:end]
    return Candidate(
        start=start,
        end=end,
        display=display,
        book=book.key,
        chapter=chapter,
        verse=verse,
        verse_end=verse_end,
        target=target,
    )


def _drop_overlaps(candidates: list[Candidate]) -> list[Candidate]:
    """The longest match wins where two overlap ("I Cor. 13" over "Cor. 13")."""
    out: list[Candidate] = []
    for candidate in sorted(candidates, key=lambda c: (c.start, -(c.end - c.start))):
        if out and candidate.start < out[-1].end:
            continue
        out.append(candidate)
    return out


# A link, with the printed bracket `link` keeps in its display: « [[[1 Cor 1:12]|epistula-i-ad-corinthios:1:12]] ».
_A_LINK = r"\[\[(?:\[[^\[\]]*\])?[^\]]*\]\]"
_ALREADY = re.compile(_A_LINK + r"|\{\{[^}]*\}\}|`[^`]*`")
_LINK = re.compile(_A_LINK)
_MILESTONE = re.compile(r"\{\{[^}]*\}\}")


# The text as the reader shows it, every link's target dropped (the reader's own rule, a printed
# bracket kept in the display): one parser for the whole library.
plain = alignment.link_display


def link_count(text: str) -> int:
    """Links a text already carries: the parity gate's own count."""
    return len(_LINK.findall(text))


def find_links(
    text: str,
    chapter_verses: dict[str, dict[int, int]],
    drop_targets: frozenset[str] = frozenset(),
) -> list[Candidate]:
    """The citations that may be linked, of Scripture and of the library's
    other works (``citations.find``): not inside a link, milestone or code,
    and not among the targets the platform refused."""
    from exscriptor import citations  # citations imports this module
    protected = [(m.start(), m.end()) for m in _ALREADY.finditer(text)]
    # The finders read the words, as before any link was made: a link's target between two citations
    # changed what the second hung from, and it was found only once its neighbour was linked
    # (Supplementum q. 70, « in I de Anima^[Cf. Part. I, qu. XCIII »). Each find is then put back in the text.
    shown, back, cursor = [], [], 0
    for start, display, display_end, end in alignment.links(text):
        for lo, hi in ((cursor, start), (display, display_end)):
            shown.append(text[lo:hi])
            back.extend(range(lo, hi))
        cursor = end
    shown, back = "".join(shown) + text[cursor:], [*back, *range(cursor, len(text) + 1)]
    verses = find(shown, chapter_verses)
    out = []
    for c in _drop_overlaps(verses + citations.find(shown, others=[(c.start, c.end) for c in verses])):
        start, end = back[c.start], back[c.end - 1] + 1
        if text[start:end] != c.display or any(a < end and start < b for a, b in protected) or c.target in drop_targets:
            continue  # inside a link, milestone or code, or across a link's edge
        c = dataclasses.replace(c, start=start, end=end)
        if not breaks_emphasis(text, c):
            out.append(c)
    return out


def contradicted(text: str, chapter_verses: dict[str, dict[int, int]]) -> list[tuple[str, str, str]]:
    """(display, target, the finder's target or "") for each Scripture link the finder does not make at its place:
    the words cite another place, or no citation at all (« Pope John XI » linked to John 11). The finders read the
    words as ``find_links`` does, every link reduced to its display; a library link is not read here."""
    from exscriptor import citations  # citations imports this module
    shown, spans, cursor = [], [], 0
    for start, display, display_end, end in alignment.links(text):
        shown.append(text[cursor:start])
        at = sum(map(len, shown))
        shown.append(text[display:display_end])
        spans.append((at, at + display_end - display, text[display:display_end], text[display_end + 1:end - 2].strip()))
        cursor = end
    shown = "".join(shown) + text[cursor:]
    verses = find(shown, chapter_verses)
    found = _drop_overlaps(verses + citations.find(shown, others=[(c.start, c.end) for c in verses]))
    out = []
    for at, to, display, target in spans:
        if target.split(":")[0] not in chapter_verses:
            continue
        here = [c for c in found if c.start < to and c.end > at]
        if any(_same_place(c.target, target) for c in here):
            continue
        if here or not (_stands(display, target, _above_note(shown, at))
                        or _names_chapter(display, target) and not _OFFICE.search(shown[max(0, at - 40):at])):
            out.append((display, target, here[0].target if here else ""))
    return out


def _same_place(read: str, target: str) -> bool:
    """The same place, or the chapter of it: « II Pet. I » linked, « v. 19 » after it; « 1. Io. 1. 3. 7 » read as chapter 1."""
    if read == target:
        return True
    (book, _, a), (other, _, b) = read.partition(":"), target.partition(":")
    whole = [p.startswith("caput.") for p in (a, b)]
    return book == other and any(whole) and not all(whole) and a.removeprefix("caput.").split(":")[0] == b.removeprefix("caput.").split(":")[0]


def _names_chapter(display: str, target: str) -> bool:
    """Whether the link's own words name the book and the chapter it goes to, in a form the finder leaves alone because
    it would guess (« Titus 1 », « Philipp. 2 »: a book whose bare chapter needs a verse) or has no pattern for
    (« Apocalypse XXI », « cap. 5. ad Ephes. »). Finding a citation needs that caution; a link already made does not."""
    key, _, place = target.partition(":")
    chapter = re.fullmatch(r"caput\.(\d+)", place)
    books = [b for b in BOOKS if b.key == key]
    if not chapter or not books:
        return False
    if any(m["book"].lower() in _TOKENS for m in BOOK_RE.finditer(display)) and not any(b.needs_verse or b.ordinal for b in books):
        return False
    names = {t.replace("j", "i") for b in books for t in b.tokens + b.extra}
    stems = tuple(n[:4] for n in names if len(n) > 3)
    numbers = {to_number(n) for n in re.findall(rf"(?<!\w){_NUM}(?!\w)", re.sub(r"\bcc?\.", " ", display))}
    wanted = {int(chapter[1])} | {b.ordinal for b in books if b.ordinal}
    return wanted <= numbers and any(w in names or w.startswith(stems)
                                     for w in re.findall(r"[^\W\d_]+", display.lower().replace("j", "i")))


def _above_note(text: str, at: int) -> str:
    """The body's last words before the anchor of the footnote whose definition ``at`` stands in, in its paragraph:
    « Matth. autem cap. XI[^9] », the note being « [^9]: v. 27. » Empty outside a definition."""
    note = re.match(r"\[\^([^\]]+)\]:", text[text.rfind("\n", 0, at) + 1:])
    anchor = re.search(re.escape(f"[^{note[1]}]") + "(?!:)", text) if note else None
    return text[max(0, anchor.start() - 300):anchor.start()].split("\n\n")[-1] if anchor else ""


def _stands(display: str, target: str, above: str) -> bool:
    """Whether a form the finder has no pattern for names its target all the same: the verse stands in the link's own
    words, the chapter and the book there or above the note (« v. 27 » under « Matth. cap. XI », « *Galatians* 5.22 »,
    « Ioann., XXI, 25 »). A form the finder reads and refuses is refused here too. Which letter of a numbered book is
    meant (« ad Corinthios ») is not checked."""
    key, _, place = target.partition(":")
    numbers = re.fullmatch(r"(\d+):(\d+)(?:-\d+:(\d+))?", place)
    read = [m for m in BOOK_RE.finditer(display) if m["book"].lower() in _TOKENS]
    if not numbers or read:
        return False

    def numerals(words: str) -> set[int | None]:
        words = re.sub(r"\b(?:vv?|cc?|ll?|n)\.", " ", words)  # « v. », « c. », « l. » are labels here
        return {to_number(n) for n in re.findall(rf"(?<!\w){_NUM}(?!\w)", words)}

    names = {token.replace("j", "i") for book in BOOKS if book.key == key for token in book.tokens + book.extra}
    stems = tuple(name[:4] for name in names if len(name) > 3)
    chapter, *verses = (int(n) for n in numbers.groups() if n)
    return (set(verses) <= numerals(display) and chapter in numerals(display) | numerals(above)
            and any(word in names or word.startswith(stems)
                    for word in re.findall(r"[^\W\d_]+", f"{above} {display}".lower().replace("j", "i"))))


def breaks_emphasis(text: str, candidate: Candidate) -> bool:
    """Whether linking the citation would leave its italic markers literal.

    These prints set a citation in italics and then a superscript note number:
    `*Deut. xxx*¹⁵⁻¹⁸`. A link inside the run puts `[` before the closing `*`,
    and CommonMark then refuses to close the emphasis (`]` + `¹` is neither
    right-flanking nor followed by punctuation), so the reader would show
    stray asterisks. The citation stays plain instead.
    """
    left = candidate.start
    while left > 0 and text[left - 1] == "*":
        left -= 1
    stars = candidate.start - left
    if stars == 0 or not text.startswith("*" * stars, candidate.end):
        return False
    after = text[candidate.end + stars:candidate.end + stars + 1]
    return bool(after) and (after.isalnum() or after.isdigit())


def link(
    text: str,
    chapter_verses: dict[str, dict[int, int]],
    drop_targets: frozenset[str] = frozenset(),
) -> tuple[str, list[Candidate]]:
    """The text with every settled scriptural citation linked, and the links.

    Display text is untouched: `plain(result) == plain(text)`. One text on its
    own: a translation with another language of the same section goes through
    `link_section`, which keeps the languages' link counts equal.
    """
    found = find_links(text, chapter_verses, drop_targets)
    return _join(text, found), found


def link_section(
    languages: dict[str, str],
    chapter_verses: dict[str, dict[int, int]],
    drop_targets: frozenset[str] = frozenset(),
    fixed: frozenset[str] = frozenset(),
) -> dict[str, tuple[str, list[Candidate], list[Candidate]]]:
    """Link one section's languages so every language carries the same links.

    ``parity`` counts links per section and fails when the languages differ, so
    a citation is linked only where **every** language of the section prints
    it, as many times as the scarcest language prints it. The third element of
    each value is what was left plain: a citation the Latin prints and a
    translation does not, which is the translation's own gap, never a guess.

    Two languages print the same citation when the address is the same, or,
    failing that, the book and chapter: a medieval text cites « Hebr. XI » and
    its translator "Hebrews 11.6". Each then links to the address it prints
    (William de la Mare with Simpson's English: 68 citations left plain by
    the exact rule, 2026-12-11).

    A language in ``fixed`` is live text this batch cannot change (the Latin a
    new translation pairs with): it gains no link, and the others gain only as
    many of a target as it already carries. Links a text already has count
    toward its target, so a translation of linked Latin is linked to match.

    Returns {language: (linked text, links added, citations left plain)}.
    """
    texts = {language: text for language, text in languages.items() if text}
    if not texts:
        return {}
    found = {language: [] if language in fixed else find_links(text, chapter_verses, drop_targets)
             for language, text in texts.items()}
    kept = found
    if len(texts) > 1:
        have = {language: Counter(_linked_targets(text)) for language, text in texts.items()}
        want = {target: min(have[language][target]
                             + sum(c.target == target for c in found[language]) for language in texts)
                for target in {c.target for candidates in found.values() for c in candidates}}
        kept = {language: _first_each(candidates, Counter(
                    {target: n - have[language][target] for target, n in want.items()}))
                for language, candidates in found.items()}
        # second pass, by book and chapter, over what the exact pass left on both sides
        rest = {language: [c for c in found[language] if c not in kept[language]] for language in texts}
        # a psalm whose every side gives a verse, and not the same verse, is two psalms: a translation may number
        # the Psalter by the Hebrew (Deane's Proslogion « Psalms xxxvi. 8 » for the Vulgate's 35, 9, beside the
        # Latin's « Psal. XXXVI, 39 »). A side that cites the psalm alone (« Psalmi XLV ») still pairs by chapter.
        cited = {_chapter(c.target) for language in texts for c in rest[language]
                 if c.target.startswith("psalmi:caput.")}
        rest = {language: [c for c in candidates if not c.target.startswith("psalmi:") or _chapter(c.target) in cited]
                for language, candidates in rest.items()}
        spare = {language: Counter(_chapter(t) for t in (have[language] - Counter(want)).elements())
                 for language in texts}
        chapters = {language: Counter(_chapter(c.target) for c in rest[language]) for language in texts}
        budget = {chapter: min(spare[language][chapter] + chapters[language][chapter] for language in texts)
                  for chapter in set().union(*chapters.values())}
        for language in texts:
            left = Counter({chapter: n - spare[language][chapter] for chapter, n in budget.items()})
            for candidate in rest[language]:
                if left[_chapter(candidate.target)] > 0:
                    left[_chapter(candidate.target)] -= 1
                    kept[language].append(candidate)
            kept[language].sort(key=lambda c: c.start)
    out = {}
    for language, text in texts.items():
        added = kept[language]
        skipped = [candidate for candidate in found[language] if candidate not in added]
        out[language] = (_join(text, added), added, skipped)
    return out


def _linked_targets(text: str) -> list[str]:
    """The target of every link the text carries, read as ``plain`` reads them
    (a printed bracket in the display included)."""
    out, cursor = [], 0
    while (opening := text.find("[[", cursor)) >= 0 and (closing := text.find("]]", opening + 2)) >= 0:
        inner = text[opening + 2:closing]
        if "[[" in inner:  # no link opens here (``alignment.link_display``): try the next « [[ »
            cursor = opening + 2
            continue
        if "|" in inner:
            out.append(inner.split("|", 1)[1].strip())
        cursor = closing + 2
    return out


def _chapter(target: str) -> str:
    """A target's book and chapter: ``epistula-ad-hebraeos:11`` for both ``…:caput.11`` and ``…:11:6``."""
    key, _, locus = target.partition(":")
    return f"{key}:{locus.removeprefix('caput.').split(':')[0]}"


def _first_each(
    candidates: list[Candidate], budget: Counter[str]
) -> list[Candidate]:
    """The first ``budget[target]`` candidates of each target, in text order."""
    left = Counter(budget)
    out = []
    for candidate in candidates:
        if left[candidate.target] > 0:
            left[candidate.target] -= 1
            out.append(candidate)
    return out


def _join(text: str, candidates: list[Candidate]) -> str:
    out, cursor = [], 0
    for candidate in candidates:
        start, end = _bracketed(text, candidate)
        out.append(text[cursor:start])
        out.append(f"[[{text[start:end]}|{candidate.target}]]")
        cursor = end
    out.append(text[cursor:])
    return "".join(out)


def _bracketed(text: str, candidate: Candidate) -> tuple[int, int]:
    """A citation the print sets in square brackets is linked with them.

    `[Rom. 4]` becomes `[[[Rom. 4]|epistula-ad-romanos:caput.4]]`, not
    `[[[Rom. 4|…]]]`: the reader's parser starts at the first `[[`, so a link
    opened right after the printed bracket would swallow it into the display.
    """
    # A note opener ("^[") is not a printed bracket: absorbing it would make
    # the note begin "[[[", not a citation in brackets.
    if (candidate.start > 0 and text[candidate.start - 1] == "["
            and not (candidate.start > 1 and text[candidate.start - 2] == "^")):
        closing = re.match(r"[\s.,;]*\]", text[candidate.end:])
        if closing:
            return candidate.start - 1, candidate.end + closing.end()
    return candidate.start, candidate.end


# --------------------------------------------------------------------------
# The address space, and a manifest's texts.
# --------------------------------------------------------------------------

INDEX = Path(__file__).with_name("verse-index.json")


@functools.lru_cache(maxsize=None)
def index(path: Path = INDEX) -> dict[str, dict[int, int]]:
    """{book work key: {chapter: last verse}} as the corpus held it when the file was refreshed."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return {key: {int(chapter): verses for chapter, verses in chapters.items()}
            for key, chapters in data.items()}


def load(path: Path | None = None) -> dict[str, dict[int, int]]:
    """``index`` under the name scriptorium's scripts call (``scripture_index.load``)."""
    return index(Path(path) if path else INDEX)


def build(api: str | None = None) -> dict[str, dict[int, int]]:
    """The index read from the live outlines (``ref_last`` of each chapter section)."""
    from exscriptor import snapshot  # snapshot imports manifest, which imports this module
    api = api or snapshot.credential("SCHOLA_API_URL", required=False) or snapshot.API
    out: dict[str, dict[int, int]] = {}
    for book in BOOKS:
        try:
            outline = snapshot.get(api, f"/api/works/{book.key}/outline")
        except SystemExit as error:
            print(f"{book.key}: {error}", file=sys.stderr)
            continue
        chapters: dict[int, int] = {}
        for section in outline.get("sections") or []:
            last = section.get("ref_last")
            if not last or ":" not in last:
                continue
            chapter, verse = last.split(":", 1)
            if chapter.isdigit() and verse.isdigit():
                chapters[int(chapter)] = max(chapters.get(int(chapter), 0), int(verse))
        if chapters:
            out[book.key] = dict(sorted(chapters.items()))
    return out


def pending(languages: dict[str, str], fixed: frozenset[str] = frozenset(),
            chapter_verses: dict[str, dict[int, int]] | None = None) -> dict[str, tuple[str, list[Candidate]]]:
    """{language: (linked text, links added)} for one section; a language with nothing to add is left out."""
    if not set(languages) - fixed:
        return {}
    done = link_section(languages, chapter_verses or index(), fixed=fixed)
    return {language: (text, added) for language, (text, added, _) in done.items() if added}


def sections(manifest: dict, sources=()) -> dict[str, tuple[dict[str, dict], dict[str, str]]]:
    """{section key: ({language: text record}, {language: live text the batch does not carry})}.

    ``sources`` are live snapshots (preflight's ``--source``): a language they hold and the
    batch does not is fixed, as ``parity`` reads it."""
    records: dict[str, dict[str, dict]] = defaultdict(dict)
    for key, record in ledger.text_records(manifest):
        if record.get("language") and isinstance(record.get("content"), str):
            records[key][record["language"]] = record
    live: dict[str, dict[str, str]] = defaultdict(dict)
    for doc in sources:
        for key, language, content in ledger.manifest_texts(doc):
            if key in records and language not in records[key]:
                live[key].setdefault(language, content)
    return {key: (langs, live[key]) for key, langs in records.items()}


def link_manifest(manifest: dict, sources=()) -> list[tuple[str, str, Candidate]]:
    """Link every settled citation in the manifest's texts, in place; returns (key, language, link)."""
    out = []
    for key, (records, live) in sections(manifest, sources).items():
        texts = {language: record["content"] for language, record in records.items()}
        for language, (text, added) in pending(texts | live, frozenset(live)).items():
            records[language]["content"] = text
            out += [(key, language, candidate) for candidate in added]
    return out


def anchors_pages(manifest: dict) -> bool:
    return any(w.get("facsimile") or any(o.get("op") == "set_facsimile" for o in w.get("operations") or [])
               for w in manifest.get("works") or [])


app = typer.Typer(add_completion=False, help="Scripture citations linked to the Vulgate works.")


@app.command("link")
def link_command(
    manifest: Annotated[Path, typer.Argument(help="A manifest no builder recorded (an edit, a translation)")],
    source: Annotated[list[Path], typer.Option(help="Live snapshot the batch pairs with (as preflight's --source)")] = None,
) -> None:
    """Link the manifest's Scripture citations in place, display unchanged."""
    from exscriptor.preflight import default_work_dir
    work = default_work_dir(manifest)
    built = json.loads((work / "BUILD.json").read_text(encoding="utf-8")) if (work / "BUILD.json").is_file() else {}
    if manifest.name in built:
        sys.exit(f"REFUSED: exscriptor.build wrote {manifest.name}, and links as it builds: "
                 f"python3 -m exscriptor.build {work} --force")
    m = json.loads(manifest.read_text(encoding="utf-8"))
    added = link_manifest(m, [json.loads(p.read_text(encoding="utf-8")) for p in source or []])
    if added and anchors_pages(m):
        sys.exit(f"REFUSED: {manifest.name} anchors page scans to its text, and {len(added)} link(s) would move "
                 "them: rebuild it with the builder that wrote it")
    if added:
        manifest.write_text(json.dumps(m, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    other = sum(c.target.split(":")[0] not in index() for _, _, c in added)
    print(f"{manifest}: {len(added) - other} Scripture citation(s) linked" + (f", {other} of other library works" if other else ""))


@app.command("index")
def index_command(
    out: Annotated[Path, typer.Option(help="Where to write it (default: the packaged file)")] = INDEX,
    api: Annotated[str | None, typer.Option(help="Platform API (default SCHOLA_API_URL)")] = None,
) -> None:
    """Refresh verse-index.json from the live Vulgate outlines."""
    built = build(api)
    # a partial index would silently unlink every book it lacks: keep the old file
    if missing := [book.key for book in BOOKS if book.key not in built]:
        sys.exit(f"REFUSED: not live or unreadable: {', '.join(missing)}; {out} unchanged")
    out.write_text(json.dumps(built, ensure_ascii=False, indent=0) + "\n", encoding="utf-8")
    print(f"{len(built)} book(s), {sum(len(c) for c in built.values())} chapter(s) -> {out}")


if __name__ == "__main__":
    app()
