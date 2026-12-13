#!/usr/bin/env python3
"""Submit pages to the native Gemini Batch API in chunks (work-agnostic).

Inline requests (image per page, ~1.2MB each) chunked at 15 pages per batch
(~18MB payload, safely under the 20MB inline limit). Each page = one request
keyed "pg-NNN". Pages whose transcription already exists in the run dir are
skipped, so re-running the script submits only the missing pages.

Measured 2026-08-31 (Bontempi 1676 print, gemini-3.7-flash): the batch
endpoint REJECTS `thinkingConfig` per request ("Request contains an invalid
argument" on every inlined response) while accepting `mediaResolution`.
Pass `--thinking` only when you know the model/endpoint pair supports it in
batch mode; leave it unset for the documented default behaviour.
For gemini-3.8-flash, explicitly use a supported thinking level: `low` is
the lowest. A legacy zero budget can be accepted while still generating
thinking tokens; do not treat it as disabled thinking for this model.

A page is written only when the model finished it (finishReason STOP). A page
cut by the token cap or withheld (RECITATION, SAFETY) goes to `<out>/rejected/`
with its reason, and the next run submits it again: resubmission follows the
page files, not the job list. A page that finished no request twice (two
non-STOP rows in `<out>/usage.jsonl`, no STOP) is left out: the provider's
refusal does not change with a third request, and another reader reads it.

Usage (the transcription prompt text is supplied by the caller):
  python3 -m exscriptor.gemini_batch_run \
      --pages 12-240 --images /tmp/edition_pages \
      --out runs/edition --jobs runs/edition/gbatch_jobs.json \
      --prompt-file prompt.txt --model models/<name>
"""
from __future__ import annotations

import base64, json, os, subprocess, sys, tempfile, time

import typer
from typing_extensions import Annotated
from pathlib import Path

from exscriptor.credentials import credential  # noqa: E402

# GEMINI_BASE points a worker at a protected local proxy that holds the key and the cap.
BASE = os.environ.get("GEMINI_BASE", "https://generativelanguage.googleapis.com/v1beta")
# No default model: a paid route runs only on a model named explicitly on the
# command line of a job the owner authorized.


def api_key() -> str:
    return credential("GEMINI_API_KEY")


def call(path: str, payload: dict | None = None, method: str | None = None, timeout: int = 300):
    """One Gemini API call, transported through `curl`.

    urllib and the google-genai SDK hang (or fail TLS) in several of the
    environments this library runs in, while curl works everywhere; the
    key travels in a header, never in argv or the URL.
    """
    if method is None:
        method = "POST" if payload is not None else "GET"
    url = f"{BASE}/{path}"
    body_path = None
    cmd = ["curl", "-sS", "--max-time", str(timeout),
           "-X", method, url, "-H", "@-", "-w", "\n%{http_code}"]
    if payload is not None:
        body_path = tempfile.mktemp(suffix=".json")
        with open(body_path, "wb") as fh:
            fh.write(json.dumps(payload).encode())
        cmd += ["-d", f"@{body_path}", "-H", "Content-Type: application/json"]
    proc = subprocess.run(cmd, input=f"x-goog-api-key: {api_key()}".encode(),
                          capture_output=True)
    if body_path:
        os.unlink(body_path)
    out = proc.stdout.decode(errors="replace")
    err = proc.stderr.decode(errors="replace").strip()
    head, _, code = out.rpartition("\n")
    status = code.strip()
    if proc.returncode != 0 or status != "200":
        detail = head[:300] or err[:300]
        if err and head[:300]:
            detail = f"{head[:300]} (curl stderr: {err[:150]})"
        prefix = "BILLING/QUOTA " if (status in ("402", "429") or "RESOURCE_EXHAUSTED" in head) else ""
        msg = f"{prefix}HTTP {status or '?'} {detail}".strip()
        print(msg)
        raise RuntimeError(msg)
    return json.loads(head)


