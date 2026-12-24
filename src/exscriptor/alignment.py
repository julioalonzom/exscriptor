#!/usr/bin/env python3
"""Paragraph alignment of a source text and its translation, made checkable.

Equal paragraph counts are necessary and prove nothing: an omitted block and
a duplicated one cancel, and a sustained one-block offset keeps every count
equal while every pair after it is wrong. Only reading the pairs settles it.
This module decides WHICH pairs must be read, records that they were, and
refuses a manifest whose text changed after the reading.

``screen`` flags, per section with both languages:

* ``ratio``  -- target/source length outside 0.5-2.0 (omission, merge, split),
  or, for a source block of 150 characters or more, under 0.65 of the batch's own
  median (a half-translated block is often still above 0.5);
* ``final``  -- the last pair of every section (an offset shows at the end);
* ``sample`` -- a seeded random sample of internal pairs (``--rate``, at
  least one per section), so a sustained offset with ordinary ratios is
  still caught;
* ``citation`` -- a numeral cited in one text (after an abbreviation's
  period: « q. 16 », « Matth. 25 », « dist. XIX ») that the other text lacks,
  Roman and Arabic compared as numbers. The flag carries ``lost`` and
  ``added``. Measured on 22,817 published pairs (2026-12-05): 725 flagged (3.2%),
  among them dropped notes, « Sess. 14 » translated « sess. XI », and Latin
  misreadings the translator silently corrected (« Matth. II » for 11).
  A numeral that is not after an abbreviation (« canone 11 », « anno 417 ») counts when it is exchanged
  for another. Measured on 81,020 published pairs (2026-12-23): 150 exchanges, 72 of them unseen until
  then; of 26 read, 14 were a wrong number in one of the two languages, 7 the pages of another edition,
  5 another difference of the texts;

and writes a report with each section's source and target sha256. A section
whose block counts differ is an error that no disposition can clear.

The reader gives every flag a disposition: a JSON file
``{"<section>#<block>@<hash>": {"verdict": "aligned" | "outlier-ok" | "mismatch", "note": "..."}}``,
keyed exactly as ``show`` prints each pair (the hash binds the reading to the
pair's text),
merged with ``dispose``. The note says what was compared in THAT pair (its
numeral, argument, example, citation); ``dispose`` and ``check`` refuse a note
shorter than six words or repeated on another pair, the mark of a reading
that was not done.
A pair the reader judges wrong is ``mismatch``: ``check`` names it and fails
until the text is fixed. After any edit re-run ``screen``: a pair whose words
did not change (links, spelling map, punctuation, capitals, spacing, quote
marks, markup) keeps its reading; a changed word or numeral is read again. ``check`` passes only when every section is present with matching
hashes, counts agree, and every flag has a disposition.

For a translate-only job (the source is live, the manifest carries only the
translation) pass the live snapshot with ``--source``.

Usage:

    python3 -m exscriptor.alignment screen manifest.json --target en --report align.json
    python3 -m exscriptor.alignment show manifest.json --report align.json [--section KEY …]   # flagged pairs, to read
    python3 -m exscriptor.alignment dispose manifest.json --report align.json --dispositions read.json
    python3 -m exscriptor.alignment check manifest.json --report align.json
    python3 -m exscriptor.alignment rekey old.json new.json --report align.json --out carried.json
"""
from __future__ import annotations

import base64
import hashlib
import json
import random
import re
import statistics
import unicodedata
import zlib
from collections import Counter
from pathlib import Path

import typer
from typing_extensions import Annotated

from exscriptor import gloss, house
from exscriptor.ledger import for_batch, manifest_texts, per_work

LOW, HIGH = 0.5, 2.0
LONG, SHORT = 150, 0.65  # a long block is short under SHORT × the batch's median ratio

# A numeral: Arabic, Roman capitals (a lone I, V or X only before « . » or « , »,
# so the English pronoun is not one), or Roman minuscules with an i, v or x in
# them (« l. », « c. », « ll. cc. » are liber, caput and their plurals); a lone
# i, v or x not run on into a word (the « if » and « is » of « e. g. if »).
_N = r"(?:\d+|[IVXLCDM]{2,}|[IVX](?=[.,])|(?=[lc]*[ivx])[ivxlc]{2,}|[ivx](?![a-z]))"
# Cited numerals: right after an abbreviation's period, with their list
# (« c. 3, 4 », « nn. 27–28 ») and a « sqq. ».
_SQQ = r"(?:s|ss|sq|sqq|f|ff)?(?!\w)"  # « 77s », « 247ff »
_CITE = re.compile(r"(?<=[A-Za-z]\.)\s*(%s(?:\s*[,–-]\s*%s)*)%s" % (_N, _N, _SQQ))
_ANY = re.compile(r"(?<!\w)(%s)%s" % (_N, _SQQ))
_ROMAN = dict(I=1, V=5, X=10, L=50, C=100, D=500, M=1000)


