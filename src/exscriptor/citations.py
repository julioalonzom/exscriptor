"""Citations of works in the library, linked to the passage they name.

The rule (corpus-import, "A reference to any work in the library is a
link"): `scripture` links the Bible, this module the other works the corpus
cites most: the *Summa theologiae*, the *Contra Gentiles*, Augustine,
Aristotle, Anselm, Dionysius, Boethius. `scripture.find_links` calls
`find`, so every builder links them and preflight's `library` gate names
what a manifest leaves plain.

A target is never a guess:

- it exists in the live outline (`library-index.json`, refreshed by
  `python3 -m exscriptor.citations index`), or the citation stays text;
- the word the citation hangs from decides whose it is. « Caietanus 1. p.
  q. 14. a. 13 » is Cajetan's commentary, « Commentator 3. de Anima » is
  Averroes, « Phil. nat. 1. p. q. 3 » is another work's first part: none is
  a link to Thomas or Aristotle;
- a shared title (« de Trinitate ») links only under its author's name;
- Aristotle and Augustine's *De Trinitate* link to the book alone: the
  chapters and text numbers of the old prints are not the outline's.

A work is added by one row in `TITLES` and a refreshed index.
"""
from __future__ import annotations

import functools
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated

import typer

from exscriptor import scripture

INDEX = Path(__file__).with_name("library-index.json")


@dataclass(frozen=True)
class Candidate:
    """One citation found in a text, as `scripture` joins and pairs them."""

    start: int
    end: int
    display: str
    target: str


_ARISTOTLE = r"Arist|Philosoph|Phil\.|Stagir"
# what follows a commentary on Aristotle, not his text: Thomas's lecture, Averroes's comment, a scholastic's question
_COMMENT = r"lect|lec\.|com(?:m(?:ent\w*)?)?\.|comment\w*|tract|disp|quaest|q\.|dub"
# the commentators the corpus names: « as Cajetan aptly notes in Posterior Analytics I, chapter 12 » is his commentary
_RIVALS = (r"Ca[ij]et|Ba[nñ]+e[sz]|Ferrar|Capreol|Averro|Commentator|Scot|Suare[sz]|Vasque[sz]|Sot[ou]|Albert|Simplic"
           r"|Themist|Philopon|Alexand|Tolet|Rubi[ou]|Conimbr|Javell|Soncin|Durand|Aureol|Oc[ck]h?am|Gabriel|Gregor"
           r"|Henric|Aegid|Herv|Sylvest|Medina|Zumel|Molina|Lessi|Valentia|Aragon|Ledesm|Alvare[sz]|Nazari|Gonet"
           r"|Godoy|Salmant|Poinsot|Magist|Buridan|Burl|Vicomercat|[IJ]avel|Marsil|Niph|Zimar|[IJ]andun|Fonsec"
           r"|Perer|Avicen|Alens|Bonavent|Richard|Argentin|Palud|Eustrat|Ammon|Porphyr|Eugubin|Venet|Conrad|Koell?in"
           r"|Thomist")
# Thomas lectured on Aristotle, and so did the schools: « tractari solet a philosophis in I Phys. » and
# "the expositors of Aristotle, on Physics I" are their commentaries at that book, not his text
_THOMAS_TOO = (_RIVALS + r"|Thom|Th\.|Tho\.|Angelic|Doctor"
               r"|(?:expositor|interpret|commentator)\w*(?:\s+(?:of\s+)?Aristot\w*)?|philosoph(?:is|os|orum|ers)(?![\w])"
               r"|recentior\w*|thomist\w*|scotist\w*|nominal\w*")
# « multi expositores Arist., in I Phys. », "many expositors of Aristotle, on Physics I": the name is whose text they expound
_EXPOUNDED = re.compile(r"(?i)(?:expositor|interpret|commentator)\w*\s+(?:(?:of|on)\s+)?$")

@dataclass(frozen=True)
class Title:
    """A work cited by its title, with a book and chapter or a chapter alone."""

    slugs: tuple[str, ...]  # the live slug; one per book where each book is a work
    title: str  # the title as the prints and the translations write it
    author: str  # the names it may hang from
    books: bool = True  # False: cited by chapter alone
    chapters: bool = True  # False: the book alone is linked
    named: bool = False  # the title is another author's too: only under this author's name
    rivals: str = _RIVALS  # whose reference it is when one of them is the last named
    probe: str = ""  # a cheaper search than the title's, where that one is slow
    stop: str = ""  # what follows a citation of something else under the same title
    unsettled: tuple[int, ...] = ()  # books whose number means different books in different authors


