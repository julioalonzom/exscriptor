#!/usr/bin/env python3
"""Papercuts as data: every friction a run hits, with a way to reproduce it.

A papercut log in prose did its first job -- nothing was forgotten -- and
failed its second: a lesson promoted from it into a skill was never checked.
Was the new rule better, or only newer? Checking costs a benchmark, so nobody
checked, and a skill grows by accretion until its rules contradict.

The fix is to make verification cheap, and that starts at capture. An
incident records not only what went wrong but **where the right answer
already lives**: the adjudicated page file, the ledger verdict, the gate that
should have fired. Finished works are a labeled corpus; an incident is a
pointer into it. ``exscriptor.replay`` turns those pointers into fixtures and
re-runs only them.

Row fields (``papercuts.jsonl``, one JSON object per line):

  id        unique string ("pc-<date>-<n>")                         required
  ts        ISO timestamp                                           required
  work      work slug, when the incident belongs to one work        optional
  kind      gate-failure | blocked-call | overturn | alignment-flag |
            retry | tool-error | human                              required
  stage     scout | read | adjudicate | expand | assemble | translate |
            align | preflight | stage | other                        default "other"
  what      the observable, with command or page                     required
  why       the cause; empty means "cause not established"           optional
  fix       where the fix belongs: work-readme | house-style |
            skill:<name> | exscriptor:<module> | agents-md | harness  optional
  status    open | fixed-here | promoted | wontfix                   default "open"
  repro     {unit, page, block, input: [paths], expected: {path, start, end} |
             {ledger: id}, brief: path}                              optional
  signature normalized key for clustering (computed if absent)
  source    auto | human                                             default "human"
  count     times seen (auto incidents merge on signature)           default 1

An entry without ``why`` stays open: a symptom recorded as a cause is how a
hack gets promoted into a skill.

Usage:

    python3 -m exscriptor.incidents add works/w/papercuts.jsonl --kind gate-failure \
        --stage preflight --what "preflight: 3 stray asterisks in q12" --source auto
    python3 -m exscriptor.incidents list works/*/papercuts.jsonl --status open
    python3 -m exscriptor.incidents cluster works/*/papercuts.jsonl
    python3 -m exscriptor.incidents close works/w/papercuts.jsonl pc-... --status promoted --fix skill:schola-translate
    python3 -m exscriptor.incidents validate works/*/papercuts.jsonl
    python3 -m exscriptor.incidents from-ledger works/w     # errors caught late, from the ledger
"""
from __future__ import annotations

import datetime as dt
import fcntl
import json
import re
from collections import defaultdict
from pathlib import Path

import typer
from typing_extensions import Annotated

KINDS = {"gate-failure", "blocked-call", "overturn", "alignment-flag", "retry", "tool-error", "human"}
STAGES = {"scout", "read", "adjudicate", "expand", "assemble", "translate", "align", "preflight", "stage", "other"}
STATUSES = {"open", "fixed-here", "promoted", "wontfix"}
FIX_RE = re.compile(r"^(work-readme|house-style|agents-md|harness|skill:[\w.-]+|exscriptor:[\w.]+)$")


def signature(row: dict) -> str:
    """A clustering key: kind, stage, and the `what` with numbers, paths and quotes blanked."""
    what = row.get("what", "").lower()
    what = re.sub(r"[\"'«»“”].*?[\"'«»“”]", "‹q›", what)
    what = re.sub(r"\S*/\S*", "‹path›", what)
    what = re.sub(r"\d+", "N", what)
    what = re.sub(r"\s+", " ", what).strip()[:120]
    return f"{row.get('kind')}|{row.get('stage', 'other')}|{what}"


def read(path: Path) -> list[dict]:
    if not path.exists():
        return []
    rows = []
    for n, line in enumerate(path.read_text().splitlines(), 1):
        if line.strip():
            row = json.loads(line)
            row.setdefault("_file", str(path))
            row.setdefault("_line", n)
            rows.append(row)
    return rows


def _write(path: Path, rows: list[dict]) -> None:
    clean = [{k: v for k, v in r.items() if not k.startswith("_")} for r in rows]
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in clean))


def problems(row: dict) -> list[str]:
    out = []
    for f in ("id", "ts", "kind", "what"):
        if not row.get(f):
            out.append(f"missing {f}")
    if row.get("kind") and row["kind"] not in KINDS:
        out.append(f"kind {row['kind']!r} not in {sorted(KINDS)}")
    if row.get("stage", "other") not in STAGES:
        out.append(f"stage {row['stage']!r} not in {sorted(STAGES)}")
    status = row.get("status", "open")
    if status not in STATUSES:
        out.append(f"status {status!r} not in {sorted(STATUSES)}")
    if row.get("fix") and not FIX_RE.match(row["fix"]):
        out.append(f"fix {row['fix']!r} is not a routing target: one of work-readme, house-style, "
                   "skill:<name>, exscriptor:<module>, agents-md, harness (the prose goes in --why)")
    if status in ("fixed-here", "promoted") and not row.get("why"):
        out.append("closed without a cause (why)")
    if status == "promoted" and not row.get("fix"):
        out.append("promoted without a fix target")
    return out


