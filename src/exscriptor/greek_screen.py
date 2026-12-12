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
    """True if every breathing past the opening cluster sits on a rho.

    Medial ῤῥ is orthodox (ἐῤῥήθη, πυῤῥῷ); a breathing on a vowel is the
    corruption signature, one on rho never is.
    """
    vowel_seen = 0
    base = ""
    hits = 0
    for ch in unicodedata.normalize("NFD", surface):
        if unicodedata.combining(ch):
            if ch in BREATHINGS and vowel_seen > 2:
                if base not in ("ρ", "Ρ"):
                    return False
                hits += 1
        else:
            base = ch
            if ch.lower() in VOWELS:
                vowel_seen += 1
            elif ch.isalpha() and vowel_seen:
                vowel_seen += 99
    return hits > 0


def misplaced(surface: str) -> bool:
    """A breathing past the opening cluster that neither crasis nor rho explains."""
    return illegal_breathing(surface) and not _is_crasis(surface) and not _is_rho_breathing(surface)


def screen_text(text: str) -> Counter:
    """{word: count} of the words in ``text`` with a misplaced breathing."""
    return Counter(w for w in _SPLIT.split(_MILESTONE.sub("", text)) if w and misplaced(w))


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