TITLES = (
    Title(("summa-contra-gentiles-liber-primus", "summa-contra-gentiles-liber-secundus",
           "summa-contra-gentiles-liber-tertius", "summa-contra-gentiles-liber-quartus"),
          r"(?:Summa\s+)?[Cc]ont(?:ra|r?\.)\s+[Gg]ent(?:iles|es|il\.|\.)|[Cc](?:on|ont|ontr)\.\s*[Gg]en\.|[Cc]ontra\s+[Gg]en\.|C\.\s?G\.|SCG|(?:Summa\s+)?[Aa]gainst\s+the\s+Gentiles",
          r"Thom(?!ist)|Th\.|Tho\.|Angelic|Aquin", probe=r"Gent|gent|C\. ?G\.|SCG|on[tr]*[\.a]\s*[Gg]en\."),
    Title(("city-of-god",), r"(?:[Dd]e\s+)?[Cc]iv(?:it(?:ate|\.)|\.)\s*Dei|(?:The\s+)?City\s+of\s+God|Ciudad\s+de\s+Dios",
          r"Aug"),
    Title(("confessions",), r"Confess(?:ionum|ionibus|iones|ions|\.)|Confesiones", r"Aug"),
    # ponytail: the book alone. A medieval text's chapters of the De Trinitate are not the Maurists'
    # (William de la Mare « XIII de Trinitate, capitulo 16 » is 13.2: one in five of those a scholar
    # checked); chapters when a work can declare whose numbering it prints.
    Title(("on-the-trinity",), r"[Dd]e\s+Trin(?:it(?:ate|\.)?|\.)|(?:On\s+)?[Tt]he\s+Trinity", r"Aug",
          chapters=False, named=True),
    Title(("aristotle-de-anima",), r"[Dd]e\s+[Aa]nima|On\s+the\s+Soul", _ARISTOTLE, chapters=False,
          stop=_COMMENT + r"|et\s+e[ij]us\s+orig", rivals=_THOMAS_TOO),  # Augustine's De anima et eius origine
    Title(("aristotelis-physica",), r"Physic(?:orum|ae|a|\.)|Phys\.|Physics", _ARISTOTLE, chapters=False, stop=_COMMENT, rivals=_THOMAS_TOO),
    Title(("aristotelis-de-caelo",), r"[Dd]e\s+[Cc](?:ae|oe|æ|œ)lo(?:\s+et\s+[Mm]undo)?|On\s+the\s+Heavens?",
          _ARISTOTLE, chapters=False, stop=_COMMENT, rivals=_THOMAS_TOO),
    Title(("aristotelis-de-generatione-et-corruptione",),
          r"[Dd]e\s+[Gg]enerat(?:ione|\.)(?:\s+et\s+[Cc]orrupt(?:ione|\.))?|(?:On\s+)?Generation\s+and\s+Corruption",
          _ARISTOTLE, chapters=False, stop=_COMMENT + r"|[Aa]nimal", rivals=_THOMAS_TOO),
    Title(("aristotle-nicomachean-ethics",), r"Ethic(?:orum|ae|a|\.)|Eth\.|(?:Nicomachean\s+)?Ethics",
          _ARISTOTLE, chapters=False, stop=_COMMENT + r"|(?:ad\s+)?Eud(?:em|on|om)", rivals=_THOMAS_TOO),
    Title(("aristotelis-analytica-posteriora",), r"Poster(?:iorum|\.)|Posterior\s+Analytics",
          _ARISTOTLE, chapters=False, stop=_COMMENT, rivals=_THOMAS_TOO),
    Title(("aristotelis-analytica-priora",), r"Prior(?:um|\.)|Prior\s+Analytics",
          _ARISTOTLE, chapters=False, stop=_COMMENT, rivals=_THOMAS_TOO),
    Title(("aristotelis-topica",), r"Topic(?:orum|a|\.)|Topics",
          _ARISTOTLE, chapters=False, stop=_COMMENT + r"|Cicer|M\.\s*T", rivals=_THOMAS_TOO),
    # Book XI is never settled: until book K was translated « XI Metaph. » was Lambda, our XII. The Leonine's
    # notes count as Didot does, without alpha (« *Metaphys.* lib. VI, cap. X, n. 3. – S. Th. lib. VII »), and
    # so do the moderns who write « *Metaph.* l. 4, c. 12, 1019 a 15 »: title, then « lib. », is never settled
    Title(("aristotelis-metaphysica",), r"Metaph(?:ysi(?:corum|cae|cæ|ca|c\.)|ys\.|\.)(?!\*{0,2},?\s*(?:lib|l)\.\s*[IVXL\d])|Metaphysics",
          _ARISTOTLE, chapters=False, rivals=_THOMAS_TOO + r"|Algaz", unsettled=(11,),
          stop=_COMMENT + r"|n\.\s*\d|[IVXLCivxlc]+[.,]\s*(?:n\.\s*)?[\d–-]|[^\[\]]{0,60}?[Ss]\.\s*Th\.|α|ed\."),
    # The prints count its books as the manuscripts do, and so does our edition. « VII *Polit.*^[Cf. lib. V, cap. II » is a
    # wrong number its own editor corrects: not settled. Hooker's « Ecc. Pol. » hangs from « Ecc. »
    Title(("aristotelis-politica",), r"[Pp]olit(?:icorum|icor\.|icae|icæ|ica|ic\.|\.)|Pol\.|Politics",
          _ARISTOTLE, chapters=False, rivals=_THOMAS_TOO,
          stop=_COMMENT + r"|\)?\^\[(?:Leonine edition:\s*)?\*?Cf\.\s*\*?[Ll]ib\."),
    # Cicero's De inventione and the ad Herennium are « Rhetorica » too
    Title(("aristotelis-rhetorica",), r"Rh?eth?or(?:icorum|icae|ica|ic\.|\.)|Rhet\.|Rhetoric",
          _ARISTOTLE, chapters=False, named=True, stop=_COMMENT + r"|ad\s+(?:C\.\s*)?(?:Heren|Alex)|Cicer|M\.\s*T",
          rivals=_THOMAS_TOO + r"|Cicer|Tull|Quintil"),
    Title(("aristotelis-meteorologica",), r"Meteor(?:olog(?:icorum|ica|\.)|orum|\.)|Meteorology|Meteorologica",
          _ARISTOTLE, chapters=False, stop=_COMMENT, rivals=_THOMAS_TOO),
    Title(("aristotelis-de-partibus-animalium",),
          r"[Dd]e\s+[Pp]art(?:ibus|\.)\s*[Aa]nimal(?:ium|\.)|(?:On\s+the\s+)?Parts\s+of\s+Animals",
          _ARISTOTLE, chapters=False, stop=_COMMENT, rivals=_THOMAS_TOO),
    Title(("aristotelis-de-generatione-animalium",),
          r"[Dd]e\s+[Gg]enerat(?:ione|\.)\s*[Aa]nimal(?:ium|\.)|(?:On\s+the\s+)?Generation\s+of\s+Animals",
          _ARISTOTLE, chapters=False, stop=_COMMENT, rivals=_THOMAS_TOO),
    Title(("boethius-consolation-of-philosophy",),
          r"[Dd]e\s+[Cc]onsol(?:atione|at\.|\.)(?:\s+[Pp]hilosoph(?:iae|iæ|\.))?|Consolation\s+of\s+Philosophy",
          r"Boeth|Boet\.", chapters=False),
    Title(("anselm-monologion",), r"Monolog(?:ion|ium|io|ii|\.)", r"Anselm", books=False),
    Title(("anselm-proslogion",), r"Proslog(?:ion|ium|io|ii|\.)", r"Anselm", books=False),
    Title(("on-the-divine-names",),
          r"(?:[Dd]e\s+)?[Dd]iv(?:inis|in\.|\.)\s*[Nn]om(?:inibus|in\.|\.)|(?:On\s+)?(?:the\s+)?Divine\s+Names",
          r"Dion", books=False),
    Title(("the-celestial-hierarchy",),
          r"(?:[Dd]e\s+)?(?:[Cc](?:ae|oe|æ|œ)lest(?:is|i|\.)|[Aa]ngelic(?:ae|æ|a))\s*[Hh]ierarch(?:iae|iæ|ia|\.)"
          r"|[Hh]ierarch(?:iae|iæ|ia|\.)\s+(?:[Cc](?:ae|oe|æ|œ)lest(?:is|i|\.)|[Aa]ngelic(?:ae|æ|a))"
          r"|C(?:oe|ae)l\.\s*Hier\.|(?:Celestial|Angelic)\s+Hierarchy",
          r"Dion", books=False),
)