def _value(numeral: str) -> int:
    if numeral.isdigit():
        return int(numeral)
    r = [_ROMAN[c] for c in numeral.upper()]
    return sum(-v if v < w else v for v, w in zip(r, r[1:] + [0]))


def _plain(text: str) -> str:
    """Link targets and note serials (« ^[285. ») are labels, not citations."""
    return re.sub(r"\^\[\d+\.\s*", "^[", link_display(text))


def cited(text: str) -> Counter:
    return Counter(_value(n) for m in _CITE.finditer(_plain(text))
                   for n in re.findall(_N, m.group(1)))


def numerals(text: str) -> Counter:
    return Counter(_value(n) for n in _ANY.findall(_plain(text)))


# A numeral wherever it stands, and nothing else: « illi », « CIVILI » and « vi » are words, « c. » and « l. » are
# caput and liber. Roman capitals, or minuscules after an abbreviation's period, closed by a mark or a space.
_ALONE = re.compile(r"(?<!\w)(\d+|[IVXLCDM]{2,}|[VX](?=[.,:;)\]])|(?<=\. )(?![cl]\b)[ivxlc]+(?=[.,:;)\] ]))%s" % _SQQ)


def standing(text: str) -> set[int]:
    """Every numeral of the text above four, cited or not (« canone 11 », « anno 417 », « 33. 39. 40. »); the small
    ones number lists and arguments, which a translation may word (« secundo », « fourth »)."""
    from exscriptor.scripture import roman_value  # scripture imports this module
    return {v for m in _ALONE.finditer(_plain(text))
            if m[1].isdigit() or roman_value(m[1]) or re.fullmatch(r"[CDM]+L?X*(?:I[XV]|V?I*)", m[1])
            if (v := _value(m[1])) > 4}


def citation_gaps(source: str, target: str) -> tuple[list[int], list[int]]:
    """Numerals cited in the source and absent from the target, and the reverse; and any numeral exchanged for
    another: one the target has nowhere, where the target has one that the source has nowhere."""
    lost, added = cited(source) - numerals(target), cited(target) - numerals(source)
    a, b = standing(source), standing(target)
    if a - b and b - a:
        lost |= Counter(a - b)
        added |= Counter(b - a)
    return sorted(lost.elements()), sorted(added.elements())


VERDICTS = {"aligned", "outlier-ok", "mismatch"}  # « mismatch » records a defect: check fails on it


def note_spans(text: str) -> list[tuple[int, int]]:
    """Where each inline note ``^[…]`` starts and ends (end exclusive), by the
    reader's rule: brackets balance, a backslash escapes the next character,
    and an unclosed or empty note is literal text."""
    spans, i, n = [], 0, len(text)
    while True:
        i = text.find("^[", i)
        if i == -1:
            break
        depth, end = 1, i + 2
        while end < n and depth:
            c = text[end]
            if c == "\\":
                end += 2
                continue
            if c == "[":
                depth += 1
            elif c == "]":
                depth -= 1
            end += 1
        if depth:
            i += 2
            continue
        if text[i + 2:end - 1].strip():
            spans.append((i, end))
        i = end
    return spans


QUOTE_MARKS = re.compile(r"\s*[«»“”\"]\s*")


def apart(content: str) -> tuple[list[str], list[str]]:
    """Each block's words without its inline notes (links shown as printed; the spacing of
    a note's anchor is the note's), and every note's words, quotation marks aside."""
    words, notes = [], []
    for block in blocks(content):
        at, kept = 0, []
        for start, end in note_spans(block):
            kept.append(block[at:start])
            notes.append(" ".join(QUOTE_MARKS.sub(" ", link_display(block[start + 2:end - 1])).split()))
            at = end
        kept.append(block[at:])
        words.append(re.sub(r"\s+", "", link_display("".join(kept))))
    return words, notes


def blocks(content: str) -> list[str]:
    """Paragraphs as the parallel reader pairs them. The reader moves each
    inline note out before numbering, so a blank line inside ``^[…]`` (a
    note of several paragraphs) does not end a block."""
    text = content.strip()
    spans = note_spans(text)
    out, start = [], 0
    for m in re.finditer(r"\n\s*\n+", text):
        if any(s <= m.start() < e for s, e in spans):
            continue
        out.append(text[start:m.start()])
        start = m.end()
    out.append(text[start:])
    # nor is a « [^1]: … » definition a paragraph: the reader lifts it out with the notes (a translator's own
    # notes, Bernard's De gratia with Watkin Williams's English, 2026-12-14); its indented paragraphs go with it
    if "[^" in text:
        kept, in_note = [], False
        for b in out:
            in_note = bool(_NOTE_DEFINITION.match(b.strip())) or (in_note and b[:1] in " \t")
            if not in_note:
                kept.append(b)
        out = kept
    return [b.strip() for b in out if b.strip()]


