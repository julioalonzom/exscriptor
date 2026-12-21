#!/usr/bin/env python3
"""Greek text-quality screen: a breathing past a word's opening vowels.

In polytonic Greek a breathing sits only on a word's opening vowel (or
diphthong). One further in is the signature of two kinds of damage that read
fine and pass every count: words run together (``ποιοῦσιναἱ``, a stop
without its space, ``ἔφη.ἀλλὰ``) and a displaced mark (``οἰὀμεθʼ``, an
apostrophe keyed as a smooth breathing, ``δοῦναἰ``). Two orthodox forms carry
one and are passed: crasis fused past the opening cluster (``ἐγᾦμαι``,
``μεντἄν``, ``καλοκἀγαθία``: matched by word, because the coronis U+0343
decomposes to the smooth breathing under NFD and cannot be told apart by
codepoint), and the medial rho breathing (``ἐῤῥήθη``). Anything else genuine
(a coinage like Dionysius' ``αὐτοεἶναι``) is waived per finding.

Ported from John H. Boyer's Aristotle Reader
(github.com/johnhboyer-sys/aristotle-reader,
``pipeline/aristotle_pipeline/quality.py``; spec
``docs/spec-text-quality-gate.md``), under its licence:

    MIT License

    Copyright (c) 2026 John Boyer

    Permission is hereby granted, free of charge, to any person obtaining a copy
    of this software and associated documentation files (the "Software"), to deal
    in the Software without restriction, including without limitation the rights
    to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
    copies of the Software, and to permit persons to whom the Software is
    furnished to do so, subject to the following conditions:

    The above copyright notice and this permission notice shall be included in all
    copies or substantial portions of the Software.

    THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
    IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
    FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
    AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
    LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
    OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
    SOFTWARE.

What changed in the port: tokens are cut here from running text (whitespace,
dashes, the editor's ‹ › ⟨ ⟩), and the report is preflight's findings rather
than Boyer's per-build JSON; ``illegal_breathing`` and the two classifiers are
his, unchanged.

Usage:

    python3 -m exscriptor.greek_screen 'works/x/translation-grc/*.md' [...]

Exits 1 when any word is flagged. Work-agnostic.
"""
from __future__ import annotations

import glob as globmod
import re
import sys
import unicodedata
from collections import Counter
from pathlib import Path

BREATHINGS = {'̓', '̔'}          # smooth, rough
VOWELS = set('αειηιουωΑΕΗΙΟΥΩ')

# A dash joins two words in a dialogue (« ἔφη.—οὐκοῦν »), and the editor's
# angle brackets cut a supplied syllable from its word (« ‹συν›οἰκήσαντος »):
# both are word boundaries. A stop or a comma is not: « ἔφη.ἀλλὰ » has lost its space.
_SPLIT = re.compile(r"[\s‐-―‹›⟨⟩<>]+")
# A Bekker milestone (« {{16a5}} », vetera-novis#689) is not text: dropped, so a word
# broken across Bekker lines stays one word.
_MILESTONE = re.compile(r"\{\{[^{}\n]{1,32}\}\}")


def illegal_breathing(surface: str) -> bool:
    """True if a breathing sits past the opening vowel cluster."""
    vowel_seen = 0
    for ch in unicodedata.normalize('NFD', surface):
        if unicodedata.combining(ch):
            if ch in BREATHINGS and vowel_seen > 2:
                return True
        elif ch.lower() in VOWELS:
            vowel_seen += 1
        elif ch.isalpha() and vowel_seen:
            vowel_seen += 99                # a consonant closes the opening cluster
    return False


_CRASIS_PREFIXES_NFD = tuple(
    unicodedata.normalize("NFD", prefix)
    for prefix in (
        "ἐγᾠ",  # ἐγώ + οἶδα/οἶμαι, without an accent on the fused vowel
        "ἐγᾦ",  # ἐγώ + οἶδα/οἶμαι, with the contracted circumflex
        "μεντἀ",  # μέντοι + ἄν
        "καλοκἀ",  # καλὸς καὶ ἀγαθός fused inside the compound (καλοκἀγαθία)
    )
)


def _is_crasis(surface: str) -> bool:
    normalized = unicodedata.normalize("NFD", surface)
    return normalized.startswith(_CRASIS_PREFIXES_NFD)


