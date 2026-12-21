#!/usr/bin/env python3
"""Diplomatic page files -> edition page files, every change on record.

An early print is transcribed DIPLOMATICALLY first: every abbreviation mark,
long s, ligature, u/v and i/j as printed. Reading and normalizing in one pass
measurably costs accuracy, and the diplomatic layer is the training data for
cheaper readers later. This module derives the edition layer from it, in the
order that keeps each decision as cheap and as safe as it can be.
abbreviations.tsv columns: ``pattern  expansion  kind  note  glyph`` (glyph:
the character the reader must emit, needed only for regex rows):

1. **Decisions** already taken by an editor (LLM with the scan, or a scan
   adjudication) for a token -- per occurrence, per page or everywhere.
2. **The edition's abbreviation table** (``abbreviations.tsv``, written at
   scouting from the sample pages): marks this fount uses with exactly one
   meaning. Rows: ``pattern<TAB>expansion<TAB>kind<TAB>note`` where kind is
   ``literal`` (substring anywhere), ``token`` (whole token) or ``regex``
   (Python regex over the token, ``\\1`` groups allowed). A position-dependent
   mark (``;`` after b = -bus, after q = -que) is a regex row.
3. **Safe built-in rules**: print accents dropped (``quòd``, ``à``; diaeresis
   kept), vowel-value V in capitals -> U (``SVMMARIVM``; Roman numerals
   kept), v after q / before a consonant / word-final -> u (``Qvibvs``),
   ``æ œ ę`` -> ae oe ae (case-aware), long s -> s
   (the diplomatic layer writes ``ſ`` only where the print has it), ``⁊`` and
   ``&`` -> et, ``&c.`` -> etc., typographic ligatures, consonantal j -> i.
   An abbreviation with one expansion in every context is expanded:
   ``sc.``/``scil.`` -> scilicet, ``etc.`` -> et cetera (``BUILTIN_ABBREVIATIONS``).
   One whose case decides its form (``cap.`` caput/capite, ``lib.``
   liber/libro, ``D. Tho.`` Thomas/Thomae) stays as printed, and an edition's
   own table row for the same pattern wins.
4. **Lexicon decisions** for the nasal bar (a tilde/macron over a vowel = an
   omitted m OR n) and for u/v: every m/n and u/v reading of the token is
   generated and the corpus lexicon picks (``unique`` / ``frequency`` at
   DOMINANCE x / ``prefer``: the edition's own spelled-out habit). Case is
   kept (``QVOD`` -> ``QUOD``). A medial v is never varied (always a
   consonant). A form the lexicon does not know gets u -> v between vowels
   (method ``pattern``).
5. Anything still carrying a mark, a ``variant``/``none`` lexicon result, or
   a table expansion that yields a form the lexicon has never seen
   (``rule-oov``: ``ꝓcisam`` -> *procisam*, where the fount's p-bar was *prae*),
   goes to ``pending.tsv`` for the editor pass; the token is left as printed
   in the edition page so the orthography gate keeps failing until it is
   decided. The editor answers in ``decisions.tsv`` and the run is repeated.

A separate, non-blocking report, ``long-s.tsv``, lists tokens where reading
an ``f`` as a long s gives a known word: ``fed`` (unknown) vs ``sed`` is a
misread to fix in the diplomatic layer; ``fit`` vs ``sit`` (both known) is a
context question for the editor.

Every applied change is written to ``expansions.tsv`` (page, diplomatic,
edition, method, detail, count): the edition is reproducible from the
diplomatic layer, and each row is a training pair. Fields use standard TSV quoting (including bare carriage returns); read
the record with a CSV reader and a tab delimiter.

decisions.tsv columns: ``page  token  occurrence  edition  method  evidence``
(``page`` and ``occurrence`` may be ``*``; method ``editor`` or ``scan``).

Usage:

    python3 -m exscriptor.expand brief abbreviations.tsv     # the reading brief's mark list
    python3 -m exscriptor.expand run --pages 'diplomatic/*.md' --out-dir edition \\
        --table abbreviations.tsv --lexicon .cache/latin-lexicon.json \\
        --decisions decisions.tsv --record expansions.tsv

Exits 1 while anything is pending (``--allow-pending`` for a progress run).
"""
from __future__ import annotations

import csv
import functools
import glob as globmod
import itertools
import json
import os
import re
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

import typer
from typing_extensions import Annotated

from exscriptor import cache, house
from exscriptor import lexicon as lx
from exscriptor.orthography_screen import char_category, read_allow_file

TOKEN = re.compile(r"(?:[^\W\d_]|[̀-ͯ᷀-᷿︠-︯])+")
NASAL = {0x0303, 0x0304, 0x0305}
MAX_CANDIDATES = 256
BUILTIN_CHARS = {
    "ſ": "s", "ę": "ae", "Ę": "Ae", "⁊": "et",
    "ﬀ": "ff", "ﬁ": "fi", "ﬂ": "fl", "ﬃ": "ffi", "ﬄ": "ffl", "ﬅ": "st", "ﬆ": "st",
}
QUE_MARK = re.compile(r"(?<=[^\W\d_])q[;3ꝫ](?![\d])")
# A drop cap read with the small capital the print sets after it (« DIco », « QUæritur », « PRima »:
# 61 in Billuart t4, live): the diplomatic keeps it, the edition sets one word. A roman ordinal
# (« IIae ») and « SSmi », « DDnus » are not.
DROP_CAP_SMALL = re.compile(r"(?m)^((?:\^\[[^\]\n]*\])?[ \t]*\*{0,2})(?![IVXLCDM]+(?:a|ae|æ|us|um|o)?\b|SS|DD)"
                            # after the paragraph's margin note too; a word all in capitals (« UTINAM »,
                            # « DE ») is the print's opening style, kept
                            r"(?!(?:AE|OE)[a-zæœſ])"  # « AEgyptiis »: a digraph, the orthography screen's
                            r"([A-Z])([A-ZÆŒ][a-zæœſ]+)")
LIGATURES = {"æ": "ae", "œ": "oe", "Æ": "Ae", "Œ": "Oe"}
COMMENT = re.compile(r"<!--.*?-->", re.S)
# what a page's first and last word are not: its comment and its layer lines (« <<<END THOMAS>>> »)
UNSET = re.compile(r"<!--.*?-->|^<<<[^\n]*>>>$", re.S | re.M)
METADATA = re.compile(r"⟦(?:M|R|R-NOTE|NOTE-CONTINUES|CONTINUED-NOTE)⟧")
# a note's label may be its number or « N. » (Scotus Academicus: ^[N. Editor's note: …])
EDITOR_NOTE = re.compile(r"^(?:⟦R-NOTE⟧\s*)?(?:(?:\d+|N)\.\s*)?Editor['’]s note", re.I)
# an editor's note set in brackets inside a print's note: ^[*Matth.* 25. [Editor's note: the print reads …]]
BRACKETED_NOTE = re.compile(r"(?<!\^)\[(?=(?:(?:\d+|N)\.\s*)?Editor['’]s note)", re.I)