def add(path: Path, row: dict) -> dict:
    """Append ``row``; an auto incident whose signature is already open bumps its count.

    Holds an advisory file lock on ``path`` so parallel callers never mint duplicate ids."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+", encoding="utf-8") as lock_fh:
        fcntl.flock(lock_fh.fileno(), fcntl.LOCK_EX)
        try:
            rows = read(path)
            row = {k: v for k, v in row.items() if v not in (None, "", [], {})}
            row.setdefault("ts", dt.datetime.now().isoformat(timespec="seconds"))
            row.setdefault("status", "open")
            row.setdefault("source", "human")
            row["signature"] = row.get("signature") or signature(row)
            if row["source"] == "auto":
                for r in rows:
                    if r.get("signature") == row["signature"] and r.get("status", "open") == "open":
                        r["count"] = r.get("count", 1) + 1
                        r["last_ts"] = row["ts"]
                        _write(path, rows)
                        return r
            if "id" not in row:
                day = row["ts"][:10]
                prefix = f"pc-{day}-"
                existing = {r.get("id") for r in rows}
                n = sum(1 for r in rows if str(r.get("id") or "").startswith(prefix)) + 1
                while f"{prefix}{n}" in existing:
                    n += 1
                row["id"] = f"{prefix}{n}"
            bad = problems(row)
            if bad:
                raise ValueError("; ".join(bad))
            lock_fh.seek(0, 2)
            lock_fh.write(json.dumps(row, ensure_ascii=False) + "\n")
            lock_fh.flush()
            return row
        finally:
            fcntl.flock(lock_fh.fileno(), fcntl.LOCK_UN)


def cluster(rows: list[dict], status: str | None = "open") -> list[dict]:
    """Group incidents by signature across files; the biggest clusters first."""
    groups: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        if status and r.get("status", "open") != status:
            continue
        groups[r.get("signature") or signature(r)].append(r)
    out = []
    for sig, rs in groups.items():
        works = sorted({r.get("work") or Path(r["_file"]).parent.name for r in rs if r.get("work") or r.get("_file")})
        out.append({
            "signature": sig,
            "count": sum(r.get("count", 1) for r in rs),
            "works": works,
            "ids": [r.get("id") or "(missing-id)" for r in rs],
            "fix": sorted({r["fix"] for r in rs if r.get("fix")}),
            "with_cause": sum(1 for r in rs if r.get("why")),
            "with_repro": sum(1 for r in rs if r.get("repro")),
            "example": rs[0].get("what"),
        })
    out.sort(key=lambda c: (-len(c["works"]), -c["count"]))
    return out


def from_ledger(work: Path, root: Path | None = None) -> list[dict]:
    """Incidents for errors caught late: a correction raised after reading and adjudication
    (at preflight, by a translator or reviser, in an audit) means the error got through them."""
    from exscriptor import replay  # replay imports this module
    root = root or Path(".").absolute()
    lp = work / "ledger.jsonl"
    rows = [json.loads(l) for l in lp.read_text().splitlines() if l.strip()] if lp.exists() else []
    out = []
    for r in rows:
        by = (r.get("raised_by") or "").lower()
        if r.get("verdict") not in ("corrected", "editorial-note") or not any(k in by for k in replay.LATE):
            continue
        stage = ("preflight" if "preflight" in by else "translate" if ("translator" in by or "reviser" in by)
                 else "other")
        row = {"id": f"ledger:{work.name}:{r['id']}", "kind": "overturn", "stage": stage, "work": work.name,
               "source": "auto",
               "what": f"{r.get('category')} caught late by {r.get('raised_by')}: "
                       f"« {r.get('quoted', '')[:80]} » -> « {(r.get('final') or '')[:80]} » ({r.get('unit')})",
               "evidence": r.get("evidence")}
        loc = replay.page_of(work, r.get("unit", ""))
        good = replay.correct_text(r)
        rel = lambda p: str(p.relative_to(root)) if p.is_relative_to(root) else str(p)
        if loc and good:
            n, f = loc
            anchors = replay.site_anchors(f.read_text(), good)
            row["repro"] = {"work": rel(work), "page": n, "ledger": r["id"],
                            **({"expected": {"path": rel(f), **anchors}} if anchors else {})}
        else:
            row["repro"] = {"work": rel(work), "unit": r.get("unit"), "ledger": r["id"]}
        out.append(row)
    return out


def import_rows(path: Path, rows: list[dict]) -> int:
    """Append rows whose id is not yet in ``path``; returns how many were new."""
    have = {r.get("id") for r in read(path)}
    new = [r for r in rows if r["id"] not in have]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as f:
        for r in new:
            r.setdefault("ts", dt.datetime.now().isoformat(timespec="seconds"))
            r.setdefault("status", "open")
            r["signature"] = r.get("signature") or signature(r)
            bad = problems(r)
            if bad:
                raise ValueError(f"{r['id']}: {'; '.join(bad)}")
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    return len(new)


app = typer.Typer(add_completion=False, help="Papercuts as data: capture, cluster, close.")


@app.command("add")
def add_cmd(
    path: Annotated[Path, typer.Argument(help="papercuts.jsonl")],
    kind: Annotated[str, typer.Option(help=f"One of {', '.join(sorted(KINDS))}")],
    what: Annotated[str, typer.Option()],
    stage: Annotated[str, typer.Option()] = "other",
    why: Annotated[str, typer.Option()] = None,
    fix: Annotated[str, typer.Option(help="Routing target: work-readme, house-style, skill:<name>, exscriptor:<module>, agents-md, harness")] = None,
    work: Annotated[str, typer.Option()] = None,
    source: Annotated[str, typer.Option()] = "human",
    repro: Annotated[str, typer.Option(help="JSON object")] = None,
):
    """Append an incident (auto incidents merge with an open one of the same signature)."""
    row = {"kind": kind, "what": what, "stage": stage, "why": why, "fix": fix, "work": work,
           "source": source, "repro": json.loads(repro) if repro else None}
    try:
        out = add(path, row)
    except ValueError as e:
        raise typer.BadParameter(str(e))
    print(json.dumps({k: v for k, v in out.items() if not k.startswith("_")}, ensure_ascii=False))


@app.command("list")
def list_cmd(
    paths: Annotated[list[Path], typer.Argument()],
    status: Annotated[str, typer.Option()] = None,
    as_json: Annotated[bool, typer.Option("--json")] = False,
):
    rows = [r for p in paths for r in read(p) if not status or r.get("status", "open") == status]
    if as_json:
        print(json.dumps([{k: v for k, v in r.items() if not k.startswith("_")} for r in rows], ensure_ascii=False, indent=1))
        return
    for r in rows:
        cause = "" if r.get("why") else "  [cause not established]"
        print(f"{r['id']:16s} {r.get('status', 'open'):10s} {r['kind']:14s} x{r.get('count', 1):<3d} {r['what'][:90]}{cause}")


@app.command("cluster")
def cluster_cmd(
    paths: Annotated[list[Path], typer.Argument()],
    status: Annotated[str, typer.Option()] = "open",
    as_json: Annotated[bool, typer.Option("--json")] = False,
):
    """Group incidents across works: a cluster seen in several works is a candidate rule."""
    cl = cluster([r for p in paths for r in read(p)], status)
    if as_json:
        print(json.dumps(cl, ensure_ascii=False, indent=1))
        return
    for c in cl:
        print(f"x{c['count']:<3d} works={len(c['works'])} cause={c['with_cause']}/{len(c['ids'])} "
              f"repro={c['with_repro']}/{len(c['ids'])}  {c['example'][:80]}")


@app.command("close")
def close_cmd(
    path: Annotated[Path, typer.Argument()],
    incident_id: Annotated[str, typer.Argument()],
    status: Annotated[str, typer.Option()],
    why: Annotated[str, typer.Option()] = None,
    fix: Annotated[str, typer.Option()] = None,
    evidence: Annotated[str, typer.Option(help="e.g. the replay comparison that verified the fix")] = None,
):
    rows = read(path)
    hit = [r for r in rows if r.get("id") == incident_id]
    if not hit:
        raise typer.BadParameter(f"no incident {incident_id} in {path}")
    r = hit[0]
    r["status"] = status
    for k, v in (("why", why), ("fix", fix), ("evidence", evidence)):
        if v:
            r[k] = v
    bad = problems(r)
    if bad:
        raise typer.BadParameter("; ".join(bad))
    _write(path, rows)


@app.command("from-ledger")
def from_ledger_cmd(
    works: Annotated[list[Path], typer.Argument()],
    root: Annotated[Path, typer.Option()] = Path("."),
):
    """Record errors caught late (ledger corrections raised after reading) in each work's papercuts.jsonl."""
    for w in works:
        n = import_rows(w / "papercuts.jsonl", from_ledger(w.absolute(), root.absolute()))
        print(f"{w}: {n} new incident(s)")


@app.command("validate")
def validate_cmd(paths: Annotated[list[Path], typer.Argument()]):
    n = 0
    for p in paths:
        for r in read(p):
            for msg in problems(r):
                n += 1
                print(f"{p}:{r['_line']}: {r.get('id', '?')}: {msg}")
    raise typer.Exit(1 if n else 0)


if __name__ == "__main__":
    app()
