#!/usr/bin/env python3
"""Apply word corrections, written in the edition's spelling, to the diplomatic pages.

    python3 -m exscriptor.fix_words <work-dir> <fixes.tsv> [--apply]

A row is ``page<TAB>old<TAB>new<TAB>reason`` (``page`` as ``pg-NNN``), ``old`` and
``new`` as the edition reads (no long s, ae, et): quote them from ``edition/`` or
an assembled section. ``old`` is found in the diplomatic page under the folding
expand applies, and only the change itself is carried back to the print's form:
the rest of the span keeps its ſ, æ and accents, and an s the fix adds inside a
word is set as ſ. A row whose ``old`` does not occur exactly once on its page is
refused, never guessed: quote more context. A reason starting ``every:`` replaces
every occurrence on the page (a form that is never Latin, like ``effe``). Dry run
unless ``--apply``; applied rows are appended to ``<work-dir>/word-fixes-applied.tsv``.

Every row is a reading the editor settled on the page image; the reason says
what the print has. Rebuild forward afterwards (expand, assemble).
"""
import difflib
import sys
import unicodedata
from pathlib import Path

FOLD = {"ſ": "s", "æ": "ae", "Æ": "Ae", "œ": "oe", "Œ": "Oe", "&": "et", "j": "i", "J": "I"}


def fold(text: str) -> tuple[str, list[int]]:
    """The edition-like string and, per folded char, its index in ``text``."""
    out, idx = [], []
    for i, ch in enumerate(text):
        rep = FOLD.get(ch)
        if rep is None:
            base = "".join(c for c in unicodedata.normalize("NFD", ch) if not unicodedata.combining(c))
            rep = base
        for c in rep:
            out.append(c)
            idx.append(i)
    return "".join(out), idx


def long_s(new: str, word_after: str) -> str:
    """An inserted s inside a word is ſ; at a word's end it stays s."""
    return "ſ" if new == "s" and word_after[:1].isalpha() else new


def apply_one(text: str, old: str, new: str, every: bool = False) -> str:
    f, idx = fold(text)
    def edge(i: int) -> bool:  # a word boundary, unless old itself starts/ends mid-word
        return i < 0 or i >= len(f) or not f[i].isalpha()
    hits = [i for i in range(len(f)) if f.startswith(old, i)
            and (not old[0].isalpha() or edge(i - 1)) and (not old[-1].isalpha() or edge(i + len(old)))]
    if not every and len(hits) != 1:
        raise ValueError(f"{old!r} occurs {len(hits)} times")
    if not hits:
        raise ValueError(f"{old!r} occurs 0 times")
    for a in reversed(hits):  # from the end, so earlier offsets stay valid
        text = _apply_at(text, idx, a, old, new)
    return text


def _apply_at(text: str, idx: list[int], a: int, old: str, new: str) -> str:
    b = a + len(old)
    o0, o1 = idx[a], idx[b - 1] + 1
    span = text[o0:o1]
    fs, sidx = fold(span)
    if fs != old:
        raise ValueError(f"{old!r} straddles a folded character ({span!r})")
    out, last = [], 0
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, fs, new, autojunk=False).get_opcodes():
        if tag == "equal":
            continue
        s1 = sidx[i1] if i1 < len(sidx) else len(span)
        s2 = sidx[i2 - 1] + 1 if i2 > i1 else s1
        if i2 > i1 and (sidx[i1] in sidx[:i1] or (i2 < len(sidx) and sidx[i2] == sidx[i2 - 1])):
            raise ValueError(f"the change to {old!r} splits a folded character ({span!r})")
        out.append(span[last:s1])
        rep = new[j1:j2]
        out.append("".join(long_s(c, new[j1 + k + 1:]) for k, c in enumerate(rep)))
        last = s2
    out.append(span[last:])
    return text[:o0] + "".join(out) + text[o1:]


def main(argv: list[str] | None = None) -> int:
    import sys
    args = sys.argv[1:] if argv is None else argv
    paths = [a for a in args if not a.startswith("--")]
    if len(paths) != 2:
        print(__doc__)
        return 2
    work, fixes = Path(paths[0]), Path(paths[1])
    do = "--apply" in args
    rows = [l.split("\t") for l in fixes.read_text(encoding="utf-8").splitlines() if l.strip() and not l.startswith("#")]
    bad, done = 0, []
    for r in rows:
        page, old, new, reason = (r + [""] * 4)[:4]
        p = work / "diplomatic" / f"{page}.md"
        try:
            t2 = apply_one(p.read_text(encoding="utf-8"), old, new, every=reason.startswith("every:"))
        except (ValueError, OSError) as e:
            print(f"REFUSED {page}: {e}")
            bad += 1
            continue
        if do:
            p.write_text(t2, encoding="utf-8")
            done.append("\t".join((page, old, new, reason)))
        print(f"ok {page}: {old!r} -> {new!r}")
    if do and done:
        with (work / "word-fixes-applied.tsv").open("a", encoding="utf-8") as fh:
            fh.write("\n".join(done) + "\n")
    print(f"{len(rows) - bad} ok, {bad} refused{'' if do else ' (dry run)'}")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