def _closing(text: str, j: int) -> int:
    """The index of the bracket that closes the one at ``j`` (the end, if none does)."""
    depth, k = 0, j
    while k < len(text):
        depth += {"[": 1, "]": -1}.get(text[k], 0)
        if depth == 0:
            break
        k += 1
    return k


def _bracketed(text: str) -> list[tuple[bool, str]]:
    """``text`` with each bracketed editor's note (``[Editor's note: …]``) protected."""
    out, start = [], 0
    for m in BRACKETED_NOTE.finditer(text):
        if m.start() < start:
            continue
        k = _closing(text, m.start())
        out += [(False, text[start:m.start()]), (True, text[m.start():k + 1])]
        start = k + 1
    return out + [(False, text[start:])]


def split_protected(text: str) -> list[tuple[bool, str]]:
    """(protected, segment) pieces. Metadata markers, comments and editor's notes are
    protected: copied verbatim, because an editor's note quotes the print
    ("the print reads iuuificantem"), and normalizing it would falsify that."""
    out: list[tuple[bool, str]] = []
    for part in re.split(r"(<!--.*?-->)", text, flags=re.S):
        if part.startswith("<!--"):
            out.append((True, part))
            continue
        start = i = 0
        while (j := part.find("^[", i)) >= 0:
            k = _closing(part, j + 1)
            if EDITOR_NOTE.match(part[j + 2:k].strip()):
                out += [*_bracketed(part[start:j]), (True, part[j:k + 1])]
                start = k + 1
            i = k + 1
        out += _bracketed(part[start:])
    pieces = []
    for protected, part in out:
        if protected:
            pieces.append((True, part))
        else:
            pieces.extend((bool(METADATA.fullmatch(piece)), piece)
                          for piece in re.split(f"({METADATA.pattern})", part) if piece)
    return pieces


def recase(src: str, target: str) -> str:
    letters = [c for c in src if c.isalpha()]
    if len(letters) > 1 and all(c.isupper() for c in letters):
        return target.upper()
    if letters and letters[0].isupper():
        return target[:1].upper() + target[1:]
    return target


@functools.lru_cache(maxsize=65536)
def has_mark(token: str) -> bool:
    return any(char_category(c) == "abbrev-mark" for c in token) or \
        any(ord(c) in NASAL | set(range(0x0363, 0x0370)) for c in unicodedata.normalize("NFD", token))


@dataclass
class Rule:
    pattern: str
    expansion: str
    kind: str
    rx: re.Pattern | None = None
    note: str = ""
    glyph: str = ""


    def apply(self, token: str) -> str:
        if self.kind == "literal":
            return token.replace(self.pattern, self.expansion)
        if self.kind == "token":
            return recase(token, self.expansion) if token.lower() == self.pattern.lower() else token
        return self.rx.sub(self.expansion, token)


# Latin abbreviations with exactly one expansion in every context, so no edition has to
# decide them: "sc." and "scil." are scilicet (indeclinable), and "etc." is et cetera.
# An abbreviation whose case decides its form ("cap." = caput? capite?, "lib." = liber?
# libro?, "D. Tho." = Thomas? Thomae?) is NOT here: those stay as printed.
# An edition's own abbreviations.tsv row for the same pattern wins (a work may keep them).
BUILTIN_ABBREVIATIONS = (
    Rule(r"\bscil\.", "scilicet", "text-regex", re.compile(r"\bscil\."),
         "the print's scilicet, abbreviated"),
    Rule(r"\bsc\.", "scilicet", "text-regex", re.compile(r"\bsc\."),
         "the print's scilicet, abbreviated"),
    Rule(r"\betc\.", "et cetera", "text-regex", re.compile(r"\betc\."),
         "the print's et cetera, abbreviated"),
)



def read_table(path: Path) -> list[Rule]:
    rules = []
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip() or line.startswith("#"):
            continue
        cols = line.split("\t")
        if cols[0] == "pattern" and n == 1:
            continue
        if len(cols) < 3 or cols[2] not in ("literal", "token", "regex", "text-regex"):
            raise ValueError(f"{path}:{n}: want pattern<TAB>expansion<TAB>literal|token|regex|text-regex")
        pattern = unicodedata.normalize("NFC", cols[0])
        rules.append(Rule(pattern, cols[1], cols[2],
                          re.compile(pattern) if cols[2] in ("regex", "text-regex") else None,
                          cols[3].strip() if len(cols) > 3 else "",
                          unicodedata.normalize("NFC", cols[4].strip()) if len(cols) > 4 else ""))
    return rules


@dataclass
class Decision:
    page: str
    token: str
    occurrence: str
    edition: str
    method: str
    evidence: str


def read_decisions(path: Path | None) -> list[Decision]:
    if not path or not path.exists():
        return []
    out = []
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        cols = line.split("\t")
        if not line.strip() or line.startswith("#") or (n == 1 and cols[0] == "page"):
            continue
        if len(cols) < 6 or not cols[5].strip() or cols[4] not in ("editor", "scan"):
            raise ValueError(f"{path}:{n}: want page, token, occurrence, edition, editor|scan, evidence")
        out.append(Decision(cols[0], unicodedata.normalize("NFC", cols[1]), cols[2], cols[3], cols[4], cols[5]))
    return out


ACCENTS = {0x0300, 0x0301, 0x0302}  # grave, acute, circumflex; diaeresis is kept
CAPS_V = re.compile(r"(?<=Q)V|V(?=[^AEIOUY])|V$")
# A consonantal v is always followed by a vowel, and q is always followed by
# u: so v after q, before a consonant or at a word's end is the vowel u
# (small capitals transcribed in lower case: Qvibvs, vbiqve -> Quibus, ubique).
LOWER_V = re.compile(r"v(?=[^aeiouyAEIOUY\W\d_])|v$")
QV = re.compile(r"(?<=[qQ])[vV]")
# Fallback for forms the lexicon does not know: u between vowels is a
# consonant (concursiua, suauis, euentus). Recorded as method 'pattern'.
VUV = re.compile(r"(?<=[aeiouy])u(?=[aeiouy])")
# The other places a u is certainly a consonant in a form the lexicon does not
# know: word-initial before a vowel (uenerabilium), and after a verbal prefix
# (conuocasse, inuitantibus).
INITIAL_V = re.compile(r"^u(?=[aeio])")
PREFIX_V = re.compile(r"^((?:re|e|de|pre)?(?:con|in|ad|ob|sub|per|inter|trans))u(?=[aeio])")