# The Summa theologiae: a part, then a question and an article.
SUMMA = {"I": "summa-theologiae-prima-pars", "I-II": "summa-theologiae-prima-secundae",
         "II-II": "summa-theologiae-secunda-secundae", "III": "summa-theologiae-tertia-pars",
         "S": "supplementum-tertiae-partis"}
# « S. Doctor » is Thomas in a Thomist and Bonaventure in a Franciscan: the title names nobody
# and « Thomistae » are his commentators, not he
_THOMAS = re.compile(r"Thom(?!ist)|Th\.|Tho\.|Angelic|Aquin")
_NUM = r"(?:[0-9]{1,3}|[IVXLC]{1,7}|[ivxlc]{1,7})"
_PARTS = {
    # written out or marked « p. »: a part of the Summa by itself
    "I-II": r"1\.\s?2\.|1[-–]2|1a[\s-]?2ae|I[-–]II|I\.\s?II\.|I[aª][\s-]?II(?:ae|æ)|[Pp]rima\s+[Ss]ecund(?:ae|æ)",
    "II-II": r"2\.\s?2\.|2[-–]2|2a[\s-]?2ae|II[-–]II|II\.\s?II\.|II[aª][\s-]?II(?:ae|æ)|[Ss]ecunda\s+[Ss]ecund(?:ae|æ)",
    "I": r"(?:1|I)\.?\s?[Pp](?:art)?\.|Part\.\s?(?:1|I)(?![\w])|[Pp]rima\s+[Pp]ar(?:te|tis|s)|First\s+Part",
    "III": r"(?:3|III)\.?\s?[Pp](?:art)?\.|Part\.\s?(?:3|III)(?![\w])|[Tt]ertia\s+[Pp]ar(?:te|tis|s)|Third\s+Part",
    "S": r"Suppl(?:em(?:ent(?:o|um|i)?)?)?\.?",
}
# a bare numeral is a part only after the Summa's title or Thomas's name, or later in the same citation
_BARE = {"I-II": r"1,\s?2", "II-II": r"2,\s?2", "I": r"I[aª]?|1|Prima|Part\s+(?:I|1)",
         "III": r"III[aª]?|3|Tertia|Part\s+(?:III|3)"}