RESOLUTIONS = {
    "default": None,
    "low": "MEDIA_RESOLUTION_LOW",
    "medium": "MEDIA_RESOLUTION_MEDIUM",
    "high": "MEDIA_RESOLUTION_HIGH",
}


def make_config(resolution: str = "high", thinking: str | None = None, *, model: str | None = None) -> dict:
    """generationConfig for a page request (work-agnostic knobs).

    Models support different thinking levels, and thinking tokens cost money.
    For models without a specific guard, None keeps the provider default.
    """
    if model and model.removeprefix("models/") == "gemini-3.8-flash" and thinking not in ("low", "medium", "high"):
        raise ValueError("Gemini 3.8 Flash requires explicit thinking low, medium, or high; off/minimal are unsupported")
    config: dict = {"maxOutputTokens": 24000, "temperature": 0}
    if RESOLUTIONS[resolution]:
        config["mediaResolution"] = RESOLUTIONS[resolution]
    if thinking == "off":  # legacy models that actually support a zero budget
        config["thinkingConfig"] = {"thinkingBudget": 0}
    elif thinking:
        config["thinkingConfig"] = {"thinkingLevel": thinking}
    return config


def make_request(num: int, images: Path, prompt: str,
                 resolution: str = "high", thinking: str | None = None,
                 key: bool = False) -> dict:
    jpeg = (images / f"pg-{num:03d}.jpg").read_bytes()
    req = {
        "contents": [{
            "role": "user",
            "parts": [
                {"text": prompt},
                {"inline_data": {"mime_type": "image/jpeg",
                                 "data": base64.b64encode(jpeg).decode()}},
            ],
        }],
        "generationConfig": make_config(resolution, thinking),
    }
    out = {"request": req}
    if key:
        out["metadata"] = {"key": f"pg-{num:03d}"}
    return out


# A page image smaller than this is a thumbnail, not a scan: on Brizeño's 94x159 leaves Gemini wrote
# fluent Latin that is on no page (2026-12-05). Refuse it rather than pay for an invention.
MIN_SIDE = 600


def jpeg_size(data: bytes) -> tuple[int, int] | None:
    """(width, height) from a JPEG's frame header; None if there is none."""
    i = 2
    while i + 9 < len(data):
        if data[i] != 0xFF:
            return None
        marker, length = data[i + 1], int.from_bytes(data[i + 2:i + 4], "big")
        if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
            return int.from_bytes(data[i + 7:i + 9], "big"), int.from_bytes(data[i + 5:i + 7], "big")
        i += 2 + length
    return None


def too_small(images: Path, pages: list[int], min_side: int = MIN_SIDE) -> list[str]:
    out = []
    for n in pages:
        f = images / f"pg-{n:03d}.jpg"
        size = jpeg_size(f.read_bytes()) if f.exists() else None
        if size and min(size) < min_side:
            out.append(f"pg-{n:03d} is {size[0]}x{size[1]}")
    return out


