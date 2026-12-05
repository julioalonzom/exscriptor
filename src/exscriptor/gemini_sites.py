#!/usr/bin/env python3
"""Blind-read flagged sites through the Gemini Batch API (work-agnostic).

Input: a sites.jsonl as `shared misreading-sites` + `shared crop` write it
(each row: id, unit, context with the site as `[…]`, crop, optional zoom).
One request per site: the crop, its zoom, and a prompt that names neither
form, only the neighbouring words. Readings land in <out>/readings.jsonl,
one row per site id; a re-run skips ids already read.

Usage (paid route: only on a job the owner authorized):
  python3 -m exscriptor.gemini_sites --sites sites.jsonl --out runs/sites \
      --model models/<name> --poll-wait 3600

With --adjudicate --per-page N, up to N sites of one page share one request (the page image and the
instructions are sent once); readings still land one row per site id.
"""
from __future__ import annotations

import base64, json, time
from pathlib import Path

import typer
from typing_extensions import Annotated

from exscriptor.gemini_batch_run import call, make_config

PROMPT = """{images}

Find the passage that reads, in modernized spelling:
  {context}
The gap […] is ONE printed word (it may be split by a line-end hyphen; then give both parts joined, with the hyphen).

Transcribe that word exactly as printed, without the punctuation around it, letter by letter: long s as ſ, æ and œ as printed, accents and abbreviation marks as printed (a nasal bar as a tilde over the vowel, q; for -que), u and v as printed. Do not correct the printer, do not modernize, do not guess from the sense: if a letter is unclear, give the letter you see and say so in note.

If the passage is not in the images, set word to "" and found to false."""

# The second pass, for the sites the blind reading left open: both readings and the page file's own
# line are shown, because the place is often a marginal note beside body text and a model shown only
# the note's words reads the body (Leonine s0040). Choose a thinking level supported by the model.
ADJUDICATE = """{images}

Two witnesses disagree about one place on this page. Settle it on the print.

The passage, in modernized spelling: {context}
The transcription's line holding the place (markup: ^[⟦M⟧ …] is a marginal note at its reference mark, ^[…] a footnote, **…** a heading):
  {line}
Reading A (the transcription): {a}
Reading B ({b_from}): {b}

As word, give the disputed text exactly as printed, letter for letter, covering the same words as reading A. Read the place where reading A sits in the transcription's line: if it is in a marginal note, read the note, not the body text beside it. Do not correct the printer and do not judge by the sense: the print is the only authority. If the print there cannot be read, set confidence to "low" and say in note what you see. If the passage is not in the images, set found to false."""
ADJ = "#adj"  # an adjudication request carries this on its key

# Several sites of one page in one request: the page is sent once, so the page image and the shared
# instructions are paid once per page, not once per site. No crops: the reader finds each place by
# its words, as it does for a site resent with its whole page.
ADJUDICATE_PAGE = """This image is one whole page of a Latin book printed {printed}.

{n} places on it are disputed between two witnesses. Settle each on the print. For each place you are given
its words in modernized spelling, the transcription's line (markup: ^[⟦M⟧ …] is a marginal note at its reference mark,
^[…] a footnote, **…** a heading), reading A (the transcription) and reading B ({b_from}).

{sites}

For each place answer with its id and, as word, the disputed text exactly as printed, letter for letter, covering the
same words as reading A. Read the place where reading A sits in the transcription's line: if it is in a marginal note,
read the note, not the body text beside it. Do not correct the printer and do not judge by the sense: the print is the
only authority. If the print there cannot be read, set confidence to "low" and say in note what you see. If the place is
not on the page, set found to false. Answer every id, in order."""
SITE_BLOCK = """[{id}]
passage: {context}
line: {line}
A: {a}
B: {b}"""
MULTI = "#multi"  # a request for several sites of one page: its key is the ids joined by "+", then this

# The print is described, never assumed: a 19th-century print described as 17th-century invites
# long s and abbreviation marks that are not there.
PRINTED = "in the 17th century"
STRIP = ("These images are from one page of a Latin book printed {printed}: "
         "a strip of the page, then an enlargement of the same place.")
PAGE = "This image is one whole page of a Latin book printed {printed}."
WIDE = "#page"  # a site resent with its whole page carries this on its key

