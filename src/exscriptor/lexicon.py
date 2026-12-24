#!/usr/bin/env python3
"""A word-form lexicon built from the caller's own adjudicated texts.

Two jobs, both measured on a real early print before this module existed:

* **Out-of-vocabulary screen.** A misread that is not a Latin word
  (``virtuofioris``, ``viterius``, ``voluntaci``) passes every count-based
  check and is usually found only by a translator's ear. Against a lexicon of
  the corpus's own already-adjudicated Latin, it is a lookup. The screen is a
  triage list, never a verdict: proper names and genuine hapaxes are OOV too.
* **Nasal-bar expansion.** A tilde or macron over a vowel stands for an
  omitted ``m`` *or* ``n``; no positional rule decides which (word-final
  "means m" yields ``tamem`` and ``nom``). Generate both candidates per mark
  and let the lexicon decide; on one real print this settled most forms
  outright and left genuine variants (``numquam``/``nunquam``) to an edition
  policy and true garbles (``tõpus``) to the scan.

The lexicon is whatever the caller builds it from -- no word list ships with
the library. Build it from accepted text only, each text once in its latest
state: never from every version of a manifest, where one superseded or
rejected misreading becomes a "word" for good. Exclude the text under
examination from its own lexicon, or its misreads become vocabulary.

Usage:

    ex-lexicon build 'corpus/**/*.json' 'corpus/**/*.la.md' --exclude '*draft*' --out lex.json
    ex-lexicon oov  'assembled/*.la.md' --lexicon lex.json
    ex-lexicon nasal 'assembled/*.la.md' --lexicon lex.json --tsv expansions.tsv
"""
from __future__ import annotations

import fnmatch
import glob as globmod
import itertools
import hashlib
import json
import re
import unicodedata
from collections import Counter
from pathlib import Path

import typer
from typing_extensions import Annotated

from exscriptor.orthography_screen import char_category, manifest_units

WORD_RE = re.compile(r"[^\W\d_]+")
COMMENT_RE = re.compile(r"<!--.*?-->", re.S)
LINK_TARGET_RE = re.compile(r"\|[^\]|]*\]\]")
NASAL_MARKS = {0x0303, 0x0304, 0x0305}  # tilde, macron, overline
VOWELS = "aeiouy"

# A candidate chosen by frequency must beat the runner-up by this factor;
# anything closer is a genuine spelling variant for the edition policy.
DOMINANCE = 20


def tokens(text: str) -> list[str]:
    if "<!--" in text:
        text = COMMENT_RE.sub(" ", text)
    if "|" in text and "]]" in text:
        text = LINK_TARGET_RE.sub("]]", text)
    if not text.isascii():
        text = unicodedata.normalize("NFC", text)
    return [w for w in WORD_RE.findall(text) if w.isascii() or _is_word(w)]


def _is_word(w: str) -> bool:
    """Letters only.

    A superscript footnote sign or a roman-numeral glyph is ``\\w`` but not a
    letter, so ``WORD_RE`` keeps it glued to the word: the lexicon then learns
    ``lege¹``, ``implicata¹``, ``potest⁴`` as vocabulary (477 such entries in one
    corpus lexicon). A form that is not letters is not a word.
    """
    return bool(w) and (w.isascii() and w.isalpha() or all(unicodedata.category(c).startswith("L") for c in w))


def suspect(form: str) -> str | None:
    """Why this form cannot be a Latin word, or None.

    The lexicon is what the out-of-vocabulary screen trusts, so a bad entry is
    worse than a missing one: it silences the screen that would have caught the
    same defect in the next work. Three classes are decidable without a
    dictionary — a non-letter, a single letter, a run longer than any Latin
    word — and those are refused; a plausible-looking entry still has to pass a
    reader (see ``SCREEN_SPREAD``).
    """
    if not form:
        return "empty"
    if len(form) < 2:
        return "single letter"
    bad = sorted({c for c in form if not unicodedata.category(c).startswith("L")})
    if bad:
        return "non-letter (" + " ".join(f"U+{ord(c):04X}" for c in bad) + ")"
    if len(form) > 24:
        return "longer than 24 letters"
    return None


