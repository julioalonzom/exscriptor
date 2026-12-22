#!/usr/bin/env python3
"""Collate a text taken from someone else's digital transcription against a second witness.

Why: a supplied transcription is read by nobody. It drops words ("'x is about to which depends"), garbles them
into other words (« he » for « be », « is » for « in »), loses opening quotation marks and turns [ ] into ( ),
and every screen passes, because the result is still text. Only an independent witness of the same edition sees
it: the print's OCR, or a second digital copy. 951 damaged verses of one Bible went live before such a collation
was finished.

The two are cut to words (case, accents, punctuation and line-end hyphens ignored), anchored on runs of words
both have once, and every difference is a flag. No difference is classed as a print variant by the tool: a
function word is as likely damage as any other. A matched word where the witness has an opening quotation mark or
a square bracket and ours has none is a flag too.

    python3 -m exscriptor.second_witness works/x/manifests/x.json witness.txt [more.txt ...]

writes ``<work>/collation/<manifest stem>.json``: each section's sha256 and its flags. A reader settles every
flag on the print and writes what it was in ``disposition`` (fixed, the witness's error, a real variant). Re-run
after fixing the text: dispositions of unchanged flags carry over. Preflight's ``witness`` gate asks for this
report, current and complete, on every text whose source record declares a digital transcription.
"""
from __future__ import annotations

import bisect
import json
import re
import unicodedata
from collections import Counter
from difflib import SequenceMatcher
from pathlib import Path
from typing import List

import typer

from exscriptor import alignment

# Keys a manifest's source record already carries when its text is somebody's digital transcription.
DECLARED = ("digital_text", "supplied_file", "supplied_sha256", "cts_urn")
HOSTS = re.compile(r"github(usercontent)?\.com|gutenberg\.org|wikisource\.org|ebible\.org|filosofia\.org")

_STRIP = re.compile(r"\{\{[^{}\n]{1,32}\}\}|\^\[(?:[^\[\]]|\[[^\]]*\])*\]|<!--.*?-->", re.S)
_LINK = re.compile(r"\[\[([^\]|]*)(?:\|[^\]]*)?\]\]")  # [[display|target]]: the display is the print's word
_QUOTE = re.compile(r"^[(\[—]*['‘\"“«]")
_BRACKET = re.compile(r"^[^\w\[]*\[|\][^\w\]]*$")
ANCHOR = 4


def declares_supplied(source: dict) -> bool:
    """Does this manifest source record say its text is a digital transcription?"""
    meta = source.get("metadata") or {}
    return any(meta.get(k) for k in DECLARED) or bool(HOSTS.search(str(source.get("source_url") or "")))


def fold(word: str) -> str:
    word = unicodedata.normalize("NFD", word.casefold().replace("æ", "ae").replace("œ", "oe"))
    return "".join(c for c in word if c.isalnum() and c != "\u02bc")  # the Greek elision mark is a "letter" to Unicode


def tokens(text: str) -> list[tuple[str, str]]:
    """[(folded, as written)] of the words; punctuation stays with its word, line-end hyphens are joined."""
    text = re.sub(r"(?<=\w)[-¬]\s*\n\s*(?=[^\W\d_A-Z])", "", _STRIP.sub(" ", _LINK.sub(r"\1", text)))
    text = re.sub(r"(?<=\w)[-‐—–]+(?=\w)", lambda m: m.group() + " ", text)
    return [(f, raw) for raw in text.split() if (f := fold(raw))]


def anchors(a: list[str], b: list[str]) -> list[tuple[int, int]]:
    """(i, j) where a run of ANCHOR words stands once in each, kept in order (longest increasing run)."""
    def once(ws):
        grams = [tuple(ws[i:i + ANCHOR]) for i in range(len(ws) - ANCHOR + 1)]
        count = Counter(grams)
        return {g: i for i, g in enumerate(grams) if count[g] == 1}

    in_b = once(b)
    pairs = sorted((i, in_b[g]) for g, i in once(a).items() if g in in_b)
    tails: list[int] = []
    ends: list[int] = []
    back: list[int] = []
    for k, (_, j) in enumerate(pairs):
        at = bisect.bisect_left(tails, j)
        back.append(ends[at - 1] if at else -1)
        tails[at:at + 1] = [j]
        ends[at:at + 1] = [k]
    out, k = [], ends[-1] if ends else -1
    while k >= 0:
        out.append(pairs[k])
        k = back[k]
    return out[::-1]