def submit(out: Path, images: Path, pages: list[int], chunk: int,
           jobs_path: Path, prompt: str, display_prefix: str = "digitize",
           resolution: str = "high", thinking: str | None = None,
           *, model: str):
    make_config(resolution, thinking, model=model)  # refuse unsupported settings before a paid request
    jobs = json.loads(jobs_path.read_text()) if jobs_path.is_file() else []
    # A page goes out unless its page file exists, a batch holding it is still running, or two
    # requests already ended without STOP: a page rejected at harvest (cut, blocked) has no file,
    # so a re-run resubmits it once, and then another reader takes it.
    from exscriptor.page_gate import unfinished  # page_gate imports this module lazily too
    in_flight = {n for j in jobs if j.get("state") not in TERMINAL for n in j["pages"]}
    given_up = {n for n, fin in unfinished(out).items() if len(fin) >= 2}
    todo = [n for n in pages if n not in in_flight and n not in given_up and not (out / f"pg-{n:03d}.md").exists()]
    if held := [n for n in pages if n in given_up and n not in in_flight and not (out / f"pg-{n:03d}.md").exists()]:
        print(f"not submitted again, another reader reads them from the scan: {', '.join(f'pg-{n:03d}' for n in held)}")
    if small := too_small(images, todo):
        raise SystemExit(f"REFUSED: {len(small)} page images are thumbnails, smaller than {MIN_SIDE}px on a side "
                         f"({', '.join(small[:10])}): a model invents text it cannot see. Fetch the full-size "
                         "leaves, or leave these pages out of --pages.")
    print(f"{len(todo)} pages to submit in {(len(todo)+chunk-1)//chunk} batches")
    for i in range(0, len(todo), chunk):
        grp = todo[i:i + chunk]
        reqs = [make_request(n, images, prompt, resolution, thinking, key=True) for n in grp]
        payload = {"batch": {"display_name": f"{display_prefix}-p{grp[0]}-{grp[-1]}",
                             "input_config": {"requests": {"requests": reqs}}}}
        resp = call(f"{model}:batchGenerateContent", payload, method="POST")
        name = resp["name"]
        rec = {"name": name, "model": model, "pages": grp, "first_page": grp[0],
               "state": resp["metadata"].get("state", "?")}
        jobs.append(rec)
        jobs_path.write_text(json.dumps(jobs, indent=1))
        print(f"submitted {grp[0]}-{grp[-1]} -> {name}")
        time.sleep(2)  # gentle on the API
    print(f"all submitted; job list at {jobs_path}")


TERMINAL = ("BATCH_STATE_SUCCEEDED", "BATCH_STATE_FAILED",
            "BATCH_STATE_CANCELLED", "BATCH_STATE_EXPIRED")


def poll_once(jobs_path: Path, out: Path) -> int:
    """One free status pass: harvest every batch that has finished, count those still running.

    Called by `poll` in its loop, and by `main` *before* submitting: a refused submit
    (a spent cap, a 429) must not cost the harvest of batches already in flight — tome
    VIII left 174 pages running unharvested because submit raised first.
    """
    jobs = json.loads(jobs_path.read_text())
    pending = [j for j in jobs if j.get("state") not in TERMINAL]
    still = []
    for j in pending:
        # A status check is a read: one 5xx or a truncated body says nothing about the
        # batch, which is still running or already finished. Tome VIII died mid-poll on
        # a single `HTTP 500 Failed to convert server response to JSON`, with forty
        # batches in flight and nothing wrong; the next poll harvests them.
        try:
            st = call(j["name"])
        except (RuntimeError, ValueError) as exc:
            print(f"{j['name']} ({j['pages'][0]}-{j['pages'][-1]}): {exc} — retried next poll")
            still.append(j)
            continue
        state = st["metadata"].get("state", "?")
        if state != j.get("state"):
            print(f"{j['name']} ({j['pages'][0]}-{j['pages'][-1]}): {state}")
            j["state"] = state
        if state in TERMINAL:
            harvest(j, st, out)
            jobs_path.write_text(json.dumps(jobs, indent=1))
        else:
            still.append(j)
    return len(still)


def poll(jobs_path: Path, out: Path, wait_s: int):
    deadline = time.time() + wait_s
    pending = poll_once(jobs_path, out)
    while pending and time.time() < deadline:
        time.sleep(30)
        pending = poll_once(jobs_path, out)
    if pending:
        print(f"{pending} batches still pending after wait")