# Thinking counts against the output limit: at 2000, 4 of 24 answers were cut mid-JSON (Hurtado pilot 3).
# Thinking is most of the cost: on 8 hard sites `low` thought ~480 tokens a site against ~1400 by
# default, with the same readings; the batch endpoint refuses `minimal` (2026-11-01).
MAX_OUTPUT = 8192

SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "found": {"type": "BOOLEAN"},
        "word": {"type": "STRING"},
        "printed_line": {"type": "STRING", "description": "the whole printed line holding the word, as printed"},
        "confidence": {"type": "STRING", "enum": ["high", "medium", "low"]},
        "note": {"type": "STRING"},
    },
    "required": ["found", "word", "printed_line", "confidence", "note"],
}


MULTI_SCHEMA = {
    "type": "ARRAY",
    "items": {
        "type": "OBJECT",
        "properties": {
            "id": {"type": "STRING"},
            "found": {"type": "BOOLEAN"},
            "word": {"type": "STRING"},
            "confidence": {"type": "STRING", "enum": ["high", "medium", "low"]},
            "note": {"type": "STRING"},
        },
        "required": ["id", "found", "word", "confidence", "note"],
    },
}


def image_part(path: Path) -> dict:
    mime = "image/png" if path.suffix.lower() == ".png" else "image/jpeg"
    return {"inline_data": {"mime_type": mime, "data": base64.b64encode(path.read_bytes()).decode()}}


PAGE_SIDE = 3072  # a reading render is ~12 MB; the batch payload must stay under 20 MB