def opcodes(a: list[str], b: list[str]):
    """difflib's opcodes over long streams: matched piece by piece between anchors."""
    cuts = [(0, 0)]
    for i, j in anchors(a, b):
        if i >= cuts[-1][0] and j >= cuts[-1][1]:
            cuts += [(i, j), (i + ANCHOR, j + ANCHOR)]
    cuts.append((len(a), len(b)))
    merged: list[list] = []
    for (i0, j0), (i1, j1) in zip(cuts, cuts[1:]):
        if i1 < i0 or j1 < j0:
            continue
        x, y = a[i0:i1], b[j0:j1]
        # before the first anchor and after the last, the witness holds other matter (front matter, other works)
        if i0 == 0:
            y, j0 = y[-(len(x) + 8):], j1 - len(y[-(len(x) + 8):])
        if i1 == len(a):
            y = y[:len(x) + 8]
        for tag, p, q, r, s in SequenceMatcher(None, x, y, autojunk=False).get_opcodes():
            op = [tag, p + i0, q + i0, r + j0, s + j0]
            if merged and tag != "equal" and merged[-1][0] != "equal":
                merged[-1] = ["replace", merged[-1][1], op[2], merged[-1][3], op[4]]
            else:
                merged.append(op)
    return merged


def misread(mine: str, theirs: str, vocabulary: Counter) -> bool:
    """The witness's OCR took an e for a c (« wc », « arc » for « are »), or the κ of old Greek type for a χ (« χαὶ »):
    it prints a word ours hardly has, where ours has one it uses again and again."""
    same = lambda w: w.replace("e", "c").replace("κ", "χ")
    return (mine != theirs and same(mine) == same(theirs)
            and vocabulary[mine] >= max(3, 10 * (vocabulary[theirs] + 1)))


def apparatus(run: list[str], vocabulary: Counter) -> bool:
    """A print-only run that is page furniture or a footnote: a line number the OCR read as letters (« lo »),
    or a run that cites numbers and either much of it is no word of the text or it refers like a note (cf.)."""
    if len(run) == 1:
        return len(run[0]) <= 2 and not vocabulary[run[0]]
    digits = [any(c.isdigit() for c in w) for w in run]
    if len(run) < 4 or not any(digits):
        return False
    return (sum(d or not vocabulary[w] for d, w in zip(digits, run)) >= 0.4 * len(run)
            or len(run) >= 8 and any(w in ("cf", "cp") for w in run))


def differences(ours: list[tuple[str, str, str]], witness: list[tuple[str, str]],
                skipped: list[str] | None = None) -> list[dict]:
    """``ours``: [(folded, raw, section)]. Every difference from ``witness``, in reading order. Runs passed
    over as the witness's footnotes are added to ``skipped``."""
    a, b = [t[0] for t in ours], [t[0] for t in witness]
    grams = lambda ws: Counter(tuple(ws[k:k + 5]) for k in range(len(ws) - 4))
    mine, theirs = grams(a), grams(b)
    vocabulary = Counter(a)
    ops = opcodes(a, b)
    edge = {0, len(ops) - 1}
    out = []
    for n, (tag, i1, i2, j1, j2) in enumerate(ops):
        if tag == "equal":
            for k in range(i2 - i1):
                (_, mark, sec), w = ours[i1 + k], witness[j1 + k][1]
                for kind, pat in (("quote", _QUOTE), ("bracket", _BRACKET)):
                    if pat.search(w) and not pat.search(mark):
                        out.append({"section": sec, "kind": kind, "ours": mark, "witness": w, "at": i1 + k})
            continue
        theirs_run = b[j1:j2]
        if not any(c.isdigit() for w in a[i1:i2] for c in w):
            theirs_run = [w for w in theirs_run if not w[0].isdigit()]  # line, page and note numbers
        if "".join(a[i1:i2]) == "".join(theirs_run) or (n in edge and i1 == i2):
            continue  # a word split or joined; or matter outside our text
        if i2 - i1 == len(theirs_run) and all(m == t or misread(m, t, vocabulary) for m, t in zip(a[i1:i2], theirs_run)):
            continue
        if i1 == i2 and apparatus(b[j1:j2], vocabulary):
            if skipped is not None:
                skipped.append(" ".join(t[1] for t in witness[j1:j2]))
            continue
        run = grams(b[j1:j2])
        if i1 == i2 and run and all(mine[g] >= theirs[g] for g in run):
            continue  # a note or running head we hold elsewhere
        at_word = i1 - 1 if i1 == i2 and i1 else i1  # words the witness has and we lack end what precedes them
        out.append({"section": ours[min(at_word, len(ours) - 1)][2], "kind": "words",
                    "ours": " ".join(t[1] for t in ours[i1:i2]),
                    "witness": " ".join(t[1] for t in witness[j1:j2]), "at": i1})
    for flag in out:
        at = flag.pop("at")
        flag["context"] = " ".join(t[1] for t in ours[max(0, at - 6):at + 8])
    return out


def texts(manifest: dict) -> list[tuple[str, str, str | None]]:
    """[(« key:lang », content, source_key)] of every text the batch carries, without milestones."""
    out: list[tuple[str, str, str | None]] = []

    def walk(node, key=""):
        if isinstance(node, list):
            for v in node:
                walk(v, key)
        elif isinstance(node, dict):
            key = str(node.get("section_key") or node.get("section_id") or key)
            for t in [node, *(node.get("texts") or [])]:
                if isinstance(t.get("content"), str) and t.get("language"):
                    out.append((f"{key}:{t['language']}", t["content"], t.get("source_key")))
            for k, v in node.items():
                if k != "texts":
                    walk(v, key)

    walk(alignment.without_milestones(manifest))
    return out