_NOTE_DEFINITION = re.compile(r"\[\^[^\]\n]+\]:")


def links(text: str) -> list[tuple[int, int, int, int]]:
    """Each link of the text as (start, display start, display end, end), as `link_display` reads them."""
    out, cursor = [], 0
    while True:
        opening = text.find("[[", cursor)
        closing = text.find("]]", opening + 2) if opening >= 0 else -1
        if opening < 0 or closing < 0:
            return out
        inner = text[opening + 2:closing]
        if "[[" in inner or "]" in inner.rpartition("|")[2]:  # a link's own bracket is in its display
            cursor = opening + 2
            continue
        out.append((opening, opening + 2, opening + 2 + len(inner.split("|", 1)[0]), closing + 2))
        cursor = closing + 2


def link_display(text: str) -> str:
    """The text as the reader shows it: a citation's target (« [[Rom. 5,
    12|epistula-ad-romanos:5:12]] ») is apparatus, not words. A printed
    bracket around a citation stays in the display. A « [[ » with another
    before its « ]] » opens no link, as on the platform: a note that opens on
    a printed bracket (« ^[[haec autem... entis], 1605 add.] ») is text, and
    the link after it is still a link. So is one whose last « ] » has no « | » after it
    (a link's bracket is in its display, « [[[Rom. 4]|...]] »): « ^[[Note by Scotus, n.17] This avails... category.]] » is a note,
    whether or not a link stands inside it."""
    out, cursor = [], 0
    for start, shown, shown_end, end in links(text):
        out += [text[cursor:start], text[shown:shown_end]]
        cursor = end
    return "".join(out) + text[cursor:]


NOTE_NUMBER = re.compile(r"\^\[\d+\.\s")


def unnumbered(text: str) -> str:
    """The text without its footnote numbers. They are positional across a whole work, so one note
    added renumbers every later one, and parity has its own gate: no reading is bound to them."""
    return NOTE_NUMBER.sub("^[", text)


def sha(text: str, *, numbered: bool = False) -> str:
    """``numbered``: as recorded before footnote numbers were left out."""
    joined = "\n\n".join(link_display(block) for block in blocks(text))
    return hashlib.sha256((joined if numbered else unnumbered(joined)).encode("utf-8")).hexdigest()


def _reads(recorded: str, text: str) -> bool:
    return recorded in (sha(text), sha(text, numbered=True))


def pairs_by_section(manifest: dict, source: str, target: str,
                     sources: list[dict] = ()) -> dict[str, tuple[str, str]]:
    """{section key: (source text, target text)} for sections with a target
    text; the source comes from the manifest, else from the snapshots."""
    src, tgt = {}, {}
    for doc in [manifest, *sources]:
        for key, lang, content in manifest_texts(doc):
            if lang == source and key not in src:
                src[key] = content
    live = already_live(manifest)
    was: dict[tuple[str, str], str] = {}
    for doc in sources:
        for key, lang, content in manifest_texts(doc):
            was.setdefault((key, lang), content)

    def wordless(key: str, content: str) -> bool:
        """The live translation, word for word and block by block: links, quotation marks,
        capitals or spacing changed. Its paragraphs still render what they rendered."""
        return (key, target) in was and [words(b) for b in blocks(content)] == [words(b) for b in blocks(was[key, target])]

    def respelled(key: str) -> bool:
        """The live source with nothing but its house spelling changed (i for j, u for v, the spelling map)."""
        def read(text: str) -> list[list[str]]:
            return [[w.translate(I_AND_U) for w in words(b)] for b in blocks(text)]
        if key not in own_source:
            return True
        old, new = was.get((key, source)), read(own_source[key])
        return old is not None and (read(old) == new or read(house.apply_spelling(
            old, house.work_rows(house.default_map(), [own_source[key]])[0])[0]) == new)

    def notes_only(key: str, content: str) -> bool:
        """Both texts are the live ones outside their inline notes, block by block, and the
        notes are the source's word for word: an untranslated apparatus, mended alike in both."""
        if key not in own_source or (key, source) not in was or (key, target) not in was:
            return False
        s, t = apart(own_source[key]), apart(content)
        return (s[0] == apart(was[key, source])[0] and t[0] == apart(was[key, target])[0]
                and len(s[0]) == len(t[0]) and s[1] == t[1])

    own_source = {key: content for key, lang, content in manifest_texts(manifest) if lang == source}
    recut = {key for key, content in own_source.items()
             if (key, source) in was and _moved(was[key, source], content)}
    for key, lang, content in manifest_texts(manifest):
        if lang != target or key in live:
            continue
        if key in recut:  # the source's paragraphs moved: every pairing of the section is new
            tgt[key] = content
            continue
        # A target that is the live one less its needless glosses keeps the live pairing:
        # only bracketed Latin left it (exscriptor.gloss.trim).
        if (key, target) in was and content == gloss.trim(was[key, target]):
            continue
        # So does a pair whose words the batch leaves alone in both texts.
        if wordless(key, content) and respelled(key):
            continue
        # So does a pair whose notes alone the batch changes, and alike in both texts.
        if notes_only(key, content):
            continue
        tgt[key] = content
    # Only the source re-cut (a Greek text moved to its translation's breaks): read it against the live target.
    for key in recut - live - tgt.keys():
        if (key, target) in was:
            tgt[key] = was[key, target]
    return {k: (src.get(k), v) for k, v in tgt.items()}