def audit(forms: Counter) -> dict[str, list[tuple[str, int]]]:
    """Every entry that cannot be a Latin word, grouped by why."""
    out: dict[str, list[tuple[str, int]]] = {}
    for form, n in forms.items():
        why = suspect(form)
        if why:
            out.setdefault(why, []).append((form, n))
    return out




def has_mark(token: str) -> bool:
    if token.isascii():
        return False
    return any(char_category(ch) == "abbrev-mark" for ch in token) or \
        any(ord(c) in NASAL_MARKS for c in unicodedata.normalize("NFD", token))


PRINT_FORM = re.compile(r"[jJ]|[qQ][vV]")


def is_print_form(token: str) -> bool:
    """A form the orthography screen fails (j, qv, accents, long s, ligatures,
    marks). Never vocabulary: a shipped text that kept one would teach the
    lexicon to 'correct' toward it."""
    if PRINT_FORM.search(token):
        return True
    if token.isascii():
        return False
    return any(char_category(ch) for ch in token) or has_mark(token)


def read_texts(patterns: list[str], exclude: list[str] | None = None,
               language: str = "la") -> list[tuple[str, str]]:
    """(label, text) for every matching .md/.txt file and every ``language``
    text in matching manifest JSON files."""
    exclude = exclude or []
    out: list[tuple[str, str]] = []
    seen: set[str] = set()
    for pattern in patterns:
        for item in sorted(globmod.glob(pattern, recursive=True)) or [pattern]:
            p = Path(item)
            if not p.is_file() or str(p) in seen:
                continue
            if any(fnmatch.fnmatch(str(p), e) for e in exclude):
                continue
            seen.add(str(p))
            if p.suffix == ".json":
                try:
                    data = json.loads(p.read_text(encoding="utf-8"))
                except (ValueError, UnicodeDecodeError):
                    continue
                out.extend((f"{p}:{label}", text) for label, text in manifest_units(data, language)
                           if label.startswith("text:"))
            elif p.suffix in (".md", ".txt"):
                out.append((str(p), p.read_text(encoding="utf-8")))
    return out


def build(texts: list[str]) -> Counter:
    """Lower-cased form frequencies; texts are de-duplicated (manifest
    versions repeat the same section), print forms are never vocabulary."""
    raw: Counter = Counter()
    for text in dict.fromkeys(texts):
        raw.update(tokens(text))
    forms: Counter = Counter()
    for t, n in raw.items():
        if not is_print_form(t):
            forms[t.lower()] += n
    return forms


# A form is vocabulary for the screen only when this many independent sources
# (see ``build --unit``) attest it. One work's misread is idiosyncratic; once it
# is live, a lexicon that counts it as Latin silences the screen for the same
# misread in every later work. Measured on a 48-work corpus lexicon: of 5,316
# single-source forms one letter from a common form, a sample read as roughly
# half misreads (babeat, dieuntur, etian), and requiring a second source
# surfaced 76 near-miss forms in two Billuart tomes the old lexicon passed
# (aravius for gravius, iudai, gatur).
SCREEN_SPREAD = 2


def spread(texts: list[tuple[str, str]]) -> Counter:
    """How many distinct units attest each form; ``texts`` is (unit, text)."""
    units: dict[str, set[str]] = {}
    for unit, text in texts:
        for t in tokens(text):
            if not is_print_form(t):
                units.setdefault(t.lower(), set()).add(unit)
    return Counter({f: len(u) for f, u in units.items()})


def unit_of(label: str, pattern: str | None) -> str:
    """The independence unit of a source: its file, or the first group of ``pattern``
    in its path (volumes of one series share a reader and its habits)."""
    path = str(Path(label.split(":text:", 1)[0]).resolve())
    m = pattern and re.search(pattern, path)
    return m.group(1) if m else path


