#!/usr/bin/env python3
"""Judge a work's unknown words (``lexicon unknown``) through the Gemini Batch API.

Work-agnostic. The caller names the model (a paid route runs only on a job its
owner authorized, so there is no default):

    python3 -m exscriptor.gemini_judge submit works/<w> --model models/<name> --thinking low
    python3 -m exscriptor.gemini_judge poll works/<w>

``submit`` reads ``<work>/tmp/unknown.tsv`` (form, count, hint, context) and
sends the forms in requests of ``--chunk`` rows, with the brief of
``skills/transcription-qa/references/unknown-words.md`` (pass it with
``--brief``). ``poll`` harvests the answers into ``<work>/runs/judge/answers.tsv``
(form, verdict, correction, note) and, once every form has an answer, writes
``<work>/lexicon-verdicts.tsv`` rows for the settled ones. A form the model
cannot settle, or accepts although its hint says a print confusion makes it a
word (that needs a scan reading), goes to ``<work>/tmp/unsure.tsv`` for a read
of the print; a ``misread``, ``seam`` or ``leak`` is listed in
``<work>/tmp/to-fix.tsv`` with its correction, to be fixed in the page files.
"""
from __future__ import annotations

import csv
import json
import time
from pathlib import Path
from typing import Annotated

import typer

from exscriptor.gemini_batch_run import TERMINAL, call
from exscriptor.gemini_batch_translate import make_request

VERDICTS = ("misread", "seam", "leak", "genuine", "name", "foreign", "orthography", "unsure")
ACCEPT = ("genuine", "name", "foreign", "orthography")
PROTOCOL = """

# Answer format (mandatory)

The user message lists forms, one per line: `form<TAB>count<TAB>hint<TAB>context`.
Answer with exactly one line per form, in the same order, four TAB-separated fields:
`form<TAB>verdict<TAB>correction<TAB>note`. The verdict is one of: misread, seam, leak,
genuine, name, foreign, orthography, unsure. `correction` is the right form for misread,
seam and orthography, else empty. `note` is a few words. Write nothing else, no header,
no blank lines, never skip or merge a form. A rare but regular Latin inflection is
`genuine`; judge from the context, never from the form alone.
"""

app = typer.Typer(help=__doc__)


def read_rows(path: Path) -> list[list[str]]:
    rows = list(csv.reader(path.open(encoding="utf-8"), delimiter="\t", quoting=csv.QUOTE_NONE))[1:]
    return [(r + ["", "", "", ""])[:4] for r in rows if r]


def parse(text: str, forms: list[str]) -> dict[str, tuple[str, str, str]]:
    """{form: (verdict, correction, note)} for each answered form of this request."""
    out = {}
    for line in text.splitlines():
        f = (line.rstrip("\n").split("\t") + ["", "", "", ""])[:4]
        if f[0] in forms and f[1].strip() in VERDICTS and f[0] not in out:
            out[f[0]] = (f[1].strip(), f[2].strip(), f[3].strip().replace("\t", " "))
    return out


def user_text(rows: list[list[str]]) -> str:
    return "\n".join("\t".join(r).replace("\n", " ") for r in rows)


@app.command()
def submit(work: Path, model: Annotated[str, typer.Option(help='"models/<name>"; no default')],
           brief: Annotated[Path, typer.Option(help="the unknown-words brief")] = Path(
               "~/code/exscriptor/skills/transcription-qa/references/unknown-words.md").expanduser(),
           thinking: Annotated[str | None, typer.Option()] = None,
           chunk: int = 150, per_batch: int = 30):
    run = work / "runs" / "judge"
    run.mkdir(parents=True, exist_ok=True)
    jobs_path = run / "jobs.json"
    jobs = json.loads(jobs_path.read_text()) if jobs_path.is_file() else []
    answers = run / "answers.tsv"
    done = {l.split("\t")[0] for l in answers.read_text().splitlines()} if answers.is_file() else set()
    flying = {f for j in jobs if j.get("state") not in TERMINAL for u in j["units"] for f in u["forms"]}
    rows = [r for r in read_rows(work / "tmp" / "unknown.tsv") if r[0] not in done | flying]
    system = brief.read_text() + PROTOCOL
    parts = [rows[i:i + chunk] for i in range(0, len(rows), chunk)]
    print(f"{len(rows)} forms in {len(parts)} requests")
    for i in range(0, len(parts), per_batch):
        grp = parts[i:i + per_batch]
        units = [{"id": f"j{i + n}", "forms": [r[0] for r in g]} for n, g in enumerate(grp)]
        reqs = [make_request(system, user_text(g), thinking, u["id"]) for u, g in zip(units, grp)]
        resp = call(f"{model}:batchGenerateContent", {"batch": {
            "display_name": f"judge-{work.name}-{i}", "input_config": {"requests": {"requests": reqs}}}}, method="POST")
        jobs.append({"name": resp["name"], "model": model, "units": units, "state": resp["metadata"].get("state", "?")})
        jobs_path.write_text(json.dumps(jobs, indent=1))
        print(f"submitted {len(grp)} requests -> {resp['name']}")
        time.sleep(2)