def _moved(old: str, new: str) -> bool:
    """A paragraph boundary moved: another number of blocks, or a block gaining or losing over
    three words (a spelling fix or a split word changes a count by one or two)."""
    a, b = ([len(words(x)) for x in blocks(t)] for t in (old, new))
    return len(a) != len(b) or any(abs(x - y) > 3 for x, y in zip(a, b))


I_AND_U = str.maketrans("jv", "iu")


def words(text: str) -> list[str]:
    """A block's words and numerals as read: no link targets, milestones, markup,
    punctuation, spacing, quote marks or capitals."""
    return re.findall(r"[^\W_]+", unicodedata.normalize("NFC", MILESTONE.sub("", link_display(text))).casefold())


def already_live(manifest: dict) -> set[str]:
    """Section keys a reconcile re-declares unchanged: every text equals the
    live text its guard names (``expected_current_content_sha256``). Their
    pairs are already published and aligned; only changed sections are read."""
    def walk(node, key=""):
        if isinstance(node, dict):
            key = node.get("section_key") or node.get("slug") or key
            texts = node.get("texts")
            if isinstance(texts, list):
                for t in texts:
                    if isinstance(t, dict) and isinstance(t.get("content"), str):
                        guard = t.get("expected_current_content_sha256")
                        same = guard == hashlib.sha256(t["content"].encode("utf-8")).hexdigest()
                        yield key, same
            for k, v in node.items():
                if k != "texts":
                    yield from walk(v, key)
        elif isinstance(node, list):
            for v in node:
                yield from walk(v, key)
    state: dict[str, bool] = {}
    for key, same in per_work(manifest, walk):
        state[key] = state.get(key, True) and same
    return {k for k, same in state.items() if same}