def _is_rho_breathing(surface: str) -> bool:
    """True if every breathing past the opening cluster sits on one of a pair of rhos.

    Medial ῤῥ is orthodox (ἐῤῥήθη, πυῤῥῷ); a breathing on a vowel is the
    corruption signature, and so is one on a lone rho (« ἄῤ » for « ἄρʼ »: the
    apostrophe keyed as a breathing).
    """
    vowel_seen = 0
    letters: list[list] = []  # [base letter, breathing past the opening cluster]
    for ch in unicodedata.normalize("NFD", surface):
        if unicodedata.combining(ch):
            if ch in BREATHINGS and vowel_seen > 2 and letters:
                letters[-1][1] = True
        else:
            letters.append([ch.lower(), False])
            if ch.lower() in VOWELS:
                vowel_seen += 1
            elif ch.isalpha() and vowel_seen:
                vowel_seen += 99
    hits = [i for i, (_, breathed) in enumerate(letters) if breathed]
    return bool(hits) and all(
        letters[i][0] == "ρ" and "ρ" in [c for c, _ in letters[max(i - 1, 0):i] + letters[i + 1:i + 2]]
        for i in hits)


def misplaced(surface: str) -> bool:
    """A breathing past the opening cluster that neither crasis nor rho explains."""
    return illegal_breathing(surface) and not _is_crasis(surface) and not _is_rho_breathing(surface)


def screen_text(text: str) -> Counter:
    """{word: count} of the words in ``text`` with a misplaced breathing."""
    return Counter(w for w in _SPLIT.split(_MILESTONE.sub("", text)) if w and misplaced(w))


_GREEK = "\u0386\u0388-\u03ff\u1f00-\u1fff"  # letters, not the Greek stops
_WORD = re.compile(f"[{_GREEK}\u0300-\u036f]+")
# A « ? » (an underdot lost in conversion), a digit or a Latin letter inside a Greek word.
_FOREIGN = re.compile(f"[{_GREEK}](?:\\?(?=[{_GREEK}?])|[0-9A-Za-z])|[0-9A-Za-z](?=[{_GREEK}])")
# Elided forms: no words at all without the apostrophe.
_ELIDABLE = {"δ", "τ", "κατ", "ἐπ", "ὑπ", "ἀπ", "παρ", "μετ", "ἀλλ", "οὐδ", "μηδ", "ἀντ", "ἐφ", "ὑφ",
             "καθ", "μεθ", "ἀφ", "ὥστ", "οὔτ", "μήτ", "δι"}
# Forms that rightly follow a longer word ending in them (« αὐτοῖς τοῖς »).
_ARTICLES = {"τοις", "ταις", "τους", "τας", "των", "της", "τοιν", "ταιν"}


def _plain(word: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", word.lower()) if not unicodedata.combining(c))


def damage(text: str, counts: Counter) -> list[tuple[str, str]]:
    """[(what, excerpt)]: the other marks of a damaged digital Greek text. ``counts``: how often each word
    (``words``) stands in all the Greek being screened."""
    text = _MILESTONE.sub("", text)
    out = []
    found = list(_WORD.finditer(text))

    def note(what: str, start: int, end: int) -> None:
        out.append((what, " ".join(text[max(0, start - 15):end + 15].split())))

    for m in _FOREIGN.finditer(text):
        note("a « ? », digit or Latin letter inside a Greek word", m.start(), m.end())
    for before, word, after in zip([None, *found], found, [*found[1:], None]):
        w = word.group()
        if (w in _ELIDABLE and after and not text[word.end():after.start()].strip()
                and not text[word.end():after.start()].startswith(("ʼ", "᾽", "᾿", "’", "'"))
                and (len(w) > 1 or _plain(after.group())[0] in "αεηιουω")):  # « δ » alone is also a numeral
            note("an elided word without its apostrophe", word.start(), after.end())
        if before and not text[before.end():word.start()].strip():
            whole, tail = _plain(before.group()), _plain(w)
            if (len(tail) >= 4 and len(whole) >= len(tail) + 2 and whole.endswith(tail)
                    and tail not in _ARTICLES and counts[w] == 1):
                note("a word's end printed twice (a line-end fragment)", before.start(), word.end())
    depth = 0
    for i, ch in enumerate(text):
        if ch == "[":
            depth += 1
        elif ch == "]":
            depth -= 1
            if depth < 0:
                note("« ] » with no « [ » (an apparatus lemma)", i, i + 1)
                depth = 0
    return out


def words(text: str) -> list[str]:
    return _WORD.findall(_MILESTONE.sub("", text))


def main(argv: list[str] | None = None) -> int:
    patterns = sys.argv[1:] if argv is None else argv
    if not patterns or patterns[0] in ("-h", "--help"):
        print(__doc__.split("Usage:")[1].strip())
        return 0 if patterns else 2
    paths = [Path(p) for pat in patterns for p in sorted(globmod.glob(pat, recursive=True)) or [pat]]
    flagged = 0
    for path in paths:
        hits = screen_text(path.read_text(encoding="utf-8"))
        for word, n in hits.most_common():
            print(f"  {path}: {n} × {word}")
        flagged += bool(hits)
    print(f"{len(paths)} files screened: {flagged} with a breathing past a word's opening vowels")
    return 1 if flagged else 0


if __name__ == "__main__":
    sys.exit(main())