# « Ioannes a S. Thoma 1. p. q. 19 » is John of St. Thomas on his own Cursus, not the Summa
_OF_ST_THOMAS = re.compile(r"(?:Io|Jo|Juan|João|Iuan)\w*\.?\s+(?:a|of|de|da)\s+(?:S\.|St\.|Sancto|Santo|Sto\.|Saint)\s*[*_]?$")
_TITLE = r"(?:S(?:umm?a|um)?\.?\s*[Tt]h(?:eol(?:og(?:iae|iæ|ica))?)?\.?|ST|S\.\s?T\.|Suma\s+[Tt]eol[oó]gica)"
# « q. », « qu. », « quaest. », « quaestione »: never the « qu » of « qui »
_Q = r"[Qq](?:u(?:a?e|æ)st(?:ion(?:e|is|em))?\.?|uestion|u\.|\.)"
# « aa. 1 and 2 », "arts. 1 and 2": the first article, as « a. 1 et 2 »
_A = r"(?:[Aa][ar]?\.|[Aa]rts\.|[Aa]rt(?:i(?:c(?:ul(?:o|us|um|i)|les?)?)?)?\.?)"  # « arti. 8 »: not article I
_REF = rf"{_Q}\s*(?P<q>{_NUM})(?P<qo>[º°ª]?)(?![\w])(?:[.,]?\s*{_A}\s*(?P<a>{_NUM})(?P<ao>[º°ª]?)(?![\w]))?"


def _parts(forms: dict[str, str], prefix: str) -> str:
    return "|".join(f"(?P<{prefix}{i}>{form})" for i, form in enumerate(forms.values()))


_SUMMA_RE = re.compile(
    rf"(?<![\w])(?P<title>(?P<tem>\*{{1,2}})?{_TITLE}(?(tem)(?P=tem))[\s,]*)?"  # « *Summa theologiae* I, q. 14 »
    rf"(?:{_parts(_PARTS, 'p')}|{_parts(_BARE, 'b')})[\s.,(]*{_REF}")
_ASKS = re.compile(_Q + r"\s*[0-9IVXLCivxlc]")
_NEXT_RE = re.compile(
rf"(?:[\s.,]*(?:ad\s+{_NUM}|in\s+corp(?:ore|\.)?|corp\.|c\.))*[\s.;,]*(?:(?:et|and|&|item)\s+)?"
    rf"(?:(?:{_parts(_PARTS, 'p')}|{_parts(_BARE, 'b')})[\s.,(]*)?(?P<ref>{_REF})")

# What may stand between a citation and the word it hangs from: the rest of a chain of references.
_CHAIN = re.compile(
    r"(?i)(?:\d+|[ivxlc]+|lib(?:ro|er|ri)?|cap(?:itulo|ite)?|c|q|qu|quaest(?:ione)?|a|art(?:ic(?:ulo)?)?|ad|in|et|etiam"
    r"|ac|atque|item|ubi|supra|infra|corp(?:ore)?|arg|dist|d|p|part(?:e)?|tract|disp|sect|dub|num|n|and|also|see"
    r"|cf|vide|ex|de|the|of|book|chapter|ch|bk|question|article|on|his|eius|suo|sua"
    r"|s|d|b|st|sanct\w+|div\w+|beat\w+|saint|doctor\w*)")
# Capitalized because they open a sentence, not because they name anyone.
_OPENERS = frozenset(
    "Unde Sed Et Nam Item Praeterea Respondeo Respondetur Dicendum Ut Sic Hoc Quod Vide Videatur Patet Probatur "
    "Confirmatur Primo Secundo Tertio Quia Hinc Ita Sicut Haec Quare Ergo Igitur Cf Confer See As From Thus Hence "
    "Also Compare This The So For".split())
_EDGE = ".,;:()*_[]«»“”\"'‘’"


# A margin note closed before the citation stands beside the sentence, not in it: « D. Thomas^[D.Thom.] 4 contra
# Gentes » hangs from Thomas. An open one holds the citation and stays.
_CLOSED_NOTE = re.compile(r"\^\[(?:[^\[\]]|\[[^\[\]]*\])*\]")


def _governor(text: str, start: int) -> str:
    """The word a citation hangs from: the nearest one before it that is not
    itself part of a reference; "" at the head of a paragraph or note."""
    head = max(text.rfind("\n", 0, start) + 1, start - 200)
    # a note hangs from the word it is anchored to: « ut Rubio^[85. 1. de Generat., tract. 2 »
    for token in reversed(text[head:start].replace("^[", " ").split()):
        word = token.strip(_EDGE)
        if word and not _CHAIN.fullmatch(word):
            return token
    return ""


def _governed(text: str, start: int, author: re.Pattern[str], rivals: str = _RIVALS) -> bool | None:
    """True under the author's name, False under another's or under another
    work's title, None under nobody's."""
    found = _hangs_from(text, start, author, rivals)
    if found is not True:  # a margin note between may be all that hides the author; it never takes a link away
        before = _CLOSED_NOTE.sub("", text[:start])
        if before != text[:start] and _hangs_from(before, len(before), author, rivals) is True:
            return True
    return found


def _hangs_from(text: str, start: int, author: re.Pattern[str], rivals: str) -> bool | None:
    token = _governor(text, start)
    word = token.strip(_EDGE)
    if not word or not (word[0].isupper() or author.match(token.lstrip(_EDGE))):
        # nobody governs it: a commentator named last in the clause still owns it
        last = None
        for last in re.finditer(rf"(?<![\w])(?:(?P<own>{author.pattern})|{rivals})", text[max(0, start - 70):start]):
            pass
        if last and not last["own"]:
            return False
    if not word:
        return None
    if author.match(token.lstrip(_EDGE)):
        before = text[max(0, start - 200):start]
        before = before[:before.rfind(token)]
        return not (_EXPOUNDED.search(before) or _OF_ST_THOMAS.search(before))
    if word.lower() == "super":  # « et super I lib. Poster., c. 2 »: a commentary on it
        return False
    if word[0].isupper():
        return None if word in _OPENERS else False
    return False if token.rstrip(",;:)*_").endswith(".") else None  # « Phil. nat. 1. p. »: an abbreviated title