def screen(pairs: dict[str, tuple[str | None, str]], *, seed: int = 0, rate: float = 0.05,
           previous: dict | None = None, rows: list = ()) -> dict:
    """``rows``: the Latin spelling map, so a respelled word is the word it was."""
    previous = previous or {}

    def reading_key(w: dict) -> tuple[str, str]:
        src = zlib.decompress(base64.b85decode(w["source"])).decode("utf-8")
        return (house.apply_spelling(src, rows)[0] if rows else src), w["target"]
    out = {}
    ratios = [len(b) / len(a) for s, t in pairs.values() if s is not None and len(blocks(s)) == len(blocks(t))
              for a, b in zip(blocks(s), blocks(t)) if len(a) >= LONG]
    floor = max(LOW, SHORT * statistics.median(ratios)) if len(ratios) >= 20 else LOW
    for key in sorted(pairs):
        s, t = pairs[key]
        if s is None:
            out[key] = {"error": "no source text for this section (pass --source)"}
            continue
        sb, tb = blocks(s), blocks(t)
        entry = {"source_sha": sha(s), "target_sha": sha(t), "counts": [len(sb), len(tb)], "flags": []}
        if len(sb) != len(tb):
            entry["error"] = f"block count mismatch: source {len(sb)}, target {len(tb)}"
            out[key] = entry
            continue
        kinds: dict[int, set] = {}
        gaps = {}
        for i, (a, b) in enumerate(zip(sb, tb), 1):
            r = len(b) / max(len(a), 1)
            if r < (floor if len(a) >= LONG else LOW) or r > HIGH:
                kinds.setdefault(i, set()).add("ratio")
            lost, added = citation_gaps(a, b)
            if lost or added:
                kinds.setdefault(i, set()).add("citation")
                gaps[i] = {"lost": lost, "added": added}
        if sb:
            kinds.setdefault(len(sb), set()).add("final")
            internal = list(range(1, len(sb)))
            rng = random.Random(f"{seed}:{key}")
            for i in rng.sample(internal, min(len(internal), max(1, round(rate * len(sb))))):
                kinds.setdefault(i, set()).add("sample")
        prev = previous.get(key, {})
        same = _reads(prev.get("source_sha"), s) and _reads(prev.get("target_sha"), t)
        same_counts = prev.get("counts") == entry["counts"]
        old_by_idx = {f["index"]: f.get("disposition") for f in prev.get("flags", [])} if same else {}
        # Pair-hash carry-over: editing one block in a section keeps verified dispositions
        # of unchanged pairs at the same index when block counts did not shift.
        old_by_pair = {
            (f["index"], f["pair_hash"]): f.get("disposition")
            for f in prev.get("flags", [])
            if f.get("pair_hash") and f.get("disposition")
        } if (same_counts and not same) else {}
        # Carry by words: the exact text changed, its words did not. Never a mismatch: a repair is read.
        old_by_words: dict[tuple[str, str], list] = {}
        for f in prev.get("flags", []):
            d = f.get("disposition")
            if d and f.get("words") and d.get("verdict") != "mismatch":
                old_by_words.setdefault(reading_key(f["words"]), []).append(f)
        for i in sorted(kinds):
            a, b = sb[i - 1], tb[i - 1]
            ph = pair_hash(a, b)
            disp = old_by_idx.get(i) if same else (
                old_by_pair.get((i, ph)) or old_by_pair.get((i, pair_hash(a, b, numbered=True))))
            # the source's words are kept (packed): a spelling row added later must still apply to them
            w, w_numbered = ({
                "source": base64.b85encode(zlib.compress(" ".join(words(x)).encode("utf-8"), 9)).decode("ascii"),
                "target": hashlib.sha256(" ".join(words(y)).encode("utf-8")).hexdigest()[:10],
            } for x, y in ((unnumbered(a), unnumbered(b)), (a, b)))
            found = old_by_words.get(reading_key(w)) or old_by_words.get(reading_key(w_numbered))
            if found:  # one reading serves one pair: a repeated pair needs its own note
                hit = found.pop(next((n for n, f in enumerate(found) if f["index"] == i), 0))
                disp = disp or hit["disposition"]
            entry["flags"].append({
                "index": i, "pair_hash": ph, "kinds": sorted(kinds[i]), "ratio": round(len(b) / max(len(a), 1), 2),
                "source": a[:80], "target": b[:80], **gaps.get(i, {}), "words": w, "disposition": disp})
        out[key] = entry
    return out


def check(pairs: dict[str, tuple[str | None, str]], report: dict) -> list[str]:
    problems = []
    sections = report.get("sections", {})
    for key, (s, t) in sorted(pairs.items()):
        entry = sections.get(key)
        if entry is None:
            problems.append(f"{key}: not in the alignment report (run screen)")
            continue
        if entry.get("error"):
            problems.append(f"{key}: {entry['error']}")
            continue
        if s is None:
            problems.append(f"{key}: no source text to check against; pass the live snapshot with --source")
            continue
        if not (_reads(entry["source_sha"], s) and _reads(entry["target_sha"], t)):
            problems.append(f"{key}: text changed since the screen (re-run screen and re-read)")
            continue
        for f in entry["flags"]:
            d = f.get("disposition") or {}
            if d.get("verdict") == "mismatch":
                problems.append(f"{key} block {f['index']}: judged mismatch, fix the text and re-screen: {d.get('note')}")
            elif d.get("verdict") not in VERDICTS or not str(d.get("note") or "").strip():
                problems.append(f"{key} block {f['index']} ({','.join(f['kinds'])}): no disposition")
    problems += note_problems(
        {f"{k}#{f['index']}": (f.get("disposition") or {}).get("note")
         for k, e in sections.items() if k in pairs for f in e.get("flags", [])
         if (f.get("disposition") or {}).get("note")})
    return problems


def pair_hash(source_block: str, target_block: str, *, numbered: bool = False) -> str:
    pair = f"{link_display(source_block)}\n\x00\n{link_display(target_block)}"
    return hashlib.sha256((pair if numbered else unnumbered(pair)).encode("utf-8")).hexdigest()[:10]


def pair_key(section: str, index: int, source_block: str, target_block: str) -> str:
    """« <section>#<block>@<hash> »: the key a reader's disposition is filed
    under. The hash binds the reading to the pair's exact text, so a reading
    made before an edit is refused after it."""
    return f"{section}#{index}@{pair_hash(source_block, target_block)}"


MIN_NOTE_WORDS = 6


def _norm(note: str) -> str:
    return re.sub(r"\W+", " ", note.lower()).strip()


def note_problems(notes: dict[str, str]) -> list[str]:
    """A note too short to name the pair, or the same note on several pairs."""
    out = [f"{k}: note too short to show the pair was read ({n!r})"
           for k, n in notes.items() if len(_norm(n).split()) < MIN_NOTE_WORDS]
    seen: dict[str, list[str]] = {}
    for k, n in notes.items():
        seen.setdefault(_norm(n), []).append(k)
    out += [f"same note on {len(ks)} pairs ({', '.join(ks[:4])}): read and describe each pair"
            for ks in seen.values() if len(ks) > 1]
    return out