@functools.lru_cache(maxsize=65536)
def uv_pattern(low: str) -> str:
    return VUV.sub("v", PREFIX_V.sub(r"\1v", INITIAL_V.sub("v", low)))
# A well-formed Roman numeral is never a word to normalize: lib. iv, cap. xv
# (the v rules would read them as iu, xu). vlli is not well-formed, so it still
# becomes ulli.
ROMAN = re.compile(r"m{0,4}(cm|cd|d?c{0,3})(xc|xl|l?x{0,3})(ix|iv|v?i{0,3})", re.I)


@functools.lru_cache(maxsize=65536)
def strip_accents(token: str) -> str:
    out = []
    for ch in token:
        base, *marks = unicodedata.normalize("NFD", ch)
        if base.lower() in "aeiouy" and {ord(m) for m in marks} & ACCENTS:
            rest = "".join(m for m in marks if ord(m) not in ACCENTS)
            out.append(unicodedata.normalize("NFC", base + rest))
        else:
            out.append(ch)
    return "".join(out)


def accent_as_nasal(token: str) -> str:
    """Each accented vowel read as a nasal bar: some founts cut the stroke
    for an omitted m/n like an acute (reſpódeo, cótingens, nuſquá)."""
    out = []
    for ch in token:
        base, *marks = unicodedata.normalize("NFD", ch)
        if base.lower() in "aeiouy" and {ord(m) for m in marks} & ACCENTS:
            out.append(unicodedata.normalize("NFC", base + "̃"))
        else:
            out.append(ch)
    return "".join(out)


DIPLOMATIC_RULES = """\
Transcribe DIPLOMATICALLY: copy what is printed, letter for letter. Do not
expand, normalize, modernize or correct anything; a later, deterministic step
does that from your page. In particular:

- long s: write ſ (U+017F) wherever the print has a long s; never s, never f.
  Look twice at every f/ſ: they differ only by the crossbar.
- u/v and i/j exactly as printed (vt, prauorum, iam, eius).
- æ œ & as printed. Print accents (quòd, à) as printed.
- A tilde or macron over a vowel: write the vowel with the mark (õ ã ẽ ũ ā ē ī
  ō ū), never the m or n it stands for.
- Every abbreviation mark below: write exactly the character shown, never
  its expansion. A mark that is NOT in this list: write ⟦mark: <describe it>⟧
  and go on; never guess its meaning.
"""


def brief(rules: list[Rule]) -> str:
    """The reading-brief section for a diplomatic transcription, generated
    from the edition's abbreviation table so the two cannot drift apart."""
    lines = [DIPLOMATIC_RULES, "Marks this print uses (copy the character exactly):", ""]
    for r in rules:
        glyph = r.glyph or (r.pattern if r.kind != "regex" else "")
        if not glyph:
            continue
        cps = " ".join(f"U+{ord(c):04X}" for c in glyph if not c.isascii() or not c.isalnum())
        note = f" -- {r.note}" if r.note else ""
        lines.append(f"- `{glyph}` ({cps or 'ASCII'}){note}")
    return "\n".join(lines) + "\n"


@functools.lru_cache(maxsize=65536)
def builtin(token: str, keep_uv: bool = False) -> str:
    token = strip_accents(token)
    letters = [c for c in token if c.isalpha()]
    if not keep_uv:
        if len(letters) >= 3 and all(c.isupper() for c in letters) \
                and not re.fullmatch(r"[IVXLCDM]+", token):
            token = CAPS_V.sub("U", token)
        token = LOWER_V.sub("u", token)
        token = QV.sub(lambda m: "U" if m.group(0) == "V" else "u", token)
    out = []
    for c in token:
        if c in LIGATURES:
            out.append(LIGATURES[c])
        else:
            out.append(BUILTIN_CHARS.get(c, c))
    t = "".join(out)
    t = t.replace("j", "i").replace("J", "I")
    return recase(token, t) if t != token and token.isupper() else t


LONG_S_FLOOR = 20  # an s-reading rarer than this in the corpus is noise
UV_DOMINANCE = 5  # u/v is near-deterministic in a v-consonant corpus


@functools.lru_cache(maxsize=65536)
def _slots(token: str) -> tuple[tuple[str, tuple[str, ...]], ...] | None:
    """(kind, options) per character: 'nasal' (m/n), 'uv' (u/v) or 'fixed'.
    None if the token carries a mark other than a nasal bar."""
    slots = []
    for pos, ch in enumerate(unicodedata.normalize("NFC", token.lower())):
        base, *marks = unicodedata.normalize("NFD", ch)
        codes = {ord(m) for m in marks}
        if codes & NASAL:
            if base not in "aeiouy" or codes - NASAL:
                return None
            slots.append(("nasal", (base + "m", base + "n")))
        elif char_category(ch) == "abbrev-mark":
            return None
        elif ch == "u" or (ch == "v" and pos == 0):
            # Early prints write v at a word's start and u inside it, whatever
            # the sound. So an initial v may be a vowel (vt -> ut) and a medial
            # u a consonant (prauorum -> pravorum), but a medial v is always a
            # consonant: never vary it, or volvit "corrects" to voluit.
            slots.append(("uv", ("u", "v")))
        else:
            slots.append(("fixed", (ch,)))
    return tuple(slots)


@functools.lru_cache(maxsize=65536)
def _candidates_tuple(token: str) -> tuple[str, ...] | None:
    slots = _slots(token)
    if slots is None or all(k == "fixed" for k, _ in slots):
        return None
    combos = 1
    for _, opts in slots:
        combos *= len(opts)
    if combos > MAX_CANDIDATES:
        return None
    return tuple("".join(c) for c in itertools.product(*(o for _, o in slots)))


def candidates(token: str) -> list[str] | None:
    """Every m/n reading of each nasal bar and u/v reading of each u/v.
    None if the token carries another mark or there is nothing to vary."""
    c = _candidates_tuple(token)
    return list(c) if c is not None else None


def _pick(scores: dict, prefer: dict, dominance: int) -> tuple[str, object]:
    known = sorted((k for k in scores if scores[k]), key=lambda k: -scores[k])
    if len(known) == 1:
        return "unique", known[0]
    if not known:
        return "none", None
    top, second = known[0], known[1]
    if scores[top] >= dominance * scores[second]:
        return "frequency", top
    if prefer.get(top, 0) != prefer.get(second, 0):
        return "prefer", max(known[:2], key=lambda k: prefer.get(k, 0))
    return "variant", None


