#!/usr/bin/env python3
"""Translate (or revise) assembled sections through the Gemini Batch API.

Work-agnostic. The caller supplies the brief (the work's translation or
revision brief, glossary included) and names the model: a paid route runs
only on a job its owner authorized, so there is no default model.

    python3 -m exscriptor.gemini_batch_translate submit works/<w> --lang en \
        --brief works/<w>/translation/GEMINI-BRIEF.md --model models/<name> \
        --thinking low [--keys k1,k2] [--revise]
    python3 -m exscriptor.gemini_batch_translate poll works/<w> --lang en [--revise]

``submit`` cuts each ``assembled/<key>.md`` into parts (at most ``--max-blocks``
blocks and ``--max-chars`` characters, cut only between blocks), one batch
request per part, and records the batches in ``runs/translate-<lang>/jobs.json``.
``poll`` harvests the finished batches. A part is written only when it passes
the gates (one block per Latin block, ``^[`` notes, ``[[display|target]]``
links and bold spans as in the Latin, no «», no bracketed filler, no
telegraphic or bloated block); a refused part is listed in
``runs/translate-<lang>/rejected.jsonl`` with its reasons and goes out again at
the next ``submit``. When every part of a section has landed the section is
joined into ``translation-<lang>/<key>.md``. Parts live in
``translation-<lang>/parts/``, the translator's doubts about the Latin in
``translation-<lang>/doubts/<key>.<from>-<to>.jsonl`` (the ledger schema), the
revision's changes in ``translation-<lang>/revision-log.md``, and token usage
in ``runs/translate-<lang>/usage.jsonl``.

``--revise`` sends the Latin with the existing draft and takes back the
revised blocks; the draft is first copied to ``translation-<lang>/drafts/``.
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Annotated

import typer

from exscriptor import text_screen
from exscriptor.gemini_batch_run import TERMINAL, call

BLOCK = "<<<BLOCK {}>>>"
BLOCK_RE = re.compile(r"^<<<BLOCK (\d+)>>>[ \t]*$", re.M)
DOUBT_RE = re.compile(r"^<<<DOUBT (\d+)>>>[ \t]*(.*)$", re.M)
CHANGE_RE = re.compile(r"^<<<CHANGE (\d+)>>>[ \t]*(.*)$", re.M)
LINK_RE = re.compile(r"\[\[[^\]|]*\|([^\]]*)\]\]")
CATEGORIES = ("misreading", "omission", "addition", "transposition", "normalization", "translation")

PROTOCOL_TRANSLATE = """

# Answer format (mandatory)

The user message holds numbered Latin blocks, each opened by a line `<<<BLOCK n>>>`.
Answer with the English of every block, in the same order, each opened by the same
line `<<<BLOCK n>>>` and followed by that block's English as ONE paragraph (no blank
line inside it; keep a Markdown hard break only where the Latin has one). Never skip,
merge, split or summarise a block. Write nothing else between blocks.

After the last block you may add doubts about the Latin (you are its second reader),
one per line, each `<<<DOUBT n>>> quoted Latin | why it looks wrong | the reading you
propose | category`, with category one of misreading, omission, addition,
transposition, normalization, translation. Add none if you have none. Translate the
sense the context requires; never write a doubt into the English text.
"""

PROTOCOL_REVISE = """

# Answer format (mandatory)

The user message holds numbered blocks, each opened by `<<<BLOCK n>>>`, with the Latin
after `[LATIN]` and the draft English after `[DRAFT]`. Answer with the REVISED English of
every block, in the same order, each opened by the same line `<<<BLOCK n>>>` and followed
by that block's English as ONE paragraph. A sound draft block is returned unchanged.
Never skip, merge, split or summarise a block.