# A reference milestone (« {{16a3}} », Bekker's line 16a3; vetera-novis#689) numbers
# the text without being part of it: the platform strips it from what is read, copied
# and exported. The text gates and the alignment read the text as read.
MILESTONE = re.compile(r"\{\{[^{}\n]{1,32}\}\}")


def without_milestones(node):
    """A copy of a manifest (or any part of one) whose text contents carry no
    milestones; everything else is unchanged."""
    if isinstance(node, dict):
        return {k: MILESTONE.sub("", v) if k == "content" and isinstance(v, str) else without_milestones(v)
                for k, v in node.items()}
    if isinstance(node, list):
        return [without_milestones(v) for v in node]
    return node


app = typer.Typer(add_completion=False, help="Paragraph alignment: screen, show, check.")


def _unsourced(report: dict, pairs: dict, wanted: set = frozenset()) -> list[str]:
    """Flagged sections the manifest changes and holds no source text for."""
    return [f"ERROR {k}: no source text (language {report.get('source_language', 'la')}); "
            "pass the live snapshot with --source"
            for k, e in report["sections"].items()
            if (not wanted or k in wanted) and e.get("flags") and k in pairs and pairs[k][0] is None]


def _load(manifest: Path, source_files: list[Path] | None):
    doc = without_milestones(json.loads(manifest.read_text(encoding="utf-8")))
    return doc, for_batch(
        doc, [without_milestones(json.loads(p.read_text(encoding="utf-8"))) for p in source_files or []])


def default_report_path(manifest: Path, target: str = "en") -> Path:
    work = manifest.resolve().parent
    if work.name in ("manifests", "superseded"):
        work = work.parent
    plain = work / "alignment" / f"{manifest.stem}.json"
    if target == "en" or plain.exists():
        return plain
    return work / "alignment" / f"{manifest.stem}.{target}.json"


@app.command("screen")
def screen_cmd(
    manifest: Annotated[Path, typer.Argument()],
    report: Annotated[Path | None, typer.Option(help="Alignment report JSON (default: <work>/alignment/<stem>.json)")] = None,
    target: Annotated[str, typer.Option(help="Target language")] = "en",
    source_language: Annotated[str | None, typer.Option(
        "--source-language", help="Default: the report's own, else la")] = None,
    source: Annotated[list[Path], typer.Option(help="Live snapshot(s) holding the source text")] = None,
    seed: Annotated[int, typer.Option()] = 0,
    rate: Annotated[float, typer.Option(help="Share of internal pairs sampled per section")] = 0.05,
):
    """Flag the pairs that must be read; keep dispositions of unchanged pairs."""
    report = report or default_report_path(manifest, target)
    m, srcs = _load(manifest, source)
    prev = json.loads(report.read_text(encoding="utf-8")) if report.exists() else {}
    seed = prev.get("seed", seed)
    source_language = source_language or prev.get("source_language", "la")
    pairs = pairs_by_section(m, source_language, target, srcs)
    rows = []
    if source_language == "la":
        rows = house.work_rows(house.default_map(), [s for s, _ in pairs.values() if s])[0]
    sections = screen(pairs, seed=seed, rate=rate, previous=prev.get("sections"), rows=rows)
    # A run that errors where the report holds readings would throw them away: refuse, write nothing.
    lost = [k for k, e in sections.items() if e.get("error")
            and any(f.get("disposition") for f in (prev.get("sections") or {}).get(k, {}).get("flags", []))]
    if lost:
        for k in lost:
            print(f"  ERROR {k}: {sections[k]['error']}")
        print(f"{report} not written: {len(lost)} section(s) holding readings would become errors "
              f"(source language {source_language}; the report's is {prev.get('source_language')})")
        raise typer.Exit(1)
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(json.dumps({"source_language": source_language, "target": target, "seed": seed,
                                  "sections": sections}, ensure_ascii=False, indent=1) + "\n",
                      encoding="utf-8")
    flags = sum(len(e.get("flags", [])) for e in sections.values())
    todo = sum(1 for e in sections.values() for f in e.get("flags", []) if not f.get("disposition"))
    errors = [k for k, e in sections.items() if e.get("error")]
    print(f"{len(sections)} sections, {flags} flagged pairs, {todo} to read, {len(errors)} with errors -> {report}")
    for k in errors:
        print(f"  ERROR {k}: {sections[k]['error']}")