def _decide_with_deps(token: str, lexicon: Counter, prefer: Counter | None = None) -> tuple[str, str | None, tuple[tuple[str, int], ...]]:
    """Like ``decide``, plus exact ``prefer`` entries consulted on any tie-break."""
    cands = candidates(token)
    if cands is None:
        return ("other-marks" if has_mark(token) else "none"), None, ()
    prefer = prefer or Counter()
    slots = _slots(token)
    nasal_idx = [i for i, (k, _) in enumerate(slots) if k == "nasal"]
    combos = list(itertools.product(*(o for _, o in slots)))
    status = "unique"
    deps: dict[str, int] = {}
    if nasal_idx:
        sig_score: Counter = Counter()
        sig_pref: Counter = Counter()
        sig_forms: dict[tuple, list[str]] = defaultdict(list)
        for c in combos:
            sig = tuple(c[i] for i in nasal_idx)
            form = "".join(c)
            sig_forms[sig].append(form)
            sig_score[sig] += lexicon.get(form, 0)
            sig_pref[sig] += prefer.get(form, 0)
        for sig in sig_forms:
            sig_score.setdefault(sig, 0)
        known_sigs = sorted((k for k in sig_score if sig_score[k]), key=lambda k: -sig_score[k])
        if len(known_sigs) >= 2 and sig_score[known_sigs[0]] < lx.DOMINANCE * sig_score[known_sigs[1]]:
            for sig in known_sigs[:2]:
                for form in sig_forms[sig]:
                    deps[form] = prefer.get(form, 0)
        status, sig = _pick(sig_score, sig_pref, lx.DOMINANCE)
        if sig is None:
            return status, None, tuple(sorted(deps.items()))
        combos = [c for c in combos if tuple(c[i] for i in nasal_idx) == sig]
    forms = {"".join(c): lexicon.get("".join(c), 0) for c in combos}
    known_forms = sorted((k for k in forms if forms[k]), key=lambda k: -forms[k])
    if len(known_forms) >= 2 and forms[known_forms[0]] < UV_DOMINANCE * forms[known_forms[1]]:
        for form in known_forms[:2]:
            deps[form] = prefer.get(form, 0)
    uv_status, choice = _pick(forms, prefer, UV_DOMINANCE)
    if choice is None:
        return uv_status, None, tuple(sorted(deps.items()))
    order = ["unique", "frequency", "prefer"]
    return order[max(order.index(status), order.index(uv_status))], choice, tuple(sorted(deps.items()))


def decide(token: str, lexicon: Counter, prefer: Counter | None = None) -> tuple[str, str | None]:
    """(status, choice) for a token by the lexicon; choice is lower-case.

    Two questions, decided in turn: which m/n each nasal bar stands for
    (scored over all u/v spellings, so a corpus that writes both does not
    split the vote), then which u/v spelling of that reading."""
    status, choice, _ = _decide_with_deps(token, lexicon, prefer)
    return status, choice


@dataclass
class Result:
    text: str
    changes: list[tuple[str, str, str, str]] = field(default_factory=list)  # dip, ed, method, detail
    pending: list[tuple[str, int, str, str]] = field(default_factory=list)  # token, occ, status, cands