def _named(context: str, start: int, author: re.Pattern[str]) -> bool:
    """Whether the last name before the citation is the author's: « as
    Augustine says in On the Trinity 9.11 », « St. Thomas teaches in I, q. 3, a. 2 »."""
    names = [w for w in context[max(0, start - 80):start].split()
             if w.strip(_EDGE)[:1].isupper() and w.strip(_EDGE) not in _OPENERS and not _CHAIN.fullmatch(w.strip(_EDGE))]
    if not (names and author.match(names[-1].lstrip(_EDGE))):
        return False
    before = context[max(0, start - 80):start]
    return not _OF_ST_THOMAS.search(before[:before.rfind(names[-1])])


def _target(slug: str, numbers: tuple[int | None, ...], loci) -> str | None:
    key, table = loci.get(slug, ("", {}))
    locus = table.get(numbers)
    return f"{key}:{locus}" if locus else None


# « Morand. tract. unico in 2. 2. quaest. 1 », « Vasquez disp. 3 in 1. p. q. 4 »: a treatise on the question
# is its author's. « disputatur in », « tractatur in » name the place itself and are not this.
_TREATISE = re.compile(r"(?i)(?:tract(?:\.|atu\w*)|disp(?:\.|utation\w*)|comment(?:\.|ar\w*)|annot(?:\.|ation\w*))\s+"
                       r"(?:\S+\s+){0,3}(?:in|super)\s+[*_]?$")
# « 1 *Confessiones*, I, c. 12 » in an apparatus: the numeral before the title is the note's, the book follows
_BOOK_FOLLOWS = re.compile(r"[*_]?\s*,?\s*(?:lib(?:ro|\.)?\s*|[Bb]ook\s+|bk\.\s*)?(?:[IVXLC]+|\d+)[.,]?\s+(?:c\.|cap|ch)")


def _summa(matches: list[re.Match[str]], text: str, context: str, loci) -> list[Candidate]:
    out = []
    for match in matches:
        if _TREATISE.search(text, max(0, match.start() - 60), match.start()):
            continue
        part, bare = _part(match)
        governed = _governed(context, match.start(), _THOMAS)
        if governed is None and bare and not match["title"]:
            governed = _named(context, match.start(), _THOMAS)
        if governed is False or (bare and not match["title"] and not governed) or _taken(text, match.start()):
            continue
        start = match.start()
        while match:
            numbers = tuple(scripture.to_number(match[g]) for g in ("q", "a") if match[g])
            target = _target(SUMMA[part], numbers, loci) if None not in numbers else None
            if not target:
                break
            end = match.end("ao") if match["a"] else match.end("qo")
            out.append(Candidate(start, end, text[start:end], target))
            # « I-II, q. 6, a. 7; q. 73, a. 6; III, q. 19, a. 1 »: the rest of the same citation
            match = _NEXT_RE.match(text, end)
            if not match or not match["a"]:
                break
            part, start = _part(match)[0] or part, match.start("ref")
    return out


def _part(match: re.Match[str]) -> tuple[str, bool]:
    for prefix, forms in (("p", _PARTS), ("b", _BARE)):
        for i, part in enumerate(forms):
            if match[f"{prefix}{i}"]:
                return part, prefix == "b"
    return "", False


_ORDINALS = "prim secund terti quart quint sext septim octav non decim undecim duodecim".split()
_N = rf"(?:[0-9]{{1,3}}|[IVXLC]{{1,7}}|(?:{'|'.join(_ORDINALS)})o)"
# « Ethic. ii, 6 », « De Trin. x »: the English Dominicans' numeral, only after a title; never « v. g. »
_AFTER = rf"(?:{_N}|(?!v\.\s?g\.)[ivx]{{1,6}})"
_LIB = r"(?:[Ll]ib(?:ro|ri|er|\.)?|[Bb]ook|[Bb]k\.?|l\.)"
_CAP = r"(?:[Cc]ap(?:itulo|ite|ut|\.)?|c\.|[Cc]h(?:apter|ap\.|\.)?)"
# a numeral that belongs to the reference before it: « cap. 8. de Trinitate vero », « in 4. dist. 1. q. 3 »,
# « l. VIII. c. 3. n. 4. 5. de Trin. » (numbers 4 and 5)
_TAKEN = re.compile(rf"(?:{_CAP}|{_LIB}|{_Q}|{_A}|n\.|num\.|§|[Dd]ist\w*\.?|d\.|[Pp]\.|[Pp]art\.|Sent\w*\.?|Quodl\w*\.?|tom\.|vol\.|disp(?:\.|ut\w*)|tract\.|n\.\s*\d+[.,])\s*$")


# a part of a distinction, not of the Summa: « in 1. dist. 17. p. 1. quaest. 2 » is Bonaventure on the Sentences
_DISTINCTION = re.compile(r"(?:[Dd]ist\w*\.?|d\.)\s*\w+[.,]?\s*$")