def harvest(job: dict, st: dict, run: Path) -> None:
    items = ((st.get("response") or {}).get("inlinedResponses") or {}).get("inlinedResponses") or []
    by_key = {(it.get("metadata") or {}).get("key"): it for it in items}
    got = 0
    with (run / "answers.tsv").open("a", encoding="utf-8") as fh, (run / "usage.jsonl").open("a") as uh:
        for u in job["units"]:
            r = (by_key.get(u["id"]) or {}).get("response") or {}
            cand = (r.get("candidates") or [{}])[0]
            um = r.get("usageMetadata") or {}
            uh.write(json.dumps({"id": u["id"], "finish": cand.get("finishReason"), "prompt_tokens": um.get("promptTokenCount"),
                                 "candidates_tokens": um.get("candidatesTokenCount"), "thoughts_tokens": um.get("thoughtsTokenCount")}) + "\n")
            text = "".join(p.get("text", "") for p in (cand.get("content") or {}).get("parts", []) if not p.get("thought"))
            for form, (v, c, n) in parse(text, u["forms"]).items():
                fh.write(f"{form}\t{v}\t{c}\t{n}\n")
                got += 1
    print(f"  harvested {got} answers from {job['name']}")


def settle(work: Path) -> None:
    """Split the answers into the work's verdict file, the unsure list and the to-fix list."""
    run = work / "runs" / "judge"
    rows = {r[0]: r for r in read_rows(work / "tmp" / "unknown.tsv")}
    ans = {}
    for l in (run / "answers.tsv").read_text(encoding="utf-8").splitlines():
        f = (l.split("\t") + ["", "", "", ""])[:4]
        ans[f[0]] = f
    missing = [f for f in rows if f not in ans]
    keep, unsure, fix = [], [], []
    for f, a in ans.items():
        v, hint = a[1], rows.get(f, [f, "", "", ""])[2]
        if v == "unsure" or (v in ACCEPT and hint and not a[3].startswith("scan:")):
            unsure.append("\t".join([f, rows.get(f, [f, "", "", ""])[1], hint, rows.get(f, [f, "", "", ""])[3]]))
        else:
            keep.append("\t".join(a))
            if v in ("misread", "seam", "leak"):
                fix.append("\t".join(a))
    vp = work / "lexicon-verdicts.tsv"
    old = vp.read_text(encoding="utf-8") if vp.is_file() else ""
    have = {l.split("\t")[0] for l in old.splitlines()}
    vp.write_text(old + "".join(k + "\n" for k in keep if k.split("\t")[0] not in have), encoding="utf-8")
    (work / "tmp" / "unsure.tsv").write_text("form\tcount\thint\tcontext\n" + "".join(u + "\n" for u in unsure), encoding="utf-8")
    (work / "tmp" / "to-fix.tsv").write_text("form\tverdict\tcorrection\tnote\n" + "".join(x + "\n" for x in fix), encoding="utf-8")
    print(f"{len(keep)} verdicts written, {len(unsure)} unsure (tmp/unsure.tsv), {len(fix)} to fix (tmp/to-fix.tsv), {len(missing)} without an answer")


@app.command()
def poll(work: Path, wait: Annotated[int, typer.Option(help="seconds to keep polling")] = 0):
    run = work / "runs" / "judge"
    jobs_path = run / "jobs.json"
    jobs = json.loads(jobs_path.read_text())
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
                harvest(j, st, run)
            else:
                pending += 1
            jobs_path.write_text(json.dumps(jobs, indent=1))
        if not pending or time.time() >= deadline:
            break
        time.sleep(30)
    print(f"{pending} batches still running")
    if not pending:
        settle(work)


if __name__ == "__main__":
    app()