def save(forms: Counter, path: Path, sources: int, files: list[str] = (),
         exclude: list[str] = (), spread: Counter | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {"sources": sources, "tokens": sum(forms.values()),
            "files": sorted(files), "exclude": list(exclude), "forms": dict(forms)}
    if spread is not None:
        data["spread"] = dict(spread)
    path.write_text(json.dumps(data, ensure_ascii=False))


def load(path: Path, min_spread: int = 1) -> Counter:
    """Form counts; with ``min_spread`` > 1, only forms that many units attest."""
    data = json.loads(path.read_text(encoding="utf-8"))
    forms = Counter(data["forms"])
    if min_spread <= 1:
        return forms
    if "spread" not in data:
        raise ValueError(f"{path} does not record how many sources attest each form: rebuild it")
    sp = data["spread"]
    return Counter({f: n for f, n in forms.items() if sp.get(f, 0) >= min_spread})


def read_rejects(path: Path) -> set[str]:
    """The forms a reject list names: first column, lower case; blank lines and # comments skipped."""
    out = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        form = line.split("\t", 1)[0].strip().lower()
        if form and not form.startswith("#"):
            out.add(form)
    return out


# Verdicts on unknown words (``lexicon-verdicts.tsv``: form, verdict, correction, note). A rejected
# form stays out of the lexicon and fails preflight; an accepted one is never asked about again.
REJECT_VERDICTS = frozenset({"misread", "seam", "leak"})
ACCEPT_VERDICTS = frozenset({"genuine", "foreign", "orthography", "name"})
# Print confusions a reader writes as a variant spelling, (print, read as). Readers and the
# models that judge their output excuse them as "variant spellings" (lexicon audit pass 3,
# 2026-12-06: agrotare, coaretatur, infinuans, ponitentem, inseribatur).
CONFUSIONS = (("ae", "a"), ("oe", "o"), ("ct", "et"), ("s", "f"), ("f", "s"), ("sc", "se"),
              ("c", "e"), ("e", "c"), ("n", "u"), ("u", "n"), ("m", "rn"), ("rn", "m"),
              ("d", "cl"), ("h", "li"))
CONFUSION_MIN = 50  # the swap must give a form the corpus has this often
# ``^[Editor's note: …]``, numbered ``^[10. Editor's note: …]``, or the tail of a footnote
# ``[Editor's note: …]``: the note quotes the print's misread on purpose and is English.
EDITOR_NOTE_RE = re.compile(r"\^?\[(?:\d+\.\s*)?Editor['’]s note[^\]]*\]")
UNKNOWN_MIN_LEN = 5


def read_verdicts(paths) -> dict[str, tuple[str, str, str]]:
    """form -> (verdict, correction, note). Rows whose verdict is still open (unsure, scan) or
    no verdict at all (a header) are skipped; a later file overrides an earlier one."""
    out: dict[str, tuple[str, str, str]] = {}
    for p in paths:
        for line in Path(p).read_text(encoding="utf-8").splitlines():
            r = line.split("\t")
            form = r[0].strip().lower()
            if not form or form.startswith("#") or len(r) < 2:
                continue
            v = r[1].strip().lower()
            if v in REJECT_VERDICTS | ACCEPT_VERDICTS:
                c, n = (r[2:4] + ["", ""])[:2]
                out[form] = (v, c.strip(), n.strip())
    return out


def fold(form: str) -> str:
    """The form as a paradigm list spells it: no accents, ligatures split, j>i, v>u."""
    s = "".join(c for c in unicodedata.normalize("NFD", form.lower()) if not unicodedata.combining(c))
    return s.replace("æ", "ae").replace("œ", "oe").replace("j", "i").replace("v", "u")


def confusion(form: str, vocab: Counter, min_count: int = CONFUSION_MIN) -> str | None:
    """The frequent word one print confusion turns ``form`` into (``agrotare`` -> ``aegrotare``)."""
    best = (0, "")
    for good, bad in CONFUSIONS:
        i = form.find(bad)
        while i >= 0:
            cand = form[:i] + good + form[i + len(bad):]
            best = max(best, (vocab.get(cand, 0), cand))
            i = form.find(bad, i + 1)
    return best[1] if best[0] >= min_count else None


def needs_scan(form: str, verdict: tuple[str, str, str], vocab: Counter, rejected) -> str | None:
    """Why an accepting verdict does not hold without a reading on the scan, or None."""
    if verdict[0] not in ACCEPT_VERDICTS or "scan" in verdict[2].lower():
        return None
    if form in rejected:
        return "the corpus judged it a misread elsewhere"
    near = confusion(form, vocab)
    return f"{near!r} is a word: a print confusion?" if near else None


def judged(path: Path) -> tuple[set[str], dict[str, str], set[str]]:
    """(accepted, rejected form -> correction, known forms) a lexicon built with --verdicts/--known records."""
    data = json.loads(path.read_text(encoding="utf-8"))
    v = data.get("verdicts") or {}
    known: set[str] = set()
    k = data.get("known") or {}
    if k.get("file") and Path(k["file"]).exists():
        known = {line.strip() for line in Path(k["file"]).read_text(encoding="utf-8").splitlines() if line.strip()}
    return set(v.get("accepted") or ()), dict(v.get("rejected") or {}), known


def unknown(texts: list[str], vocab: Counter, accepted=frozenset(), known=frozenset(),
            min_len: int = UNKNOWN_MIN_LEN) -> Counter:
    """Forms no verdict, no source pair and no paradigm vouches for. Editor's notes are English and skipped."""
    raw: Counter = Counter()
    for text in texts:
        cleaned = EDITOR_NOTE_RE.sub(" ", text) if "[" in text else text
        raw.update(tokens(cleaned))
    out: Counter = Counter()
    for t, n in raw.items():
        low = t.lower()
        if len(low) < min_len or has_mark(t) or vocab.get(low) or low in accepted or fold(low) in known:
            continue
        out[low] += n
    return out


TWO_WORDS = re.compile(r"ut pote|dum taxat|legis lat\w+|de cet|ne cesse|ma la|de beat")  # both right; French, Italian, a title


def cut_words(text: str, vocab: Counter, min_count: int = 30) -> list[tuple[str, str]]:
    """Words a line end or a lost letter's gap cut in two (« intellige bant », « for- mam »): the two pieces
    joined are a frequent word, and at least one piece is hardly ever a word itself (not « dependenti a »).
    Returns (pieces, joined). The whole library on 2026-12-25: some 230 in 60 works, about 19 of 20 real."""
    text = re.sub(r"\|[^\]|\[]*\]\]", "]]", EDITOR_NOTE_RE.sub(" ", text) if "[" in text else text)
    out = []
    for m in re.finditer(r"(?<![^\W\d_])([^\W\d_]+)(-? |-\n\n)(?=([^\W\d_]+))", text):
        a, b = m[1].lower(), m[3].lower()
        n = vocab.get(a + b, 0)
        if m[3][0].islower() and n >= min_count and not TWO_WORDS.fullmatch(f"{a} {b}") \
                and b not in ("a", "e") and min(vocab.get(a, 0), vocab.get(b, 0)) < min(60, n / 30):
            out.append((m[1] + m[2].replace("\n\n", " ¶ ") + m[3], a + b))
    return out


def contamination(path: Path, work_dir: Path) -> str | None:
    """Why this lexicon cannot screen ``work_dir``'s text, or None.

    A lexicon built from the work under examination has learned its misreads
    as vocabulary, and the screen then passes them silently."""
    data = json.loads(path.read_text(encoding="utf-8"))
    if "files" not in data:
        return f"{path} does not record its sources (built by an older exscriptor): rebuild it"
    root = work_dir.resolve()
    inside = [f for f in data["files"] if Path(f).is_relative_to(root)]
    if inside:
        return (f"{path} was built from {len(inside)} file(s) of {work_dir} (e.g. {inside[0]}): "
                f"rebuild it with --exclude '{work_dir}/*'")
    return None


def default_work_dir(screened: str) -> Path:
    """works/<w>/assembled/x.md and works/<w>/manifests/x.json -> works/<w>."""
    return Path(screened).resolve().parent.parent


def oov(texts: list[str], lexicon: Counter, min_len: int = 4,
        min_count: int = 1) -> Counter:
    """Forms not in the lexicon (counted at least ``min_count`` times there).
    Tokens carrying an abbreviation mark are left to the orthography screen."""
    raw: Counter = Counter()
    for text in texts:
        raw.update(tokens(text))
    out: Counter = Counter()
    for t, n in raw.items():
        low = t.lower()
        if len(low) < min_len or has_mark(t):
            continue
        if lexicon.get(low, 0) < min_count:
            out[low] += n
    return out


NEAR_MIN_LEN, NEAR_NEIGHBOR = 5, 200
LETTERS = "abcdefghijklmnopqrstuvwxyz"
_LETTERS_SET = frozenset(LETTERS)


def near_misses(found: Counter, lex: Counter) -> list[tuple[str, str]]:
    """OOV forms seen once that are one edit from a form the corpus has often: likely
    misreadings (Hurtado 1624: neguit/nequit, secudum/secundum, vocesq/voces). Most
    of the batch's hapaxes are names and rare forms; these are mostly misreads."""
    candidates = [w for w, n in sorted(found.items()) if n <= 1 and len(w) >= NEAR_MIN_LEN]
    if not candidates:
        return []
    high = {k: v for k, v in lex.items() if v >= NEAR_NEIGHBOR}
    if not high:
        return []
    # Exact symmetric-delete / 1-wildcard index over frequent corpus words:
    # covers all insertions into w (ins_idx) and substitutions at position i (sub_idx)
    # in O(|high|*L + |OOV|*L) instead of O(|OOV|*52*L), with identical max tie-breaking.
    ins_idx: dict[str, tuple[int, str]] = {}
    sub_idx: dict[tuple[int, str], tuple[int, str]] = {}
    for h, cnt in high.items():
        pair = (cnt, h)
        for i, ch in enumerate(h):
            if ch not in _LETTERS_SET:
                continue
            d = h[:i] + h[i + 1:]
            prev = ins_idx.get(d)
            if prev is None or pair > prev:
                ins_idx[d] = pair
            sk = (i, d)
            sprev = sub_idx.get(sk)
            if sprev is None or pair > sprev:
                sub_idx[sk] = pair
    out = []
    for w in candidates:
        best = ins_idx.get(w) or (0, "")
        lw = len(w)
        for i in range(lw):
            d = w[:i] + w[i + 1:]
            cnt = high.get(d, 0)
            if cnt and (cnt, d) > best:
                best = (cnt, d)
            sub_hit = sub_idx.get((i, d))
            if sub_hit is not None and sub_hit > best:
                best = sub_hit
        for i in range(lw - 1):
            t = w[:i] + w[i + 1] + w[i] + w[i + 2:]
            cnt = high.get(t, 0)
            if cnt and (cnt, t) > best:
                best = (cnt, t)
        if best[0] >= NEAR_NEIGHBOR:
            out.append((w, best[1]))
    return out


def nasal_candidates(token: str) -> list[str] | None:
    """Every m/n reading of a token whose only marks are nasal bars over
    vowels; None if it carries any other mark."""
    slots: list[list[str]] = []
    for ch in unicodedata.normalize("NFC", token):
        base, *marks = unicodedata.normalize("NFD", ch)
        codes = {ord(m) for m in marks}
        if codes & NASAL_MARKS:
            if base.lower() not in VOWELS or codes - NASAL_MARKS:
                return None
            slots.append([base + "m", base + "n"])
        elif char_category(ch) == "abbrev-mark":
            return None
        else:
            slots.append([ch])
    if all(len(s) == 1 for s in slots):
        return None
    return ["".join(c) for c in itertools.product(*slots)]


def expand_nasal(token: str, lexicon: Counter, prefer: Counter | None = None) -> dict:
    """Decide a nasal-bar token by the lexicon.

    status: ``unique`` (one candidate is a known form), ``frequency`` (one
    dominates by DOMINANCE×), ``prefer`` (a variant tie broken by the
    ``prefer`` counts -- e.g. the edition's own spelled-out habit),
    ``variant`` (undecided genuine alternatives), ``none`` (no candidate is a
    known form: send to the scan), ``other-marks`` (not a nasal-only token).
    """
    cands = nasal_candidates(token)
    if cands is None:
        return {"token": token, "status": "other-marks", "choice": None, "candidates": {}}
    counts = {c: lexicon.get(c.lower(), 0) for c in cands}
    known = sorted((c for c in cands if counts[c]), key=lambda c: -counts[c])
    status, choice = "none", None
    if len(known) == 1:
        status, choice = "unique", known[0]
    elif len(known) > 1:
        top, second = known[0], known[1]
        if counts[top] >= DOMINANCE * counts[second]:
            status, choice = "frequency", top
        elif prefer and prefer.get(top.lower(), 0) != prefer.get(second.lower(), 0):
            choice = max(known[:2], key=lambda c: prefer.get(c.lower(), 0))
            status = "prefer"
        else:
            status = "variant"
    return {"token": token, "status": status, "choice": choice,
            "candidates": {c: counts[c] for c in cands}}


app = typer.Typer(help="Corpus lexicon: build it, screen out-of-vocabulary forms, expand nasal bars.")


@app.command("build")
def build_cmd(
    sources: Annotated[list[str], typer.Argument(help="Globs of .md/.txt files and manifest .json files")],
    out: Annotated[Path, typer.Option(help="Lexicon JSON to write")],
    exclude: Annotated[list[str], typer.Option(help="fnmatch pattern to skip (repeatable)")] = None,
    language: Annotated[str, typer.Option(help="Manifest text language")] = "la",
    unit: Annotated[str | None, typer.Option(
        help="Regex whose first group names a source's independence unit in its path "
             "(e.g. the series a volume belongs to); default: each file is its own")] = None,
    accept_unreviewed: Annotated[bool, typer.Option(
        help="Write the lexicon even though some forms are not letters (never for a screened work)")] = False,
    reject: Annotated[Path | None, typer.Option(
        help="TSV whose first column lists forms judged misreads: they never enter the lexicon, "
             "even while the live text still has them")] = None,

    verdicts: Annotated[list[str], typer.Option(
        help="Globs of lexicon-verdicts.tsv files (form, verdict, correction, note): rejected forms "
             "leave the lexicon; accepted ones are never asked about again (repeatable)")] = None,
    known: Annotated[Path | None, typer.Option(
        help="A word list of forms a morphology generates (one per line, folded: no accents, "
             "ae/oe split, j>i, v>u): unknown-word screening skips them")] = None,
):
    """Build a form-frequency lexicon from adjudicated texts.

    The lexicon records, per form, how many independent units attest it. The
    misreadings screen counts a form as Latin only when ``SCREEN_SPREAD`` units
    do: a misread that reached one live work cannot silence the screen for the
    next one, and no person has to vouch for each new form by hand.
    """
    texts = read_texts(sources, exclude, language)
    forms = build([t for _, t in texts])
    files = {str(Path(label.split(":text:", 1)[0]).resolve()) for label, _ in texts}
    sp = spread([(unit_of(label, unit), t) for label, t in texts])
    # A form judged a misread stays out while its live fix is pending: two works that share a
    # reader share its misreads (digit for dicit in two series), so spread alone does not
    # keep it from screening as a word (lexicon audit, 2026-12-04).
    rejected = read_rejects(reject) if reject else set()
    vfiles = sorted({f for g in verdicts or [] for f in globmod.glob(g, recursive=True)})
    judged_forms = read_verdicts(vfiles)
    rejected |= {f for f, v in judged_forms.items() if v[0] in REJECT_VERDICTS}
    for f in rejected & set(forms):
        del forms[f]
        sp.pop(f, None)

    refused = {why: rows for why, rows in audit(forms).items() if why.startswith("non-letter")}
    if refused:
        print(f"{sum(len(v) for v in refused.values())} form(s) carry a character that is not a letter:")
        for why, rows in sorted(refused.items(), key=lambda kv: -len(kv[1])):
            print(f"  {len(rows):5d} {why}: {', '.join(f for f, _ in rows[:6])}")
        print("refused: fix the source text or exclude it; a lexicon entry that is not a word "
              "screens as vocabulary forever")
        if not accept_unreviewed:
            raise typer.Exit(2)

    save(forms, out, len(texts), files, exclude or [], sp)
    if vfiles or known:
        data = json.loads(out.read_text(encoding="utf-8"))
        if vfiles:
            vocab = Counter({f: n for f, n in forms.items() if sp.get(f, 0) >= SCREEN_SPREAD})
            rej = {f: v[1] for f, v in judged_forms.items() if v[0] in REJECT_VERDICTS}
            acc = {f for f, v in judged_forms.items() if v[0] in ACCEPT_VERDICTS}
            doubtful = {f for f in acc if needs_scan(f, judged_forms[f], vocab, rej)}
            data["verdicts"] = {"files": [str(Path(f).resolve()) for f in vfiles],
                                "accepted": sorted(acc - doubtful), "rejected": rej}
            print(f"verdicts: {len(acc) - len(doubtful)} accepted, {len(rej)} rejected; {len(doubtful)} accepted "
                  "form(s) left unjudged: a print confusion turns each into a word and no scan reading is noted")
        if known:
            data["known"] = {"file": str(known.resolve()), "sha256": hashlib.sha256(known.read_bytes()).hexdigest(),
                             "forms": sum(1 for line in known.read_text(encoding="utf-8").splitlines() if line.strip())}
        out.write_text(json.dumps(data, ensure_ascii=False))
    if reject:
        data = json.loads(out.read_text(encoding="utf-8"))
        data["rejected"] = {"file": str(reject.resolve()), "forms": len(rejected),
                            "sha256": hashlib.sha256(reject.read_bytes()).hexdigest()}
        out.write_text(json.dumps(data, ensure_ascii=False))
        print(f"rejected {len(rejected)} form(s) judged misreads ({reject})")
    units = len({unit_of(label, unit) for label, _ in texts})
    screen = sum(1 for f in forms if sp[f] >= SCREEN_SPREAD)
    print(f"{len(texts)} texts in {units} units -> {len(forms)} forms ({screen} attested by "
          f"{SCREEN_SPREAD}+ units, the screen's vocabulary), {sum(forms.values())} tokens -> {out}")


@app.command("audit")
def audit_cmd(
    lexicon: Annotated[Path, typer.Argument(help="Lexicon JSON to audit")],
    top: Annotated[int, typer.Option(help="Examples per class")] = 12,
):
    """List every lexicon entry that cannot be a Latin word.

    The corpus lexicon predates the checks that now guard it, so it carries
    entries no reader ever saw: superscript footnote signs fused to words are
    477 of them in one build.
    """
    forms = load(lexicon)
    found = audit(forms)
    if not found:
        print(f"{len(forms)} entries, none suspect")
        return
    total = sum(len(v) for v in found.values())
    print(f"{total} suspect of {len(forms)} entries ({sum(n for v in found.values() for _, n in v)} tokens)")
    for why, rows in sorted(found.items(), key=lambda kv: -len(kv[1])):
        print(f"{len(rows):6d}  {why}")
        for f, n in sorted(rows, key=lambda r: -r[1])[:top]:
            print(f"        {f!r} x{n}")
    raise typer.Exit(1)



@app.command("oov")
def oov_cmd(
    sources: Annotated[list[str], typer.Argument(help="Texts to screen")],
    lexicon: Annotated[Path, typer.Option(help="Lexicon JSON")],
    min_len: Annotated[int, typer.Option(help="Ignore shorter forms")] = 4,
    min_count: Annotated[int, typer.Option(help="Lexicon count below which a form counts as unknown")] = 1,
    top: Annotated[int, typer.Option(help="Forms to print")] = 60,
    report: Annotated[Path | None, typer.Option(help="Write every OOV form (TSV: form, count)")] = None,
    language: Annotated[str, typer.Option] = "la",
    work_dir: Annotated[Path | None, typer.Option(
        help="The work under examination (default: the first source's grandparent dir)")] = None,
):
    """List forms the screen does not know: absent from the lexicon, or attested by
    fewer than ``SCREEN_SPREAD`` units (a triage list, not a verdict)."""
    texts = [t for _, t in read_texts(sources, None, language)]
    why = contamination(lexicon, work_dir or default_work_dir(sources[0]))
    if why:
        print(f"refused: {why}")
        raise typer.Exit(1)
    lex = load(lexicon, SCREEN_SPREAD)
    found = oov(texts, lex, min_len, min_count)
    total = sum(len([w for w in tokens(t) if len(w) >= min_len]) for t in texts)
    print(f"{len(found)} OOV forms, {sum(found.values())} of {total} tokens (len>={min_len})")
    for form, n in found.most_common(top):
        print(f"  {n:5d}  {form}")
    if report:
        report.write_text("".join(f"{f}\t{n}\n" for f, n in found.most_common()), encoding="utf-8")


@app.command("unknown")
def unknown_cmd(
    sources: Annotated[list[str], typer.Argument(help="Texts to screen (assembled .md or manifests)")],
    lexicon: Annotated[Path, typer.Option(help="Lexicon JSON, built with --verdicts and --known")],
    out: Annotated[Path, typer.Option(help="TSV to judge: form, count, hint, context")],
    language: Annotated[str, typer.Option] = "la",
    work_dir: Annotated[Path | None, typer.Option(
        help="The work under examination (default: the first source's grandparent dir)")] = None,
):
    """Write the unknown words preflight will ask verdicts for: the judging list.

    Each form gets one verdict in the work's ``lexicon-verdicts.tsv`` (form, verdict, correction,
    note), judged from its context by the brief in exscriptor's ``skills/reference/unknown-words.md``."""
    wd = work_dir or default_work_dir(sources[0])
    why = contamination(lexicon, wd)
    if why:
        print(f"refused: {why}")
        raise typer.Exit(1)
    vocab = load(lexicon, SCREEN_SPREAD)
    accepted, rejected, known = judged(lexicon)
    own = read_verdicts([wd / "lexicon-verdicts.tsv"]) if (wd / "lexicon-verdicts.tsv").exists() else {}
    texts = [t for _, t in read_texts(sources, None, language)]
    found = unknown(texts, vocab, accepted, known)
    rows = []
    for form, n in sorted(found.items()):
        v = own.get(form)
        if v and v[0] in ACCEPT_VERDICTS and not needs_scan(form, v, vocab, rejected):
            continue
        hint = (f"judged {rejected[form] and 'a misread of ' + repr(rejected[form]) or 'a misread'} elsewhere"
                if form in rejected else (f"{c!r} is a word" if (c := confusion(form, vocab)) else ""))
        ctx = ""
        for t in texts:
            m = re.search(rf"(?i)(?<![^\W\d_]){re.escape(form)}(?![^\W\d_])", EDITOR_NOTE_RE.sub(" ", t))
            if m:
                ctx = " ".join(EDITOR_NOTE_RE.sub(" ", t)[max(0, m.start() - 100):m.end() + 100].split())
                break
        rows.append(f"{form}\t{n}\t{hint}\t{ctx}\n")
    out.write_text("form\tcount\thint\tcontext\n" + "".join(rows), encoding="utf-8")
    print(f"{len(rows)} unknown form(s) to judge -> {out}")


@app.command("nasal")
def nasal_cmd(
    sources: Annotated[list[str], typer.Argument(help="Texts carrying nasal-bar tokens")],
    lexicon: Annotated[Path, typer.Option(help="Lexicon JSON")],
    tsv: Annotated[Path | None, typer.Option(help="Write token, count, status, choice, candidates")] = None,
    language: Annotated[str, typer.Option] = "la",
):
    """Propose an expansion for every nasal-bar token, decided by the lexicon."""
    texts = [t for _, t in read_texts(sources, None, language)]
    lex = load(lexicon)
    marked = Counter(t for text in texts for t in tokens(text) if has_mark(t))
    # The edition's own spelled-out habit breaks variant ties.
    own = build(texts)
    rows = [(expand_nasal(tok, lex, own), n) for tok, n in marked.items()]
    by_status: Counter = Counter()
    for r, n in rows:
        by_status[r["status"]] += n
    print("tokens by status: " + ", ".join(f"{k}={v}" for k, v in by_status.most_common()))
    if tsv:
        lines = ["token\tcount\tstatus\tchoice\tcandidates"]
        for r, n in sorted(rows, key=lambda x: (x[0]["status"], -x[1])):
            cands = " ".join(f"{c}:{k}" for c, k in r["candidates"].items())
            lines.append(f"{r['token']}\t{n}\t{r['status']}\t{r['choice'] or ''}\t{cands}")
        tsv.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"wrote {tsv}")


if __name__ == "__main__":
    app()