def expand_text(text: str, page: str, *, rules: list[Rule], decisions: list[Decision],
                lexicon: Counter | None, prefer: Counter | None = None,
                keep: set[str] | None = None, keep_uv: bool = False,
                prev_tail: str | None = None, next_head: str | None = None,
                spelling: list[house.Row] | None = None,
                _decide_cache: dict[str, tuple[str, str | None, tuple[tuple[str, int], ...]]] | None = None,
                _prefer_deps: dict[str, int] | None = None) -> Result:
    """keep_uv: the print's u/v already follows the house rule (a modern print):
    no u/v rule runs and the lexicon decides only nasal bars.

    prev_tail / next_head: the other half of a word hyphenated across the
    page break (the previous page's last fragment, the next page's first
    token). The lexicon decides u/v on the joined word: iu- + stitiam keeps
    iu, uir- + tutem becomes vir-.

    spelling: the corpus spelling map (``house.read_map``), applied last, to
    the edition's word forms; the house's stop spacing always runs."""
    res = Result("")
    text = unicodedata.normalize("NFC", text)
    # Marks that are not letters (&, the Tironian et, a table's ';'-style
    # signs) never form part of a token: expand them in the running text.
    text_rules = [("&c.", "etc.", "builtin"), ("&", "et", "builtin"), ("⁊", "et", "builtin")]
    text_rules += [(r.pattern, r.expansion, f"table:{r.pattern}") for r in rules
                   if r.kind == "literal" and not any(c.isalpha() for c in r.pattern)]
    # a run of spaces inside a line is the reader's (« ^[ibid.]  2º. »), never the print's; a fenced
    # table or diagram aligns with spaces and keeps them
    if "```" not in text:
        text = re.sub(r"(?<=\S)[ \t]{2,}(?=\S)", " ", text)
    text = DROP_CAP_SMALL.sub(lambda m: res.changes.append((m[2] + m[3], m[2] + m[3].lower(), "rule", "builtin:drop-cap"))
                              or m[1] + m[2] + m[3].lower(), text)
    body = split_protected(text)
    for pat, rep, detail in text_rules:
        n = sum(s.count(pat) for keep_, s in body if not keep_)
        if n:
            body = [(k, s if k else s.replace(pat, rep)) for k, s in body]
            res.changes += [(pat, rep, "rule", detail)] * n
    # The -que mark after a letter, `q;` (or its 3-shaped form), is one mark with its sign:
    # no Latin word ends in q, so the ';' is never a stop here (Cappelli; Hurtado p3-012).
    for i, (k, part) in enumerate(body):
        if not k:
            body[i] = (k, QUE_MARK.sub(lambda m: res.changes.append((m[0], "que", "rule", "builtin:q;")) or "que", part))
    # Context-dependent punctuation belongs to an edition's explicit text
    # rules, before word tokenization (which intentionally excludes stops).
    # The unambiguous abbreviations no edition has to decide are applied here too,
    # unless the edition's table carries its own row for the same pattern.
    overridden = {r.pattern for r in rules if r.kind == "text-regex"}
    for rule in [r for r in BUILTIN_ABBREVIATIONS if r.pattern not in overridden] + rules:
        if rule.kind != "text-regex":
            continue
        detail = "builtin:abbreviation" if rule in BUILTIN_ABBREVIATIONS else f"table:{rule.pattern}"
        def text_repl(match):
            replacement = match.expand(rule.expansion)
            if replacement != match[0]:
                res.changes.append((match[0], replacement, "rule", detail))
            return replacement
        body = [(k, part if k else rule.rx.sub(text_repl, part)) for k, part in body]
    for i, (k, part) in enumerate(body):
        if not k:
            # A stop after a protected span (``conclusio^[...] : Id``) needs the
            # span's last character as context: the part itself starts at the space.
            ctx = body[i - 1][1][-1:] if i and body[i - 1][0] and not body[i - 1][1][-1:].isspace() else ""
            spaced, n = house.STOP_SPACE.subn("", ctx + part)
            res.changes += [(" ", "", "rule", "house:stop-spacing")] * n
            body[i] = (k, spaced[len(ctx):])
    rules = [r for r in rules if r.kind != "text-regex" and not (r.kind == "literal" and not any(c.isalpha() for c in r.pattern))]
    seen: Counter = Counter()
    total_seen = 0
    by_key = {(d.page, d.token, d.occurrence): d for d in decisions}
    dcache = _decide_cache if _decide_cache is not None else {}

    def _decide(t: str) -> tuple[str, str | None]:
        k = t.lower()
        hit = dcache.get(k)
        if hit is None:
            hit = _decide_with_deps(t, lexicon, prefer)
            dcache[k] = hit
        if _prefer_deps is not None and hit[2]:
            for form, cnt in hit[2]:
                _prefer_deps[form] = cnt
        return hit[0], hit[1]

    # Comments (the notes layer) and editor's notes are copied, never
    # expanded; a note's words still count toward occurrence numbers, so
    # decisions keyed by occurrence do not move.
    out_parts = []
    for protected, part in body:
        if protected:
            if not part.startswith("<!--") and not METADATA.fullmatch(part):
                for tok in TOKEN.findall(part):
                    seen[tok] += 1
                    total_seen += 1
            out_parts.append(part)
            continue

        def repl(m: re.Match) -> str:
            nonlocal total_seen
            tok = m.group(0)
            seen[tok] += 1
            total_seen += 1
            occ = str(seen[tok])
            d = (by_key.get((page, tok, occ)) or by_key.get((page, tok, "*"))
                 or by_key.get(("*", tok, "*")))
            if keep and tok in keep or ROMAN.fullmatch(tok):
                return tok
            if d:
                if d.edition != tok:
                    res.changes.append((tok, d.edition, d.method, d.evidence))
                return d.edition
            cur, method = tok, None
            for r in rules:
                # A lone letter is a siglum read from its citation (q. quaestio, p. pars),
                # never a mark: `q$` -> que turned thirty "q." into "que." (Hurtado p3-012).
                if len(tok) == 1 and tok.isascii() and tok.isalpha() and r.kind != "token":
                    continue
                nxt = r.apply(cur)
                if nxt != cur:
                    cur, method = nxt, f"table:{r.pattern}"
            # An accent whose stripped form the lexicon does not know, but
            # whose nasal reading it does, is a nasal stroke: the lexicon
            # decides it below like any nasal bar.
            if lexicon is not None and strip_accents(cur) != cur:
                plain, nasal = builtin(cur, keep_uv), accent_as_nasal(cur)
                if not lexicon.get(plain.lower()) and _decide(plain)[1] is None \
                        and _decide(builtin(nasal, keep_uv))[1] is not None:
                    cur = nasal
            nxt = builtin(cur, keep_uv)
            if nxt != cur:
                cur, method = nxt, method or "builtin"
            detail = method
            # A word cut at a hyphen is decided on the joined word, never alone
            # (iu- of iu-stitiam is not iv).
            fragment = m.string[m.end():m.end() + 1] == "-"
            at_end = fragment and next_head and not m.string[m.end() + 1:].strip(" \t\n*_")
            at_start = prev_tail and total_seen == 1
            if (at_end or at_start) and lexicon is not None and not keep_uv:
                left, right = (cur, builtin(next_head)) if at_end else (builtin(prev_tail), cur)
                joined = left + right
                if _candidates_tuple(joined) is not None and not any(k == "nasal" for k, _ in _slots(joined)):
                    status, choice = _decide(joined)
                    if choice is None and status == "none" and uv_pattern(joined.lower()) != joined.lower():
                        status, choice = "pattern", uv_pattern(joined.lower())
                    if choice is not None:
                        new = recase(cur, choice[:len(left)] if at_end else choice[len(left):])
                        if new != tok:
                            res.changes.append((tok, new, "lexicon", f"seam {status}"))
                        return new
                fragment = True
            if lexicon is not None and not fragment and _candidates_tuple(cur) is not None \
                    and not (keep_uv and not any(k == "nasal" for k, _ in _slots(cur))):
                status, choice = _decide(cur)
                if choice is not None and ROMAN.fullmatch(choice):
                    choice = None  # u is no numeral: Lu (Lucas) is not lv
                if choice is not None and recase(cur, choice) != cur:
                    if recase(cur, choice) != tok:
                        res.changes.append((tok, recase(cur, choice), "lexicon", status))
                    return recase(cur, choice)
                # A capital the lexicon does not know, inside a sentence, is a name in its own
                # spelling (Juenin, Bouillon: Billuart V), never a Latin u to make a v.
                before = m.string[:m.start()].rstrip(" \t*_“«\"([")
                name = cur[:1].isupper() and bool(before) and before[-1] not in ".?!:\n"
                if status == "none" and not keep_uv and not has_mark(cur) and not name \
                        and uv_pattern(cur.lower()) != cur.lower():
                    nxt = recase(cur, uv_pattern(cur.lower()))
                    res.changes.append((tok, nxt, "pattern", "consonantal u"))
                    return nxt
                if status == "variant" and not has_mark(cur):
                    # both u/v spellings are attested and neither dominates
                    # (praeuia / praevia): the editor decides, never silence
                    res.pending.append((tok, seen[tok], "uv-variant",
                                        " ".join(f"{c}:{lexicon.get(c, 0)}" for c in candidates(cur))))
                    return tok
                if status in ("variant", "none") and has_mark(cur):
                    res.pending.append((tok, seen[tok], status,
                                        " ".join(f"{c}:{lexicon.get(c, 0)}" for c in candidates(cur))))
                    return tok
            if has_mark(cur):
                res.pending.append((tok, seen[tok], "other-marks", ""))
                return tok
            if lexicon is not None and method and method.startswith("table:") \
                    and lexicon.get(cur.lower(), 0) == 0:
                # a mark rule that yields a non-word read the mark wrongly
                # (p-loop vs p-bar: procisam / praecisam): the editor decides
                res.pending.append((tok, seen[tok], "rule-oov", cur))
                return tok
            if cur != tok:
                res.changes.append((tok, cur, "rule", detail))
            return cur

        out_parts.append(TOKEN.sub(repl, part))
    res.text, caps = house.citation_capitals("".join(out_parts))
    res.changes += [(a, b, "rule", "house:citation-numeral") for a, b in caps]
    if spelling:
        _apply_spelling(res, spelling, keep, prev_tail, next_head)
    return res