After the last block, one line for each block you changed: `<<<CHANGE n>>> what was wrong
-> what it says now` (short). Then, only if you have them, doubts about the Latin, one
per line: `<<<DOUBT n>>> quoted Latin | why it looks wrong | the reading you propose |
category` (category: misreading, omission, addition, transposition, normalization,
translation).
"""


def split_blocks(text: str) -> list[str]:
    return [b.strip("\n") for b in re.split(r"\n[ \t]*\n", text.strip()) if b.strip()]


def partition(blocks: list[str], max_blocks: int, max_chars: int) -> list[tuple[int, int]]:
    """1-based inclusive (lo, hi) ranges, cut only between blocks."""
    out, lo, size = [], 1, 0
    for i, b in enumerate(blocks, 1):
        if i > lo and (i - lo >= max_blocks or size + len(b) > max_chars):
            out.append((lo, i - 1))
            lo, size = i, 0
        size += len(b)
    if blocks:
        out.append((lo, len(blocks)))
    return out


def user_text(latin: list[str], draft: list[str] | None, lo: int) -> str:
    parts = []
    for i, b in enumerate(latin):
        n = i + 1
        parts.append(BLOCK.format(n))
        parts.append(f"[LATIN]\n{b}\n[DRAFT]\n{draft[i]}" if draft is not None else b)
    return "\n".join(parts) + "\n"


def parse_answer(text: str, n: int) -> tuple[list[str] | None, list[tuple[int, str]], list[tuple[int, str]]]:
    """(English blocks or None when the markers do not run 1..n, doubts, changes)."""
    marks = list(BLOCK_RE.finditer(text))
    if [int(m.group(1)) for m in marks] != list(range(1, n + 1)):
        return None, [], []
    blocks = []
    for k, m in enumerate(marks):
        end = marks[k + 1].start() if k + 1 < len(marks) else len(text)
        chunk = text[m.end():end]
        if k + 1 == len(marks):  # the last block ends where the doubt/change lines begin
            cut = [x.start() for x in (DOUBT_RE.search(chunk), CHANGE_RE.search(chunk)) if x]
            chunk = chunk[:min(cut)] if cut else chunk
        blocks.append(chunk.strip())
    tail = text[marks[-1].end():]
    doubts = [(int(m.group(1)), m.group(2).strip()) for m in DOUBT_RE.finditer(tail)]
    changes = [(int(m.group(1)), m.group(2).strip()) for m in CHANGE_RE.finditer(tail)]
    return blocks, doubts, changes


def _brackets(s: str) -> int:
    return s.count("[") - s.count("^[") - 2 * s.count("[[")


_LEAD_NUM = re.compile(r"^\*\*(\d+)\.\*\*(?:\s|$)")
_SENTENCE_END = re.compile(r"[.?!…»”'\")\]*]\s*$")
_DANGLING_TAIL = re.compile(
    r"\b(?:a|an|the|of|to|in|for|with|by|from|at|on|into|upon|between|through|under|over|"
    r"and|or|but|nor|that|which|who|whom|whose|if|as|than|because|since|while|when|where|"
    r"its|his|her|their|our|your|this|these|those|some|any|every|each|all|both|no|not|"
    r"be|is|are|was|were|been|being|have|has|had|can|could|may|might|must|shall|should|will|would|"
    r"rational|divine|human|natural|spiritual|eternal|first|second|third)\s*$",
    re.I,
)


def gate_block(la: str, en: str) -> list[str]:
    """Mechanical reasons an English block does not match its Latin block."""
    why = []
    if not en.strip():
        return ["empty"]
    if "\n\n" in en:
        why.append("blank line inside block")
    if la.count("^[") != en.count("^["):
        why.append(f"notes {la.count('^[')} -> {en.count('^[')}")
    if [m.group(1) for m in LINK_RE.finditer(la)] != [m.group(1) for m in LINK_RE.finditer(en)]:
        why.append("link targets differ")
    if la.count("**") != en.count("**"):
        why.append("bold spans differ")
    if (lm := _LEAD_NUM.match(la.lstrip())) and not _LEAD_NUM.match(en.lstrip()):
        why.append(f"dropped leading paragraph numeral **{lm.group(1)}.**")
    if la.lstrip().startswith(">") != en.lstrip().startswith(">"):
        why.append("quotation prefix differs")
    if "«" in en or "»" in en or "⟦" in en:
        why.append("guillemets or placeholder in English")
    if _brackets(en) > _brackets(la):
        why.append("bracketed filler")
    for f in text_screen.screen_text(en, "en", codes={"stray_star", "unpaired_quotes", "spaced_punctuation", "split_word"}):
        why.append(f"text_screen {f.code}: {f.examples[0]}")
    lw, ew = len(la.split()), len(en.split())
    if lw >= 12 and not (0.55 * lw <= ew <= 2.2 * lw):
        why.append(f"length {lw} -> {ew} words")
    # Cut-off sentence end: Latin ends a sentence (e.g. '.') but English stops mid-clause without stop.
    la_s, en_s = la.strip(), en.strip()
    if lw >= 8 and re.search(r"[.?!]\s*$", la_s) and not _SENTENCE_END.search(en_s) and _DANGLING_TAIL.search(en_s):
        why.append(f"cut off mid-sentence: {en_s[-40:]!r}")
    return why


def read_jobs(path: Path) -> list[dict]:
    return json.loads(path.read_text()) if path.is_file() else []


def part_path(root: Path, key: str, lo: int, hi: int, revise: bool = False) -> Path:
    return root / ("revised" if revise else "parts") / f"{key}.{lo}-{hi}.md"


def join_sections(root: Path, keys: list[str], assembled: Path, revise: bool = False) -> list[str]:
    """Write translation-<lang>/<key>.md for every key whose parts cover all its blocks."""
    done = []
    for key in keys:
        n = len(split_blocks((assembled / f"{key}.md").read_text()))
        got: dict[int, tuple[int, str]] = {}
        for p in (root / ("revised" if revise else "parts")).glob(f"{key}.*-*.md"):
            m = re.fullmatch(re.escape(key) + r"\.(\d+)-(\d+)\.md", p.name)
            if m:
                got[int(m.group(1))] = (int(m.group(2)), p.read_text().strip("\n"))
        nxt, out = 1, []
        while nxt in got:
            hi, body = got[nxt]
            out.append(body)
            nxt = hi + 1
        if nxt == n + 1:
            (root / f"{key}.md").write_text("\n\n".join(out) + "\n", encoding="utf-8")
            done.append(key)
    return done


def harvest(job: dict, st: dict, work: Path, lang: str, revise: bool) -> None:
    root = work / f"translation-{lang}"
    run = work / "runs" / f"translate-{lang}"
    items = ((st.get("response") or {}).get("inlinedResponses") or {}).get("inlinedResponses") or []
    by_key = {(it.get("metadata") or {}).get("key"): it for it in items}
    ok = 0
    for u in job["units"]:
        key, lo, hi = u["key"], u["lo"], u["hi"]
        it = by_key.get(u["id"]) or {}
        r = it.get("response") or {}
        if not r:
            _reject(run, u, [f"no response: {json.dumps(it.get('error') or it)[:200]}"])
            continue
        um, cand = r.get("usageMetadata") or {}, (r.get("candidates") or [{}])[0]
        with (run / "usage.jsonl").open("a") as fh:
            fh.write(json.dumps({"id": u["id"], "finish": cand.get("finishReason"),
                                 "prompt_tokens": um.get("promptTokenCount"),
                                 "candidates_tokens": um.get("candidatesTokenCount"),
                                 "thoughts_tokens": um.get("thoughtsTokenCount")}) + "\n")
        if cand.get("finishReason") != "STOP":
            _reject(run, u, [f"finishReason {cand.get('finishReason')}"])
            continue
        text = "".join(p.get("text", "") for p in (cand.get("content") or {}).get("parts", []) if not p.get("thought"))
        latin = split_blocks((work / "assembled" / f"{key}.md").read_text())[lo - 1:hi]
        blocks, doubts, changes = parse_answer(text, hi - lo + 1)
        if blocks is None:
            _reject(run, u, ["block markers do not run 1..n"])
            continue
        bad = [f"block {lo + i}: {', '.join(w)}" for i, (la, en) in enumerate(zip(latin, blocks)) if (w := gate_block(la, en))]
        if bad:
            _reject(run, u, bad)
            continue
        pp = part_path(root, key, lo, hi, revise)
        pp.parent.mkdir(parents=True, exist_ok=True)
        pp.write_text("\n\n".join(blocks) + "\n", encoding="utf-8")
        rows = []
        for n, d in doubts:
            f = [x.strip() for x in d.split("|")] + ["", "", "", ""]
            cat = f[3] if f[3] in CATEGORIES else "translation"
            rows.append({"id": f"tr-{key}-{lo + n - 1}-{len(rows) + 1}", "unit": key, "pg": None, "layer": "la",
                         "category": cat, "quoted": f[0], "issue": f[1], "proposed": f[2], "verdict": "open",
                         "rung": "context", "evidence": f"block {lo + n - 1} of assembled/{key}.md",
                         "raised_by": f"{job['model'].removeprefix('models/')}-{'revise' if revise else 'draft'}",
                         "decided_by": None})
        if rows:
            dp = root / "doubts" / f"{key}.{lo}-{hi}.jsonl"
            dp.parent.mkdir(parents=True, exist_ok=True)
            dp.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
        if changes:
            with (root / "revision-log.md").open("a") as fh:
                fh.writelines(f"{key} | {lang} | {lo + n - 1} | {c}\n" for n, c in changes)
        ok += 1
    print(f"  harvested {ok}/{len(job['units'])} parts from {job['name']}")
    if (run / "usage.jsonl").is_file():
        print("  " + spent(run / "usage.jsonl"))


def spent(usage: Path) -> str:
    """Tokens billed so far (tokens, not money: prices move). Thinking is billed as output."""
    rows = [json.loads(line) for line in usage.read_text().splitlines()]
    n = lambda field: sum(r.get(field) or 0 for r in rows)
    return (f"spent so far: {n('prompt_tokens'):,} input, "
            f"{n('candidates_tokens') + n('thoughts_tokens'):,} output tokens ({n('thoughts_tokens'):,} of them thinking)")


def _reject(run: Path, u: dict, why: list[str]) -> None:
    with (run / "rejected.jsonl").open("a") as fh:
        fh.write(json.dumps({"id": u["id"], "key": u["key"], "lo": u["lo"], "hi": u["hi"], "why": why}) + "\n")
    print(f"  REJECTED {u['key']} {u['lo']}-{u['hi']}: {'; '.join(why)[:200]}")


def make_request(system: str, user: str, thinking: str | None, key: str) -> dict:
    config: dict = {"maxOutputTokens": 60000, "temperature": 0.2}
    if thinking:
        config["thinkingConfig"] = {"thinkingLevel": thinking}
    return {"request": {"system_instruction": {"parts": [{"text": system}]},
                        "contents": [{"role": "user", "parts": [{"text": user}]}],
                        "generationConfig": config},
            "metadata": {"key": key}}


app = typer.Typer(help=__doc__)


@app.command()
def submit(work: Path,
           brief: Annotated[Path, typer.Option(help="The translation (or revision) brief, glossary included")],
           model: Annotated[str, typer.Option(help='"models/<name>"; no default, a paid route needs an authorization')],
           lang: Annotated[str, typer.Option()] = "en",
           thinking: Annotated[str | None, typer.Option(help="a level the model supports (3.8 Flash: low|medium|high)")] = None,
           keys: Annotated[str | None, typer.Option(help="comma-separated section keys (default: all assembled)")] = None,
           revise: Annotated[bool, typer.Option(help="revise the existing draft instead of translating")] = False,
           max_blocks: int = 40, max_chars: int = 24000, per_batch: int = 30):
    root, run = work / f"translation-{lang}", work / "runs" / f"translate-{lang}"
    run.mkdir(parents=True, exist_ok=True)
    jobs_path = run / ("jobs-revise.json" if revise else "jobs.json")
    jobs = read_jobs(jobs_path)
    in_flight = {(u["key"], u["lo"]) for j in jobs if j.get("state") not in TERMINAL for u in j["units"]}
    rej = run / "rejected.jsonl"
    refused = {(r["key"], r["lo"], r["hi"]) for r in map(json.loads, rej.read_text().splitlines())} if rej.is_file() else set()
    system = brief.read_text() + (PROTOCOL_REVISE if revise else PROTOCOL_TRANSLATE)
    todo = []
    for key in (keys.split(",") if keys else sorted(p.stem for p in (work / "assembled").glob("*.md"))):
        latin = split_blocks((work / "assembled" / f"{key}.md").read_text())
        draft = None
        if revise:
            src = root / "drafts" / f"{key}.md"
            if not src.exists():
                src = root / f"{key}.md"
            draft = split_blocks(src.read_text())
            if len(draft) != len(latin):
                raise SystemExit(f"{key}: draft has {len(draft)} blocks, Latin {len(latin)}")
            (root / "drafts").mkdir(exist_ok=True)
            if not (root / "drafts" / f"{key}.md").exists():
                (root / "drafts" / f"{key}.md").write_text(src.read_text())
        for lo, hi in partition(latin, max_blocks, max_chars):
            if (key, lo) in in_flight or part_path(root, key, lo, hi, revise).exists():
                continue
            # a part refused before is cut into one-block parts: the blocks that pass land, the one that fails is isolated
            cuts = [(n, n) for n in range(lo, hi + 1)] if hi > lo and (key, lo, hi) in refused else [(lo, hi)]
            for a, b in cuts:
                if (key, a) in in_flight or part_path(root, key, a, b, revise).exists():
                    continue
                todo.append((key, a, b, latin[a - 1:b], draft[a - 1:b] if draft else None))
    print(f"{len(todo)} parts to submit")
    for i in range(0, len(todo), per_batch):
        grp = todo[i:i + per_batch]
        units = [{"id": f"u{i + n}", "key": k, "lo": lo, "hi": hi} for n, (k, lo, hi, _, _) in enumerate(grp)]
        reqs = [make_request(system, user_text(la, dr, lo), thinking, u["id"]) for u, (_, lo, _, la, dr) in zip(units, grp)]
        resp = call(f"{model}:batchGenerateContent", {"batch": {
            "display_name": f"translate-{lang}-{grp[0][0]}-{grp[0][1]}", "input_config": {"requests": {"requests": reqs}}}}, method="POST")
        jobs.append({"name": resp["name"], "model": model, "units": units, "state": resp["metadata"].get("state", "?")})
        jobs_path.write_text(json.dumps(jobs, indent=1))
        print(f"submitted {len(grp)} parts -> {resp['name']}")
        time.sleep(2)


@app.command()
def poll(work: Path, lang: Annotated[str, typer.Option()] = "en", revise: bool = False,
         wait: Annotated[int, typer.Option(help="seconds to keep polling")] = 0):
    root, run = work / f"translation-{lang}", work / "runs" / f"translate-{lang}"
    jobs_path = run / ("jobs-revise.json" if revise else "jobs.json")
    jobs = read_jobs(jobs_path)
    deadline = time.time() + wait
    while True:
        pending = 0
        for j in jobs:
            if j.get("state") in TERMINAL:
                continue
            try:
                st = call(j["name"])
            except (RuntimeError, ValueError) as exc:
                print(f"{j['name']}: {exc}; retried next poll")
                pending += 1
                continue
            j["state"] = st["metadata"].get("state", "?")
            if j["state"] in TERMINAL:
                harvest(j, st, work, lang, revise)
            else:
                pending += 1
            jobs_path.write_text(json.dumps(jobs, indent=1))
        if not pending or time.time() >= deadline:
            break
        time.sleep(30)
    keys = sorted({u["key"] for j in jobs for u in j["units"]})
    joined = join_sections(root, keys, work / "assembled", revise)
    print(f"{pending} batches still running; sections complete: {len(joined)}/{len(keys)}")


if __name__ == "__main__":
    app()