def page_part(path: Path) -> dict:
    """The whole page, downscaled for the payload: the model sees it at its own resolution anyway."""
    import io
    from PIL import Image
    im = Image.open(path).convert("RGB")
    im.thumbnail((PAGE_SIDE, PAGE_SIDE), Image.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=90)
    return {"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(buf.getvalue()).decode()}}


def make_site_request(site: dict, prompt: str = PROMPT, thinking: str | None = None, wide: bool = False,
                      printed: str = PRINTED, adjudicate: bool = False) -> dict:
    """The site's crop and zoom; or, ``wide``, its whole page, where the reader finds the passage.
    ``adjudicate``: both readings and the page file's line, with the crop and the whole page."""
    if adjudicate:
        text = ADJUDICATE.format(images=STRIP.format(printed=printed) + " The last image is the whole page.",
                                 context=site["context"], line=site.get("line") or site["a"], a=site["a"], b=site.get("b") or "",
                                 b_from=site.get("b_from") or "the OCR layer, often garbled; it mixes marginal notes into the text")
        parts = [{"text": text}] + [image_part(Path(site[k])) for k in ("crop", "zoom") if site.get(k)]
        if site.get("page"):
            parts.append(page_part(Path(site["page"])))
    elif wide:
        parts = [{"text": prompt.format(context=site["context"], images=PAGE.format(printed=printed))}, page_part(Path(site["page"]))]
    else:
        parts = [{"text": prompt.format(context=site["context"], images=STRIP.format(printed=printed))}, image_part(Path(site["crop"]))]
        if site.get("zoom"):
            parts.append(image_part(Path(site["zoom"])))
    config = make_config(thinking=thinking) | {"responseMimeType": "application/json", "responseSchema": SCHEMA,
                              "maxOutputTokens": MAX_OUTPUT}
    return {"metadata": {"key": site["id"] + (ADJ if adjudicate else WIDE if wide else "")},
            "request": {"contents": [{"role": "user", "parts": parts}], "generationConfig": config}}


def make_page_request(sites: list[dict], thinking: str | None = None, printed: str = PRINTED) -> dict:
    """One adjudication request for several sites of one page: the whole page once, then each site's
    passage, line and both readings. The key is the site ids joined by "+", then ``#multi``."""
    if len({s.get("page") for s in sites}) != 1 or not sites[0].get("page"):
        raise ValueError("a per-page request needs sites that share one page image")
    blocks = "\n\n".join(SITE_BLOCK.format(id=s["id"], context=s["context"], line=s.get("line") or s["a"], a=s["a"],
                                            b=s.get("b") or "") for s in sites)
    b_from = sites[0].get("b_from") or "the OCR layer, often garbled; it mixes marginal notes into the text"
    text = ADJUDICATE_PAGE.format(printed=printed, n=len(sites), sites=blocks, b_from=b_from)
    config = make_config(thinking=thinking) | {"responseMimeType": "application/json", "responseSchema": MULTI_SCHEMA,
                              "maxOutputTokens": MAX_OUTPUT}
    parts = [{"text": text}, page_part(Path(sites[0]["page"]))]
    return {"metadata": {"key": "+".join(s["id"] for s in sites) + MULTI},
            "request": {"contents": [{"role": "user", "parts": parts}], "generationConfig": config}}


def read_rows(path: Path) -> list[dict]:
    return [json.loads(l) for l in path.read_text().splitlines() if l.strip()] if path.is_file() else []


def _ids(key: str) -> list[str]:
    """The site ids a request key stands for."""
    if key.endswith(MULTI):
        return key.removesuffix(MULTI).split("+")
    return [key.removesuffix(WIDE).removesuffix(ADJ)]


def submit(sites: list[dict], out: Path, model: str, chunk: int, thinking: str | None = None,
           wide: frozenset[str] = frozenset(), printed: str = PRINTED, adjudicate: bool = False,
           per_page: int = 0):
    make_config(thinking=thinking, model=model)  # validate before submitting any paid batch
    jobs_path = out / "jobs.json"
    jobs = json.loads(jobs_path.read_text()) if jobs_path.is_file() else []
    pending = {i for j in jobs if not j.get("harvested") for k in j["ids"] for i in _ids(k)}
    latest = {r["id"]: r for r in read_rows(out / "readings.jsonl")}
    todo = []
    for s in sites:
        r = latest.get(s["id"])
        if s["id"] in pending:
            continue
        if adjudicate:
            if r is None or "error" in r:
                todo.append((s, False))
            continue
        if s["id"] in wide and not (r or {}).get("wide") and s.get("page"):
            todo.append((s, True))  # read on another line (preflight says so): the whole page
            continue
        if r is None or "error" in r:  # unread, cut or unparsed, or of a failed batch
            if s.get("crop") or s.get("page"):
                todo.append((s, not s.get("crop")))
        elif not r.get("found") and not r.get("wide") and s.get("page"):
            todo.append((s, True))  # not in the crop: once more, with the whole page
    if per_page and adjudicate:
        # up to ``per_page`` sites of one page per request; a site with no page image stays a request of its own
        by_page: dict[str, list] = {}
        singles = []
        for s, w in todo:
            (by_page.setdefault(s["page"], []) if s.get("page") else singles).append((s, w))
        units = [("page", [x[0] for x in g[i:i + per_page]]) for g in by_page.values() for i in range(0, len(g), per_page)]
        units += [("site", [s]) for s, _ in singles]
    else:
        units = [("site", [s]) if not w else ("wide", [s]) for s, w in todo]
    for i in range(0, len(units), chunk):
        grp = units[i:i + chunk]
        reqs = [make_page_request(g, thinking=thinking, printed=printed) if kind == "page"
                else make_site_request(g[0], thinking=thinking, wide=kind == "wide", printed=printed, adjudicate=adjudicate)
                for kind, g in grp]
        first, last = grp[0][1][0]["id"], grp[-1][1][-1]["id"]
        payload = {"batch": {"display_name": f"sites-{first}-{last}",
                             "input_config": {"requests": {"requests": reqs}}}}
        resp = call(f"{model}:batchGenerateContent", payload, method="POST")
        jobs.append({"name": resp["name"], "model": model, "ids": [q["metadata"]["key"] for q in reqs], "state": "?"})
        jobs_path.write_text(json.dumps(jobs, indent=1))
        print(f"submitted {first}-{last} -> {resp['name']}")


def harvest(st: dict, sites: dict, out: Path, ids: list[str] = ()) -> int:
    items = ((st.get("response") or {}).get("inlinedResponses") or {}).get("inlinedResponses") or []
    got = 0
    with (out / "readings.jsonl").open("a") as fh:
        for n, it in enumerate(items):
            r = it.get("response") or {}
            key = (it.get("metadata") or {}).get("key") or it.get("key") or (ids[n] if n < len(ids) else None)
            parts = (((r.get("candidates") or [{}])[0].get("content") or {}).get("parts")) or []
            text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
            try:
                reading = json.loads(text)
            except ValueError:
                reading = {"error": it.get("error") or text[:300]}
            finish = (r.get("candidates") or [{}])[0].get("finishReason")
            if finish and finish != "STOP":
                reading = {"error": f"finishReason {finish}"}
            if key and key.endswith(MULTI):
                ids_ = _ids(key)
                whole = reading  # a list of answers, or {"error": …} when the request failed or was cut
                by_id = {x.get("id"): x for x in whole if isinstance(x, dict)} if isinstance(whole, list) else {}
                err = whole.get("error") if isinstance(whole, dict) else None
                usage = r.get("usageMetadata") or {}
                share = {k: round(v / len(ids_)) if isinstance(v, (int, float)) else v for k, v in usage.items()}
                for sid in ids_:
                    one = by_id.get(sid)
                    one = {k: v for k, v in one.items() if k != "id"} if one else {"error": err or "missing from the page's answer"}
                    site = sites.get(sid, {})
                    fh.write(json.dumps({"id": sid, "unit": site.get("unit"), "edition": site.get("a"), "near": site.get("b"),
                                         "context": site.get("context"), **one, "adjudicated": True, "multi": len(ids_),
                                         "usage": share, "model": r.get("modelVersion")}, ensure_ascii=False) + "\n")
                    got += 1
                continue
            wide, adj = bool(key) and key.endswith(WIDE), bool(key) and key.endswith(ADJ)
            key = key.removesuffix(WIDE).removesuffix(ADJ) if key else key
            site = sites.get(key, {})
            fh.write(json.dumps({"id": key, "unit": site.get("unit"), "edition": site.get("a"),
                                 "near": site.get("b"), "context": site.get("context"), **reading, **({"wide": True} if wide else {}), **({"adjudicated": True} if adj else {}),
                                 "usage": r.get("usageMetadata"), "model": r.get("modelVersion")},
                                ensure_ascii=False) + "\n")
            got += 1
    return got


def poll(sites: list[dict], out: Path, wait_s: int):
    jobs_path = out / "jobs.json"
    jobs = json.loads(jobs_path.read_text())
    by_id = {s["id"]: s for s in sites}
    deadline = time.time() + wait_s
    while True:
        pending = [j for j in jobs if not j.get("harvested")]
        for j in pending:
            st = call(j["name"])
            j["state"] = st["metadata"].get("state", "?")
            if j["state"] == "BATCH_STATE_SUCCEEDED":
                print(f"{j['name']}: {harvest(st, by_id, out, j['ids'])} readings")
                j["harvested"] = True
            elif j["state"] in ("BATCH_STATE_FAILED", "BATCH_STATE_CANCELLED", "BATCH_STATE_EXPIRED"):
                print(f"{j['name']}: {j['state']}")
                j["harvested"] = True
        jobs_path.write_text(json.dumps(jobs, indent=1))
        if not [j for j in jobs if not j.get("harvested")] or time.time() >= deadline:
            break
        time.sleep(30)
    left = [j["name"] for j in jobs if not j.get("harvested")]
    print(f"{len(left)} batches still pending" if left else "all harvested")


def main(
    sites: Annotated[Path, typer.Option(help="sites.jsonl with context, crop and zoom per site")],
    out: Annotated[Path, typer.Option(help="Run dir: jobs.json and readings.jsonl")],
    model: Annotated[str | None, typer.Option(help='"models/<name>"; required to submit, no default')] = None,
    chunk: Annotated[int, typer.Option(help="Sites per batch (inline payload stays under 20MB)")] = 12,
    poll_wait: Annotated[int, typer.Option(help="Seconds to keep polling")] = 0,
    thinking: Annotated[str | None, typer.Option(help="Model-supported thinking level; required for Gemini 3.8 Flash")] = None,
    wide: Annotated[list[str], typer.Option(help="Site id to resend with its whole page (repeatable)")] = [],
    printed: Annotated[str, typer.Option(help='Where/when the book was printed, e.g. "in Rome in 1889"')] = PRINTED,
    adjudicate: Annotated[bool, typer.Option(help="Second pass: show both readings and the line (rows from collate site-rows --a-dir)")] = False,
    per_page: Annotated[int, typer.Option(help="With --adjudicate: up to this many sites of one page per request "
                                                "(the page image is sent once); 0 = one request per site")] = 0,
):
    """Submit the sites not yet read, then optionally poll and harvest."""
    rows = read_rows(sites)
    out.mkdir(parents=True, exist_ok=True)
    if model:
        submit(rows, out, model, chunk, thinking, frozenset(wide), printed, adjudicate, per_page)
    if poll_wait:
        poll(rows, out, poll_wait)


app = typer.Typer()
app.command()(main)

if __name__ == "__main__":
    app()