def _apply_spelling(res: Result, spelling: list[house.Row], keep: set[str] | None,
                    prev_tail: str | None, next_head: str | None) -> None:
    # The halves of a word a page break splits are never respelled alone
    # (simi- + liter is not simi- + litter): the joined word decides, and
    # only a change wholly inside this page's half is applied.
    protect = (keep or set()) | {t for t, *_ in res.pending}
    head = seam_head(res.text) if prev_tail else None
    tail = seam_tail(res.text) if next_head else None
    protect |= {w for w in (head, tail) if w}
    res.text, changed = house.apply_spelling(res.text, spelling, protect)
    res.changes += [(a, b, "spelling", f"map:{r.form}") for a, b, r in changed]
    right = builtin(next_head) if tail else ""
    hit = house.respell(tail + right, spelling) if tail else None
    if hit and hit[0].lower().endswith(right.lower()) and (keep is None or tail not in keep):
        new = hit[0][:len(hit[0]) - len(right)]
        m = re.search(rf"{re.escape(tail)}(?=-(?:\s|[*_]|<!--.*?-->|<<<[^\n]*>>>)*$)", res.text, re.S)
        if m and new != tail:
            res.text = res.text[:m.start()] + new + res.text[m.end():]
            res.changes.append((tail, new, "spelling", f"map:{hit[1].form} seam"))


def seam_tail(text: str) -> str | None:
    """The fragment a page ends on when it ends with a hyphen (``iu-``)."""
    m = re.search(rf"({TOKEN.pattern})-[*_]*$", UNSET.sub("", text).rstrip())  # « tempora-* »
    return m.group(1) if m else None


def seam_head(text: str) -> str | None:
    m = TOKEN.search(UNSET.sub(" ", text))
    return m.group(0) if m else None


def long_s_report(texts: list[str], lexicon: Counter, pages: list[str] | None = None,
                  decisions: list[Decision] = (), *, store: cache.Store | None = None) -> list[tuple[str, int, str, int, str]]:
    """(token, count, s-reading, its lexicon count, kind) for f/long-s doubts.

    Empty when no page has a long s: the print has none, so an f is an f.
    An occurrence the editor decided (decisions.tsv, the same keys as
    expand_text, an identity decision included) is no longer a doubt."""
    if not any("ſ" in t for t in texts):
        return []
    decs_by_page: dict[str, list[tuple[str, str, str]]] = defaultdict(list)
    global_decs: list[tuple[str, str, str]] = []
    for d in decisions:
        key = (d.page, d.token, d.occurrence)
        if d.page == "*":
            global_decs.append(key)
        else:
            decs_by_page[d.page].append(key)
    global_dec_sha = cache.hash_obj(sorted(global_decs)) if global_decs else "0"
    toks: Counter = Counter()
    live_keys: set[str] = set()
    for page, text in zip(pages or [""] * len(texts), texts):
        page_decs = decs_by_page.get(page, [])
        if store is not None and store.enabled:
            dsha = f"{global_dec_sha}:{cache.hash_obj(sorted(page_decs))}" if page_decs else global_dec_sha
            ck = f"{page}:{cache.hash_str(text)}:{dsha}"
            live_keys.add(ck)
            cached = store.get("long_s_page", ck)
            if cached is not None:
                toks.update(cached)
                continue
        dec = set(global_decs) | set(page_decs)
        per: Counter = Counter()
        seen: Counter = Counter()
        for t in TOKEN.findall(COMMENT.sub(" ", unicodedata.normalize("NFC", text))):
            seen[t] += 1
            # long s has no capital: only a lower-case f can be a misread (Forte is an F)
            if "f" in t and not {(page, t, str(seen[t])), (page, t, "*"), ("*", t, "*")} & dec:
                per[t.lower()] += 1
        toks.update(per)
        if store is not None and store.enabled:
            store.set("long_s_page", ck, dict(per))
    if store is not None and store.enabled:
        store.prune("long_s_page", live_keys)
    out = []
    for tok, n in toks.items():
        idx = [i for i, c in enumerate(tok) if c == "f"]
        for i in idx:
            alt = tok[:i] + "s" + tok[i + 1:]
            a, f = lexicon.get(alt, 0), lexicon.get(tok, 0)
            if a < LONG_S_FLOOR or a * lx.DOMINANCE < f:
                continue  # the s-reading is rare, or negligible next to the f-reading
            kind = "misread" if f * lx.DOMINANCE < a else "context"
            out.append((tok, n, alt, lexicon[alt], kind))
    return sorted(out, key=lambda r: (r[4], -r[1]))


app = typer.Typer(add_completion=False, help="Diplomatic -> edition pages, and the reading brief.")


@app.command("brief")
def brief_cmd(table: Annotated[Path, typer.Argument(help="The edition's abbreviations.tsv")]):
    """Print the diplomatic-reading brief section generated from the table."""
    print(brief(read_table(table)), end="")


FLAGS_NAME = "EXPAND.json"


def work_uv(work_json: Path, keep_uv: bool) -> bool:
    """The print's u/v choice comes from work.json (``"uv": "as-printed" | "normalize"``), so a
    forgotten flag cannot restyle a modern print (Franzelin, 2026-10-11; the French, 2026-10-30)."""
    try:
        uv = json.loads(work_json.read_text(encoding="utf-8")).get("uv")
    except (OSError, ValueError):
        return keep_uv
    if uv == "normalize" and keep_uv:
        raise typer.BadParameter(f'{work_json} declares "uv": "normalize"; --keep-uv contradicts it')
    return keep_uv or uv == "as-printed"


def _flags(out_dir: Path, **opts) -> dict:
    """The options that shape the edition, paths relative to the work dir (the
    edition's parent), so the record holds on another machine."""
    base = out_dir.resolve().parent
    out = {}
    for k, v in opts.items():
        if isinstance(v, Path):
            out[k] = os.path.relpath(v.resolve(), base)
        elif v:
            out[k] = v
    return out


def _cli(flags: dict) -> str:
    return " ".join(f"--{k.replace('_', '-')}" + ("" if v is True else f" {v}") for k, v in flags.items())


def paragraph_breaks(text: str, page: str, marker: str, literals: set[int]) -> tuple[str, int]:
    """Apply a scout-selected mark to a page, preserving explicitly literal uses."""
    parts = text.split(marker)
    count = len(parts) - 1
    if any(i < 1 or i > count for i in literals):
        raise ValueError(f"{page}: literal marker occurrence is out of range (found {count})")
    output = parts[0]
    for i, tail in enumerate(parts[1:], 1):
        if i in literals:
            output += marker + tail
            continue
        # Never create a paragraph inside an inline note or an HTML comment.
        if output.rfind("^[") > output.rfind("]") or output.rfind("<!--") > output.rfind("-->"):
            raise ValueError(f"{page}: marker {i} is inside a note or comment; classify it as literal")
        output = output.rstrip(" \t\n") + ("\n\n" if output.strip() else "") + tail.lstrip(" \t\n")
    return output, count - len(literals)