def _taken(text: str, start: int) -> bool:
    return bool(_TAKEN.search(text, max(0, start - 14), start) or _DISTINCTION.search(text, max(0, start - 20), start))


def _value(numeral: str | None) -> int | None:
    if numeral and numeral[:-1] in _ORDINALS:
        return _ORDINALS.index(numeral[:-1]) + 1
    return scripture.to_number(numeral) if numeral else None


@functools.lru_cache(maxsize=None)
def _patterns(title: Title) -> tuple[re.Pattern[str], ...]:
    # « VI. Physical motion » is no book of the Physics; a translation sets the title alone in italics
    # (« *Physics* V, c. 4 »), and the link takes both asterisks so the display keeps its emphasis whole
    t = rf"(?P<tt>(?P<em>\*{{1,2}})?(?P<t>{title.title})(?![\w])(?(em)(?P=em)))"
    if not title.books:
        return (re.compile(title.probe or title.title), # « Monolog. c. 57 », "Monologion 54"; never « Proslog. 1, c. 20 »
                re.compile(rf"(?<![\w]){t}(?:[,.]?\s*{_CAP}\s*|(?<![.,])\s+|\s+(?=[ivx]))(?P<c>{_AFTER})[º°ª]?(?![\w\[])(?![,.]\s*c\.)"),
                re.compile(rf"(?<![\w])(?P<c>{_N})[.º°]?\s*{_CAP}\s*(?:de\s+)?{t}"),
                re.compile(rf"(?<![\w]){_CAP}\s*(?P<c>{_N})[.º°]?\s*(?:de\s+)?{t}"))
    chapter = rf"(?:[,.]?\s*{_CAP}\s*(?P<c>{_N})[º°ª]?(?![\w]))?"
    return (re.compile(title.probe or title.title),
            re.compile(rf"(?<![\w])(?:{_LIB}\s*)?(?P<b>{_N})[.º°]?\s*(?:{_LIB}\s*)?{t}{chapter}"),
            re.compile(rf"(?<![\w]){t}[,.]?\s*(?:{_LIB}\s*)?(?P<b>{_AFTER})(?P<bo>[º°ª]?)(?![\w\[])"  # « On the Soul 2[3].11 »: a corrected numeral is not settled
                       rf"(?:(?:[,.]?\s*{_CAP}\s*|[.,]\s?)(?P<c>{_N})[º°ª]?(?![\w]))?"))


# The Liber de causis is cited by proposition, and the schools count 32 where the edition we hold (Bardenhewer's)
# counts 31: their 4 and 5 are both his § 4, and from their 6th on theirs is his plus one. « Sect. 7 (Freib. 1882) »
# and « § 2, 8 (Freib. 1882) » are his own numbers. A proposition is linked only where the print says it is one.
CAUSIS = "liber-de-causis"
_ORDINAL = "(?:" + "|".join(f"{stem}(?:um|us|am|ae|a|o|e)" for stem in _ORDINALS) + ")"
_ENGLISH = "first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth".split()
_CARDINAL = "one two three four five six seven eight nine ten eleven twelve".split()
# « decima nona » is 19, not 10: a compound is left plain
_PN = rf"(?:{_ORDINAL}(?!\s+{_ORDINAL}\b)|{'|'.join(_ENGLISH + _CARDINAL)}|{_AFTER})"
_PROP = r"[Pp]ropos(?:it(?:io\w*|\.)|\.)?(?![a-z])|[Pp]rop(?![a-z])\.?"
# « De causis motuum animalium » is Aristotle's, « De causis gratiae » a disputation
_BOOK = (r"(?:[Dd]e\s+[Cc]aus(?:is|\.)|[Bb]ook\s+(?:of|[Oo]n)\s+[Cc]auses(?:\s+De\s+[Cc]ausis)?)(?![\w])"
         r"(?!\s+(?:[Mm]ot|[Ee]ffic|[Gg]rati|[Ff]inal|[Mm]ateri|[Ff]ormal|[Ss]ecund|[Ee]xemplar|[Uu]nivers|[Nn]atural))")
_LIBER = r"(?:(?:[Ll]ib(?:ro|ri|rum|er|\.)?|[Tt]he)\s+)?"
_MARK = rf"(?:\*{{0,2}}[\s,.;]*(?P<paren>\(\s*|\^\[\s*)?(?:(?:says,?\s+)?in\s+the\s+commentary\s+on\s+)?(?:Leonine\s+edition:\s*)?(?:(?:Cf\.|cf\.|[Ii]n|in\s+commento)\s+)?)"
_CAUSIS_AFTER = (
    re.compile(rf"(?P<t>{_LIBER}{_BOOK}){_MARK}(?P<m>(?:{_PROP})\s*)(?P<n>{_PN})[º°ª]?(?![\w])"),
    re.compile(rf"(?P<t>{_LIBER}{_BOOK}){_MARK}(?P<m>)(?P<n>{_PN})[.º°]?\s*(?:{_PROP})"),
    re.compile(rf"(?P<t>{_LIBER}{_BOOK}){_MARK}(?P<m>(?:Sect\.|§)\s*)(?P<n>{_N})"
               rf"(?=(?:\s*,\s*{_N})*\s*\(Freib)"),
)
_CAUSIS_BEFORE = re.compile(rf"(?<![\w])(?P<n>{_PN})[.º°]?\s*(?:{_PROP})(?:\s+(?:of|in|from))?(?:\s+[Tt]he)?\s+"
                            rf"(?P<t>(?:(?:[Ll]ib(?:ri|\.)?|[Bb]ook(?:\s+(?:of|on))?)\s+\*{{0,2}})?(?:{_BOOK}|[Cc]auses(?![\w])))")