@app.command("show")
def show_cmd(
    manifest: Annotated[Path, typer.Argument()],
    report: Annotated[Path, typer.Option()],
    source: Annotated[list[Path], typer.Option(help="Live snapshot(s) holding the source text")] = None,
    all_flags: Annotated[bool, typer.Option("--all", help="Include flags already dispositioned")] = False,
    section: Annotated[list[str] | None, typer.Option("--section", help="Only these section keys (repeatable)")] = None,
):
    """Print each flagged pair in full, with its neighbours' edges."""
    rep = json.loads(report.read_text(encoding="utf-8"))
    m, srcs = _load(manifest, source)
    pairs = pairs_by_section(m, rep.get("source_language", "la"), rep["target"], srcs)
    wanted = set(section or ())
    missing = sorted(wanted - set(rep["sections"]))
    if missing:
        # A typo must not read as "nothing flagged here".
        print("no such section in the report: " + ", ".join(missing))
        raise typer.Exit(1)
    unsourced = _unsourced(rep, pairs, wanted)
    if unsourced:
        print("\n".join("  " + line for line in unsourced))
        raise typer.Exit(1)
    for key, entry in rep["sections"].items():
        if wanted and key not in wanted:
            continue
        if entry.get("error"):
            print(f"  ERROR {key}: {entry['error']}")
            continue
        if key not in pairs or pairs[key][0] is None:
            continue
        sb, tb = blocks(pairs[key][0]), blocks(pairs[key][1])
        for f in entry["flags"]:
            if (f.get("disposition") or {}).get("verdict", "mismatch") != "mismatch" and not all_flags:
                continue
            i = f["index"]
            print(f"=== {pair_key(key, i, sb[i - 1], tb[i - 1])} block {i}/{len(sb)} "
                  f"{','.join(f['kinds'])} ratio={f['ratio']}")
            if "citation" in f["kinds"]:
                print(f"  numerals cited in SRC, absent from TGT: {f.get('lost')}; "
                      f"cited in TGT, absent from SRC: {f.get('added')}")
            if i > 1:
                print(f"  prev SRC …{sb[i - 2][-120:]}\n  prev TGT …{tb[i - 2][-120:]}")
            print(f"  SRC {sb[i - 1]}\n  TGT {tb[i - 1]}")
            if i < len(sb):
                print(f"  next SRC {sb[i][:120]}…\n  next TGT {tb[i][:120]}…")