def supplied_keys(manifest: dict) -> set[str]:
    found: set[str] = set()

    def walk(node):
        if isinstance(node, dict):
            if node.get("source_key") and declares_supplied(node):
                found.add(node["source_key"])
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    walk(manifest)
    return found


def _from(source: str | None, keys: set[str]) -> bool:
    """An edit's ``put_text`` names no source: in a batch that declares a supplied one, it is from it."""
    return bool(keys) and (source is None or source in keys)


def _id(flag: dict) -> str:
    return alignment.sha("\x00".join(flag[k] for k in ("section", "kind", "ours", "witness", "context")))[:12]


def report(manifest: dict, witness: str, language: str | None = None, previous: dict | None = None) -> dict:
    """Collate the batch's supplied texts in ``language`` (all supplied texts when None) with ``witness``."""
    keys = supplied_keys(manifest)
    units = [(k, c) for k, c, s in texts(manifest)
             if (_from(s, keys) or not keys) and (language is None or k.rsplit(":", 1)[1] == language)]
    ours = [(f, raw, k) for k, c in units for f, raw in tokens(c)]
    skipped: list[str] = []
    flags = differences(ours, tokens(witness), skipped) if ours else []
    done = {f["id"]: f.get("disposition") for f in (previous or {}).get("flags", [])}
    for flag in flags:
        flag["id"] = _id(flag)
        flag["disposition"] = done.get(flag["id"]) or ""
    return {"sections": {k: alignment.sha(c) for k, c in units}, "flags": flags,
            "witness_footnotes_skipped": skipped}


def repair(old: str, new: str) -> bool:
    """An edit that changes few words of a live text (a link, a title, a fixed word) imports nothing: the
    collation is owed by text that is new."""
    a, b = [f for f, _ in tokens(old)], [f for f, _ in tokens(new)]
    changed = sum(max(q - p, s - r) for tag, p, q, r, s in SequenceMatcher(None, a, b, autojunk=False).get_opcodes()
                  if tag != "equal")
    return changed <= max(5, len(a) // 10)


def check(manifest: dict, reports: list[dict], live: dict[str, str] | None = None) -> list[str]:
    """What preflight's ``witness`` gate finds: a supplied text with no current report, or an unsettled flag.
    ``live``: {« section_id:lang »: the live text a ``put_text`` replaces}. The missing-report finding
    carries no counts, so a reasoned waiver of it survives a rebuild."""
    keys = supplied_keys(manifest)
    out, missing = [], {}
    for key, content, source in texts(manifest):
        if not _from(source, keys) or (key in (live or {}) and repair(live[key], content)):
            continue
        sha = alignment.sha(content)
        rep = next((r for r in reports if r.get("sections", {}).get(key) == sha), None)
        if rep is None:
            missing[source] = None
            continue
        out += [f"{key}: unsettled difference {f['id']} ({f['kind']}): ours « {f['ours'][:60]} » / witness "
                f"« {f['witness'][:60]} »: settle it on the print and write its disposition"
                for f in rep.get("flags", []) if f["section"] == key and not str(f.get("disposition") or "").strip()]
    return [f"{source}: a supplied digital transcription with no current second-witness collation: python3 -m "
            "exscriptor.second_witness <manifest> <the print's OCR or a second copy> [--language xx]"
            for source in missing] + out


def reports_for(work_dir: Path, stem: str) -> list[dict]:
    d = work_dir / "collation"
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted([d / f"{stem}.json", *d.glob(f"{stem}.*.json")])
            if p.is_file()]


def main(
    manifest: Path = typer.Argument(..., help="The batch manifest"),
    witness: List[Path] = typer.Argument(..., help="Plain text of the second witness, in reading order"),
    language: str = typer.Option(None, help="Only this language's texts (a witness holds one language)"),
    out: Path = typer.Option(None, help="Default <work>/collation/<stem>[.<language>].json"),
):
    """Collate a supplied transcription with a second witness; write the hash-bound report."""
    doc = json.loads(manifest.read_text(encoding="utf-8"))
    name = f"{manifest.stem}.{language}.json" if language else f"{manifest.stem}.json"
    out = out or manifest.parent.parent / "collation" / name
    previous = json.loads(out.read_text(encoding="utf-8")) if out.is_file() else None
    rep = report(doc, "\n".join(p.read_text(encoding="utf-8", errors="replace") for p in witness), language, previous)
    rep["witness"] = [p.name for p in witness]
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(rep, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    open_ = sum(not f["disposition"] for f in rep["flags"])
    print(f"{len(rep['sections'])} section(s), {len(rep['flags'])} flag(s), {open_} unsettled -> {out}")


if __name__ == "__main__":
    typer.run(main)