_CAUSIS_BETWEEN = re.compile(rf"(?<![\w])(?P<m>(?:{_PROP})\s*)(?P<n>{_PN})[º°ª]?(?:\s+(?:of|ex|in|from)(?:\s+[Tt]he)?(?=\s)|(?=\s+[Ll]ib))\s+"
                             rf"(?P<t>(?:(?:[Ll]ib(?:ri|ro|\.)?|[Bb]ook(?:\s+(?:of|on))?)\s+\*{{0,2}})?(?:{_BOOK}|[Cc]auses(?![\w])))")
_MORE = re.compile(rf"\s*(?:[.,]\s*(?:et|and)?|et|and)\s*(?P<n>{_AFTER})(?![\w])(?!\s*[.,]?\s*(?:p\.|q\.|d\.|[Dd]ist|fol))")
# a commentary on the book (Thomas's, Albert's, Giles's) numbers its own lectures and is not the book
# « comment. lib. de Causis » and "commentary on the book" are Albert's; « in commento libri » is the book's own
_ON_CAUSIS = re.compile(r"(?:\b[Ss]up(?:er|\.)|\b[Ii]n\s+auctorem|\b[Cc]omment\.|[Cc]omm?ent(?:ar\w*|\.)\s+(?:in|super|on))"
                        r"[\s.,*]*(?:(?:[Tt]he\s+)?(?:[Ll]ib\w*\.?|[Bb]ook)[\s*]*)?$")


def _proposition(numeral: str, direct: bool) -> int | None:
    word = numeral.lower()
    if word in _ENGLISH:
        n = _ENGLISH.index(word) + 1
    elif word in _CARDINAL:
        n = _CARDINAL.index(word) + 1
    elif stem := next((s for s in _ORDINALS if re.fullmatch(rf"{s}(?:um|us|am|ae|a|o|e)", word)), None):
        n = _ORDINALS.index(stem) + 1
    else:
        n = scripture.to_number(numeral)
    if n is None or not 1 <= n <= (31 if direct else 32):
        return None
    return n if direct or n <= 4 else n - 1


def _causis(text: str, loci) -> list[Candidate]:
    if not re.search(r"[Cc]aus(?:is|es|\.)", text):
        return []
    out = []
    for pattern in (*_CAUSIS_AFTER, _CAUSIS_BEFORE, _CAUSIS_BETWEEN):
        for match in pattern.finditer(text):
            if _ON_CAUSIS.search(text, max(0, match.start("t") - 30), match.start("t")):
                continue
            direct = bool(re.match(rf"(?:\s*,\s*{_N})*\s*\(Freib", text[match.end("n"):]))
            # a modern scholar who names the editor may be counting either way
            if not direct and re.search(r"(?i)bardenhewer", text[match.end():match.end() + 60]):
                continue
            start = match.start()
            if match.groupdict().get("paren"):  # « de Causis (Prop. XVII » would leave a parenthesis open
                start = match.start("m") if match["m"] else match.start("n")
            spans = [(start, match.end(), match["n"])]
            end = match.end("n")
            while pattern in _CAUSIS_AFTER and (more := _MORE.match(text, end)):
                spans.append((more.start("n"), more.end("n"), more["n"]))
                end = more.end()
            for first, last, numeral in spans:
                number = _proposition(numeral, direct)
                if number and (target := _target(CAUSIS, (number,), loci)):
                    out.append(Candidate(first, last, text[first:last], target))
    return out


def _titled(title: Title, matches: list[re.Match[str]], text: str, context: str, loci) -> list[Candidate]:
    author = re.compile(title.author)
    out = []
    for match in matches:
        if match.start("tt") > match.start() and _taken(text, match.start()):
            continue
        if title.stop and re.compile(rf"[\s.,*_]*(?:{title.stop})").match(text, match.end()):
            continue
        if title.books and match.start("b") < match.start("t") and _BOOK_FOLLOWS.match(text, match.end()):
            continue
        # « Contra Gent. 1. 3. c. 140 »: the chapter is the one named after, so the two bare numerals are
        # not book and chapter (« l. 3 » read as « 1. 3 »): nothing here is settled
        if (title.books and "bo" in match.re.groupindex and match["c"]
                and not re.search(_CAP, text[match.end("bo"):match.start("c")])
                and re.match(rf"[,.]?\s*(?:{_CAP})\s*[\dIVXLC]", text[match.end():])):
            continue
        # « Augustinus VIII *De civitate Dei* 7 cap. »: the book stands before the title, so the numeral after it
        # is the chapter, not book 7: nothing here is settled
        if (title.books and "bo" in match.re.groupindex and not match["c"]
                and re.search(rf"(?<![\w]){_N}[.º°]?\s*$", text[max(0, match.start() - 12):match.start()])
                and re.match(rf"\s*{_CAP}", text[match.end():])):
            continue
        governed = _governed(context, match.start(), author, title.rivals)
        if governed is None and title.named:
            governed = _named(context, match.start(), author)
        if governed is False or (title.named and not governed):
            continue
        book = _value(match["b"]) if title.books else None
        chapter = _value(match["c"]) if title.chapters else None
        slug = title.slugs[book - 1] if len(title.slugs) > 1 and book and book <= len(title.slugs) else title.slugs[0]
        if book in title.unsettled:
            continue
        numbers = tuple(n for n in (book, chapter) if n)
        target, end = _target(slug, numbers, loci), match.end()
        if not target and book and chapter:  # the outline lacks the chapter: the book, to its numeral
            target, end = _target(slug, (book,), loci), match.end("tt" if match.start("b") < match.start("t") else "bo")
        if target:
            out.append(Candidate(match.start(), end, text[match.start():end], target))
    return out