@app.command("dispose")
def dispose_cmd(
    manifest: Annotated[Path, typer.Argument()],
    dispositions: Annotated[Path, typer.Option(help='{"<section>#<block>": {"verdict", "note"}}')],
    report: Annotated[Path | None, typer.Option(help="Alignment report JSON (default: <work>/alignment/<stem>.json)")] = None,
    source: Annotated[list[Path], typer.Option(help="Live snapshot(s) holding the source text")] = None,
    drop_stale: Annotated[bool, typer.Option("--drop-stale", help="Ignore keys whose pair text changed instead of refusing the whole file")] = False,
):
    """Merge a reader's dispositions into the report; refuse on invalid verdicts or notes."""
    report = report or default_report_path(manifest)
    rep = json.loads(report.read_text(encoding="utf-8"))
    m, srcs = _load(manifest, source)
    pairs = pairs_by_section(m, rep.get("source_language", "la"), rep["target"], srcs)
    unsourced = _unsourced(rep, pairs)
    if unsourced:
        print("\n".join("  " + line for line in unsourced))
        raise typer.Exit(1)
    given = json.loads(dispositions.read_text(encoding="utf-8"))
    flags, former = {}, {}  # former: a key taken while footnote numbers were hashed
    for k, e in rep["sections"].items():
        if k not in pairs or pairs[k][0] is None:
            continue
        sb, tb = blocks(pairs[k][0]), blocks(pairs[k][1])
        for f in e.get("flags", []):
            i = f["index"]
            if i <= len(sb) and i <= len(tb):
                key = pair_key(k, i, sb[i - 1], tb[i - 1])
                flags[key] = f
                former[f"{k}#{i}@{pair_hash(sb[i - 1], tb[i - 1], numbered=True)}"] = key
    given = {former.get(k, k): d for k, d in given.items()}
    stale = [k for k in given if k not in flags]
    if drop_stale:
        given = {k: v for k, v in given.items() if k in flags}
        problems = []
    else:
        problems = [f"{k}: not a flagged pair of the current text (keys come from `show`: "
                    "section#block@hash; a pair edited after it was read must be read again)"
                    for k in stale]
    for k, d in given.items():
        if d.get("verdict") not in VERDICTS:
            problems.append(f"{k}: verdict {d.get('verdict')!r}; use aligned, outlier-ok or mismatch "
                            "(a mismatch is fixed in the text and re-screened)")
    problems += note_problems({k: str(d.get("note") or "") for k, d in given.items()})
    if problems:
        for line in problems[:100]:
            print("  ", line)
        raise typer.Exit(1)
    for k, d in given.items():
        flags[k]["disposition"] = {"verdict": d["verdict"], "note": d["note"].strip()}
    report.write_text(json.dumps(rep, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    left = sum(1 for f in flags.values() if not f.get("disposition"))
    extra = f" ({len(stale)} stale key(s) dropped)" if (drop_stale and stale) else ""
    print(f"{len(given)} disposition(s) merged{extra}, {left} flagged pair(s) still unread -> {report}")


def _quotes(text: str) -> str | None:
    try:
        return house.english_quotes(text)
    except ValueError:
        return None


def _ws(text: str) -> str:
    return re.sub(r"\s+", "", text)


def rekey(old: dict, new: dict, report: dict, rows) -> tuple[dict, list[str]]:
    """Dispositions of ``report`` carried to ``new``'s keys where the pair
    changed only by the house rules (``house``: the spelling map and stop
    spacing in the source, English quotation marks in the target) or in its spacing alone. Returns
    (dispositions keyed for ``dispose``, the pairs that must be read again)."""
    carried, unread = {}, []
    for sec, entry in report["sections"].items():
        flagged = [f for f in entry.get("flags") or [] if f.get("disposition")]
        if not flagged:
            continue
        if sec not in old or sec not in new or None in (old[sec][0], new[sec][0]):
            unread.append(f"{sec}: not in both manifests")
            continue
        ob, nb = blocks(old[sec][0]), blocks(new[sec][0])
        ot, nt = blocks(old[sec][1]), blocks(new[sec][1])
        if not len(ob) == len(nb) == len(ot) == len(nt):
            unread.append(f"{sec}: block counts changed")
            continue
        for f in flagged:
            i = f["index"]
            src = house.fix_spacing(house.apply_spelling(ob[i - 1], rows)[0])[0] if rows else ob[i - 1]
            # a pair whose words changed only in their spacing renders the same passage: an OCR's
            # stop run into the next word ("μέγας,ἡ"), a split word ("ὥσ περ"), mended
            if (_ws(src) != _ws(nb[i - 1]) or _ws(nt[i - 1]) not in (_ws(ot[i - 1]), _ws(_quotes(ot[i - 1])))):
                unread.append(f"{sec}#{i}: changed beyond the house rules")
                continue
            d = f["disposition"]
            carried[pair_key(sec, i, nb[i - 1], nt[i - 1])] = {
                "verdict": d["verdict"],
                "note": "[re-keyed: the pair changed only by the house rules] " + d["note"]}
    return carried, unread


@app.command("rekey")
def rekey_cmd(
    old_manifest: Annotated[Path, typer.Argument(help="The manifest the report was read on")],
    new_manifest: Annotated[Path, typer.Argument(help="The manifest after a house pass")],
    report: Annotated[Path, typer.Option(help="The old alignment report, with dispositions")],
    out: Annotated[Path, typer.Option(help="Dispositions file for `dispose`, keyed to the new text")],
):
    """Carry dispositions across a house pass (spelling map, stop spacing,
    quotes), proving block by block that nothing else changed. Then `screen`
    the new manifest and `dispose --dispositions OUT`; the pairs printed as
    unread are read again."""
    rep = json.loads(report.read_text(encoding="utf-8"))
    lang, target = rep.get("source_language", "la"), rep["target"]
    old_doc, new_doc = (_load(p, None)[0] for p in (old_manifest, new_manifest))  # keyed as `show` keys them
    old, new = pairs_by_section(old_doc, lang, target), pairs_by_section(new_doc, lang, target)
    from exscriptor.orthography_screen import manifest_units
    texts = [t for _, t in manifest_units(json.loads(new_manifest.read_text(encoding="utf-8")), lang)]
    carried, unread = rekey(old, new, rep, house.work_rows(house.default_map(), texts)[0])
    out.write_text(json.dumps(carried, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{len(carried)} disposition(s) carried -> {out}; {len(unread)} pair(s) to read again")
    for u in unread[:50]:
        print("  ", u)


@app.command("check")
def check_cmd(
    manifest: Annotated[Path, typer.Argument()],
    report: Annotated[Path, typer.Option()],
    source: Annotated[list[Path], typer.Option(help="Live snapshot(s) holding the source text")] = None,
):
    """Pass only if every flagged pair of the CURRENT text has a disposition."""
    rep = json.loads(report.read_text(encoding="utf-8"))
    m, srcs = _load(manifest, source)
    pairs = pairs_by_section(m, rep.get("source_language", "la"), rep["target"], srcs)
    problems = check(pairs, rep)
    print(f"{len(pairs)} sections, {len(problems)} problem(s)")
    for p in problems[:200]:
        print("  ", p)
    if problems:
        raise typer.Exit(1)


if __name__ == "__main__":
    app()