@app.command("run")
def main(
    pages: Annotated[list[str], typer.Option(help="Diplomatic page files (globs, repeatable)")],
    out_dir: Annotated[Path, typer.Option(help="Directory for the edition page files")],
    record: Annotated[Path, typer.Option(help="expansions.tsv to write")],
    table: Annotated[Path | None, typer.Option(help="The edition's abbreviations.tsv")] = None,
    lexicon: Annotated[Path | None, typer.Option(help="Corpus lexicon JSON (nasal bars, u/v, long s)")] = None,
    decisions: Annotated[Path | None, typer.Option(help="decisions.tsv from the editor pass")] = None,
    allow_file: Annotated[Path | None, typer.Option(help="Tokens copied verbatim (the orthography allow-file)")] = None,
    allow_pending: Annotated[bool, typer.Option(help="Exit 0 even with pending tokens")] = False,
    keep_uv: Annotated[bool, typer.Option(help="The print's u/v already follows the house rule (modern print): leave it")] = False,
    spelling_map: Annotated[Path | None, typer.Option(help="A spelling list replacing the corpus list shipped with exscriptor")] = None,
    punctuation: Annotated[Path | None, typer.Option(help="The editor's punctuation/case rows (default: punctuation.tsv next to the record)")] = None,
    paragraphs: Annotated[Path | None, typer.Option(help="Reconnaissance paragraph marker and literal exceptions JSON")] = None,
    check: Annotated[bool, typer.Option(help="Write nothing: report the edition pages a fresh run would change, exit 1 if any")] = False,
    new_flags: Annotated[bool, typer.Option(help=f"Rebuild with options other than the ones {FLAGS_NAME} recorded (a deliberate restyle)")] = False,
    no_cache: Annotated[bool, typer.Option("--no-cache", help="Ignore and do not write <work>/tmp/expand-cache.json")] = False,
):
    """Derive edition pages from diplomatic pages; record every change."""
    paths = sorted({Path(p) for g in pages for p in (globmod.glob(g) or [g]) if Path(p).is_file()})
    if not paths:
        raise typer.BadParameter("no page files matched")
    keep_uv = work_uv(out_dir.resolve().parent / "work.json", keep_uv)
    flags = _flags(out_dir, table=table, lexicon=lexicon, decisions=decisions, allow_file=allow_file,
                   keep_uv=keep_uv, spelling_map=spelling_map, punctuation=punctuation, paragraphs=paragraphs)
    recorded_path = out_dir / FLAGS_NAME
    recorded = json.loads(recorded_path.read_text(encoding="utf-8")) if recorded_path.exists() else {}
    if "spelling_map" in recorded and not (out_dir.resolve().parent / recorded["spelling_map"]).exists():
        # a pre-2026-11-07 copy of the corpus list, since deleted: the shipped list replaces it
        recorded.pop("spelling_map")
    lost = {k: v for k, v in recorded.items() if flags.get(k) != v}
    if lost and not new_flags:
        raise typer.BadParameter(
            f"{out_dir} was built with {_cli(recorded)}; this run drops or changes {_cli(lost)}, which "
            "restyles the edition (2026-10-30: a run without --keep-uv rewrote the French). Pass the "
            "recorded options, or --new-flags to restyle deliberately.")
    rules = read_table(table) if table else []
    decs = read_decisions(decisions)
    # A form one source attests may be that source's misread (uitupero, 2026-12-03):
    # it never decides a spelling. A lexicon without spread decides as before.
    try:
        lex = lx.load(lexicon, lx.SCREEN_SPREAD) if lexicon else None
    except ValueError:
        lex = lx.load(lexicon)
    raw = {p: p.read_text(encoding="utf-8") for p in paths}
    paragraph_config = json.loads(paragraphs.read_text(encoding="utf-8")) if paragraphs else None
    if paragraph_config is not None:
        import hashlib
        marker = paragraph_config.get("marker")
        literal = paragraph_config.get("literal", {})
        if not isinstance(marker, str) or not marker or not isinstance(literal, dict):
            raise typer.BadParameter("paragraphs JSON needs a nonempty marker and a literal page map")
        page_hashes = paragraph_config.get("page_sha256", {})
        if not isinstance(page_hashes, dict) or set(page_hashes) != set(literal):
            raise typer.BadParameter("paragraphs JSON needs a source page hash for every literal-exception page")
        page_names = {p.stem for p in raw}
        if set(literal) - page_names:
            raise typer.BadParameter("paragraphs JSON names pages outside the input")
        try:
            for p, text in raw.items():
                if p.stem in page_hashes and hashlib.sha256(p.read_bytes()).hexdigest() != page_hashes[p.stem]:
                    raise ValueError(f"{p.stem}: source page hash changed; recheck literal exceptions")
                exceptions = literal.get(p.stem, [])
                if not isinstance(exceptions, list) or any(type(i) is not int for i in exceptions) or len(set(exceptions)) != len(exceptions):
                    raise ValueError(f"{p.stem}: literal exceptions must be unique integer occurrences")
                paragraph_breaks(text, p.stem, marker, set(exceptions))
        except ValueError as e:
            raise typer.BadParameter(str(e))
    work_root = out_dir.resolve().parent
    store = cache.Store(work_root / "tmp" / "expand-cache.json", enabled=not no_cache)
    raw_shas = {p: cache.hash_str(t) for p, t in raw.items()}
    # Build `prefer` incrementally by caching per-unique-page form counts (exact match with lx.build).
    prefer: Counter = Counter()
    seen_texts: set[str] = set()
    live_prefer: set[str] = set()
    for p, t in raw.items():
        if t in seen_texts:
            continue
        seen_texts.add(t)
        psha = raw_shas[p]
        live_prefer.add(psha)
        counts = store.get("prefer", psha)
        if counts is None:
            counts = dict(lx.build([t]))
            store.set("prefer", psha, counts)
        prefer.update(counts)
    store.prune("prefer", live_prefer)
    keep = read_allow_file(allow_file) if allow_file else set()
    map_path = spelling_map or house.default_map()
    # A pair row is decided by the whole work's majority: expand each page once
    # without the spelling list, count the majority on those results, then apply
    # the spelling list directly to the same Result objects (half the work, identical output).
    texts = list(raw.values())
    decide_cache: dict[str, tuple[str, str | None, tuple[tuple[str, int], ...]]] = {}
    seams = [
        (seam_tail(texts[i - 1]) if i else None,
         seam_head(texts[i + 1]) if i + 1 < len(texts) and seam_tail(t) else None)
        for i, t in enumerate(texts)
    ]
    rules_sha = cache.hash_obj([(r.pattern, r.expansion, r.kind) for r in rules])
    lex_sha = cache.hash_bytes(lexicon.read_bytes()) if lexicon else "none"
    keep_sha = cache.hash_obj(sorted(keep)) if keep else "none"
    global_decs = [d for d in decs if d.page == "*"]
    decs_by_page: dict[str, list[Decision]] = defaultdict(list)
    for d in decs:
        if d.page != "*":
            decs_by_page[d.page].append(d)
    global_decs_key = [(d.page, d.token, d.occurrence, d.edition, d.method, d.evidence) for d in global_decs]
    pass1_base = cache.hash_obj([rules_sha, lex_sha, keep_sha, keep_uv, global_decs_key])
    results: list[Result] = []
    live_pass1: set[str] = set()
    for i, (p, t) in enumerate(raw.items()):
        pdecs = decs_by_page.get(p.stem, [])
        pdec_sha = cache.hash_obj([(d.token, d.occurrence, d.edition, d.method, d.evidence) for d in pdecs]) if pdecs else "0"
        ck = cache.hash_obj([pass1_base, p.stem, raw_shas[p], pdec_sha, seams[i][0], seams[i][1]])
        live_pass1.add(ck)
        hit = store.get("pass1", ck)
        if hit is not None and all(prefer.get(k, 0) == v for k, v in hit["prefer_deps"].items()):
            results.append(Result(
                text=hit["text"],
                changes=[tuple(x) for x in hit["changes"]],
                pending=[tuple(x) for x in hit["pending"]],
            ))
            continue
        pdeps: dict[str, int] = {}
        r = expand_text(t, p.stem, rules=rules, decisions=global_decs + pdecs, lexicon=lex, prefer=prefer,
                        keep=keep, keep_uv=keep_uv, prev_tail=seams[i][0], next_head=seams[i][1],
                        _decide_cache=decide_cache, _prefer_deps=pdeps)
        results.append(r)
        store.set("pass1", ck, {
            "text": r.text,
            "changes": [list(x) for x in r.changes],
            "pending": [list(x) for x in r.pending],
            "prefer_deps": pdeps,
        })
    store.prune("pass1", live_pass1)
    spelling, pair_report = house.work_rows_cached(map_path, [r.text for r in results], store)
    punct_path = punctuation or (record.parent / "punctuation.tsv")
    try:
        punct = house.read_punctuation(punct_path) if punct_path.exists() else []
    except ValueError as e:
        raise typer.BadParameter(f"punctuation rows refused (they may move a mark or change case, never a letter):\n{e}")
    spelling_sha = cache.hash_obj([(r.form, r.edition, r.whole, r.exact_case, r.ending) for r in spelling]) if spelling else "none"
    punct_pages = {row.page for row in punct}
    stale, drift = [], []
    agg: Counter = Counter()
    pending = []
    live_spell: set[str] = set()
    if not check:
        out_dir.mkdir(parents=True, exist_ok=True)
    for i, ((p, _text), r) in enumerate(zip(raw.items(), results)):
        prev, nxt = seams[i]
        if spelling:
            sp_key = cache.hash_obj([
                spelling_sha, keep_sha, prev, nxt,
                cache.hash_str(r.text),
                sorted({t for t, *_ in r.pending}),
            ])
            live_spell.add(sp_key)
            sp_hit = store.get("pass2_spelling", sp_key)
            if sp_hit is not None:
                r.text = sp_hit["text"]
                r.changes.extend(tuple(x) for x in sp_hit["added"])
            else:
                before_len = len(r.changes)
                _apply_spelling(r, spelling, keep, prev, nxt)
                store.set("pass2_spelling", sp_key, {
                    "text": r.text,
                    "added": [list(x) for x in r.changes[before_len:]],
                })
        if punct and (p.stem in punct_pages or "*" in punct_pages):
            r.text, applied, gone = house.apply_punctuation(r.text, p.stem, punct)
            r.changes += [(a.find, a.replace, "punctuation", a.rule) for a in applied]
            stale += gone
        if paragraph_config is not None:
            r.text, breaks = paragraph_breaks(r.text, p.stem, marker, set(literal.get(p.stem, [])))
            if breaks:
                r.changes.append((marker, "paragraph break", "paragraph", f"{breaks} occurrences"))
        if check:
            cur = out_dir / p.name
            if not cur.exists() or cur.read_text(encoding="utf-8") != r.text:
                drift.append(p.name)
        else:
            dest = out_dir / p.name
            if not dest.exists() or dest.read_text(encoding="utf-8") != r.text:
                dest.write_text(r.text, encoding="utf-8")
        for change in r.changes:
            agg[(p.stem,) + change] += 1
        pending += [(p.stem,) + row for row in r.pending]
    store.prune("pass2_spelling", live_spell)
    if check:
        print(f"{len(paths)} pages checked against {out_dir}: {len(drift)} would change"
              + (f" ({', '.join(drift[:20])})" if drift else "") + f"; pending={len(pending)}")
        if drift:
            print("The edition is not reproducible from its inputs (a lexicon or map change?): "
                  "pin the frozen readings in decisions.tsv, or re-run and review the diff")
        if drift or pending:
            raise typer.Exit(1)
        return
    recorded_path.write_text(json.dumps(flags, indent=1) + "\n", encoding="utf-8")
    with record.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, delimiter="\t", lineterminator="\n", quoting=csv.QUOTE_ALL)
        writer.writerow(["page", "diplomatic", "edition", "method", "detail", "count"])
        writer.writerows((*key, count) for key, count in sorted(agg.items()))
    pend_path = record.with_name("pending.tsv")
    pend_path.write_text("page\ttoken\toccurrence\tstatus\tcandidates\n" +
                         "".join(f"{a}\t{b}\t{c}\t{d}\t{e}\n" for a, b, c, d, e in pending), encoding="utf-8")
    by_method = Counter()
    for k, n in agg.items():
        by_method[k[3]] += n
    print(f"{len(paths)} pages -> {out_dir}; changes: " +
          ", ".join(f"{m}={n}" for m, n in by_method.most_common()) + f"; pending={len(pending)}")
    print(f"spelling map: {map_path} ({house.map_hash(map_path)})")
    if pair_report:
        print("pairs (the work's majority is written): " + "; ".join(pair_report))
    for row in stale:
        print(f"STALE punctuation row (its text is no longer on {row.page}): {row.find!r} -> {row.replace!r}")
    if lex is not None:
        ls = long_s_report(list(raw.values()), lex, [p.stem for p in raw], decs, store=store)
        ls_path = record.with_name("long-s.tsv")
        ls_path.write_text("token\tcount\ts_reading\ts_count\tkind\n" +
                           "".join("\t".join(map(str, r)) + "\n" for r in ls), encoding="utf-8")
        kinds = Counter(r[4] for r in ls)
        print(f"long-s doubts: {kinds.get('misread', 0)} likely misreads, "
              f"{kinds.get('context', 0)} context questions -> {ls_path}")
    store.save()
    if pending:
        print(f"{len(pending)} token(s) pending an editor decision -> {pend_path}")
    if stale:
        print(f"{len(stale)} punctuation row(s) stale in {punct_path}: re-read those sentences and rewrite the rows")
    if (pending or stale) and not allow_pending:
        raise typer.Exit(1)


if __name__ == "__main__":
    app()