def find(text: str, loci=None, others=()) -> list[Candidate]:
    """Every citation of a library work in ``text`` that the outlines settle.

    ``others`` are the spans of citations already found (Scripture's). A citation
    hangs from the name before the whole run of references it stands in
    (« Augustinus in Psal. 32, 13. de Trinit. c. 8 et 19. de Civit. Dei »), so
    every reference is blanked before the governing word is looked for."""
    loci = index() if loci is None else loci
    # most paragraphs cite nothing: one cheap search per title before its patterns run
    summa = list(_SUMMA_RE.finditer(text)) if _ASKS.search(text) else []
    titled = [(title, [m for pattern in patterns for m in pattern.finditer(text)])
              for title, (probe, *patterns) in ((t, _patterns(t)) for t in TITLES) if probe.search(text)]
    causis = _causis(text, loci)
    context = list(text)
    for start, end in [*others, *(m.span() for m in summa), *(m.span() for _, ms in titled for m in ms)]:
        context[start:end] = " " * (end - start)
    context = "".join(context)
    found = _summa(summa, text, context, loci) + [c for title, ms in titled for c in _titled(title, ms, text, context, loci)]
    found += causis
    return scripture._drop_overlaps(scripture.kept(found, text))


# --------------------------------------------------------------------------
# The address space.
# --------------------------------------------------------------------------

def _numbers(locus: str) -> tuple[int, ...] | None:
    """`pars.i-ii/quaestio.3/articulus.2` is (3, 2) and `liber.iii/caput.4` (3, 4); a prologue has none."""
    out = []
    for step in locus.split("/"):
        label, _, value = step.rpartition(".")
        if label == "pars":
            continue
        number = scripture.to_number(value)
        if number is None or label.startswith(("prol", "proo", "proe", "prae", "epil")):
            return None
        out.append(number)
    return tuple(out)


@functools.lru_cache(maxsize=None)
def index(path: Path = INDEX) -> dict[str, tuple[str, dict[tuple[int, ...], str]]]:
    """{live slug: (canonical key, {numbers: locus})} as the corpus held them when the file was refreshed."""
    out = {}
    for slug, record in json.loads(Path(path).read_text(encoding="utf-8")).items():
        table: dict[tuple[int, ...], str] = {}
        for locus in record["loci"]:
            if (numbers := _numbers(locus)) is not None:
                table.setdefault(numbers, locus)
        out[slug] = (record["key"], table)
    return out


def slugs() -> list[str]:
    return [*SUMMA.values(), *(slug for title in TITLES for slug in title.slugs), CAUSIS]


def build(api: str | None = None) -> dict[str, dict]:
    """The index read from the live records and outlines."""
    from exscriptor import snapshot  # snapshot imports manifest, which imports scripture
    api = api or snapshot.credential("SCHOLA_API_URL", required=False) or snapshot.API
    out = {}
    for slug in slugs():
        try:
            outline = snapshot.get(api, f"/api/works/{slug}/outline")
        except SystemExit as error:
            print(f"{slug}: {error}", file=sys.stderr)
            continue
        key = outline.get("canonical_key")
        loci = [s["canonical_locus"] for s in snapshot.nodes(outline.get("sections") or []) if s.get("canonical_locus")]
        if key and loci:
            out[slug] = {"key": key, "loci": loci}
    return out


app = typer.Typer(add_completion=False, help="Citations of library works linked to the passage they name.")


@app.command("index")
def index_command(
    out: Annotated[Path, typer.Option(help="Where to write it (default: the packaged file)")] = INDEX,
    api: Annotated[str | None, typer.Option(help="Platform API (default SCHOLA_API_URL)")] = None,
) -> None:
    """Refresh library-index.json from the live outlines."""
    built = build(api)
    # a partial index would silently unlink every work it lacks: keep the old file
    if missing := [slug for slug in slugs() if slug not in built]:
        sys.exit(f"REFUSED: not live, unkeyed or without loci: {', '.join(missing)}; {out} unchanged")
    out.write_text(json.dumps(built, ensure_ascii=False, indent=0) + "\n", encoding="utf-8")
    print(f"{len(built)} work(s), {sum(len(r['loci']) for r in built.values())} loci -> {out}")


@app.command("find")
def find_command(text: Annotated[str, typer.Argument(help="A sentence to try")]) -> None:
    """Show what the finder links in one sentence."""
    for candidate in find(text):
        print(f"{candidate.display!r} -> {candidate.target}")


if __name__ == "__main__":
    app()