def harvest(job: dict, st: dict, out: Path):
    out.mkdir(parents=True, exist_ok=True)
    inlined = (st.get("response") or {}).get("inlinedResponses") or {}
    items = inlined.get("inlinedResponses") or []
    def key_of(it):
        return (it.get("metadata") or {}).get("key") or it.get("key")
    by_key = {key_of(it): it for it in items if key_of(it)}
    got = 0
    usage_log = out / "usage.jsonl"
    for i, page in enumerate(job["pages"]):
        item = by_key.get(f"pg-{page:03d}") or (items[i] if i < len(items) else {})
        r = item.get("response") or {}
        err = item.get("error")
        if err or not r:
            print(f"  pg-{page}: ERROR {json.dumps(err or item)[:200]}")
            continue
        um = r.get("usageMetadata") or {}
        cand = (r.get("candidates") or [{}])[0]
        finish = cand.get("finishReason")
        usage_log.open("a").write(json.dumps({
            "page": page, "finish": finish,
            "prompt_tokens": um.get("promptTokenCount"),
            "candidates_tokens": um.get("candidatesTokenCount"),
            "total_tokens": um.get("totalTokenCount"),
            "thoughts_tokens": um.get("thoughtsTokenCount"),
            "model": r.get("modelVersion"),
        }) + "\n")
        parts = ((cand.get("content") or {}).get("parts")) or []
        text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
        if finish != "STOP":
            # MAX_TOKENS is a page cut short, RECITATION / SAFETY a page withheld: never a page file.
            print(f"  pg-{page}: REJECTED, finishReason {finish}")
            (out / "rejected").mkdir(exist_ok=True)
            (out / "rejected" / f"pg-{page:03d}.md").write_text(
                f"<!-- rejected: finishReason {finish} -->\n{text}\n", encoding="utf-8")
            continue
        target = out / f"pg-{page:03d}.md"
        if not target.exists() and text.strip():
            target.write_text(text + "\n", encoding="utf-8")
            got += 1
    print(f"  harvested {got} pages from {job['name']}")


def main(
    images: Annotated[Path, typer.Option(help="Directory of page images (pg-NNN.jpg)")],
    out: Annotated[Path, typer.Option(help="Output dir for per-page markdown")],
    jobs: Annotated[Path, typer.Option(help="Resumable job-list JSON")],
    prompt_file: Annotated[Path, typer.Option(help="File containing the transcription prompt text")],
    pages: Annotated[str | None, typer.Option(help='Pages to submit, e.g. "1-50,77" (omit to only poll)')] = None,
    chunk: Annotated[int, typer.Option(help="Pages per batch")] = 15,
    display_prefix: Annotated[str, typer.Option] = "digitize",
    resolution: Annotated[str, typer.Option(help="mediaResolution: high (measured best, 2026-11-23)|medium|low|default (the API's own)")] = "high",
    thinking: Annotated[str | None, typer.Option(help="Model-supported thinking level; required for Gemini 3.8 Flash")] = None,
    poll_wait: Annotated[int, typer.Option(help="Seconds to keep polling after submitting")] = 0,
    model: Annotated[str | None, typer.Option(help='Model resource name, e.g. "models/<name>". Required with --pages; there is no default')] = None,
):
    """Submit pages to the native Gemini Batch API, then optionally poll."""
    if pages and not model:
        raise typer.BadParameter("--model is required when submitting pages (no default model)",
                                 param_hint="--model")
    jobs.parent.mkdir(parents=True, exist_ok=True)
    prompt = prompt_file.read_text()

    if pages:
        todo = []
        for part in pages.split(","):
            if "-" in part:
                lo, hi = part.split("-")
                todo.extend(range(int(lo), int(hi) + 1))
            else:
                todo.append(int(part))
        # Harvest before submitting. A submit can be refused for reasons that say nothing
        # about the batches already running (a spent cap, a 429), and then the whole run
        # dies with finished pages unharvested — tome VIII left 174 of them. A status read
        # is free, and submit() skips pages held by a batch still in flight.
        if jobs.is_file():
            running = poll_once(jobs, out)
            if running:
                print(f"{running} batches in flight; harvested them before submitting")
        submit(out, images, todo, chunk, jobs, prompt, display_prefix, resolution, thinking,
               model=model)
    if poll_wait:
        poll(jobs, out, poll_wait)


app = typer.Typer()
app.command()(main)


if __name__ == "__main__":
    app()
