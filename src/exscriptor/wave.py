"""Join per-work manifests into a few wave batches, and stage them in order.

A corpus-wide pass (a reference scheme over every work of an author, say) builds one
manifest per work, and each passes its own preflight; so do new works (``create``), which ride whole. The editor approves a handful of
waves, not one batch per work:

    python3 -m exscriptor.wave join <work>/manifests/x-*.json --out <work> --stem x-wave \\
        --title "…" --summary "…"
    python3 -m exscriptor.wave stage <work> --stem x-wave

``join`` writes ``<work>/manifests/<stem>-N.json``, each wave's alignment reports
(``<work>/alignment/<stem>-N[.<lang>].json``) and the plan ``<stem>.waves.json``, and adds
each work's waived findings to ``<work>/preflight-waivers.json``. Nothing is re-screened:
in a batch of several works a section's key is « <work slug>/<key> »
(``ledger.per_work``), so each work's report and waivers are carried over qualified, and
every reading keeps its disposition. A work must pass its own preflight on its current
bytes first.

The platform sets three limits, and a wave that passes every offline gate can still
break one:

- A request is cut at 100 s (Cloudflare), and /validate takes about 4 s a work and
  grows with size: 26 small works (4 MB) ran 115 s. A wave holds at most ``--max-works``
  works and ``--max-mb`` MB.
- A work's change report holds 300 lines, and every deleted text is a line. A work
  that deletes more is split into parts: the first carries everything but the excess
  deletions (so the work is whole once it is approved), the later parts only delete.
  Part k rides in wave k + 1; each wave is staged after every earlier wave on its works.
- Two sections under the root may not share a slug. A builder that replaces a live
  container (« book-1 ») reuses it (``update_section`` + ``put_text``) rather than adding
  a second one; that is the builder's to do, not this module's.

``stage`` runs preflight (online) and the submit command on each wave in order, with
``--after-batch-id`` for every earlier wave sharing a work, and stops at the first that
does not stage cleanly.
"""
from __future__ import annotations

import hashlib
import json
import re
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Optional

import typer
from typing_extensions import Annotated

from exscriptor.preflight import default_work_dir

app = typer.Typer(add_completion=False)

REPORT_LINES = 290  # of the platform's 300 a work (MAX_CHANGE_LINES), for its other lines


def cost(op: dict) -> int:
    """Lines a deletion takes in the change report: the section and each of its texts."""
    return 1 + len(op.get("expected_text_ids") or []) if op.get("op") == "delete_section" else 0


def new_lines(op: dict) -> int:
    """Lines anything else takes, roughly: a section and each of its texts, or one."""
    if op.get("op") == "delete_section":
        return 0
    sections = op.get("sections")
    if isinstance(sections, list):
        return sum(1 + len(s.get("texts") or []) for s in sections)
    return 1


def parts(ops: list[dict], lines: int = REPORT_LINES) -> list[list[dict]]:
    """A work's operations as parts that each fit one change report.

    The first part keeps every operation in its order, less the deletions that do not
    fit; the rest hold those deletions, in their order (children before parents, as the
    builder wrote them)."""
    room = lines - sum(new_lines(o) for o in ops)
    keep, later, cur, used = [], [], [], 0
    for o in ops:
        c = cost(o)
        if not c or (not later and not cur and c <= room):
            keep.append(o)
            room -= c
            continue
        if cur and used + c > lines:
            later.append(cur)
            cur, used = [], 0
        cur.append(o)
        used += c
    if cur:
        later.append(cur)
    return [keep] + later


def size_mb(obj) -> float:
    return len(json.dumps(obj, ensure_ascii=False).encode()) / 1e6


def plan(works: dict[str, dict], split: dict[str, list], max_works: int, max_mb: float) -> list[list[tuple[str, int]]]:
    """Waves of (slug, part): the split works' first parts lead, then the rest in waves under the caps;
    part k of a split work rides in wave k + 1."""
    big = [s for s in works if len(split[s]) > 1]
    # wave i (from 1) also carries part i of each split work: those count against its cap
    # ponytail: assumes the split works all lead in wave 0; more of them than max_works overfills a later wave
    riders = lambda i: sum(1 for s in big if len(split[s]) > i) if i else 0
    waves: list[list[tuple[str, int]]] = []
    cur, mb = [], 0.0
    for s in big + [s for s in works if s not in big]:
        if cur and (len(cur) + riders(len(waves)) >= max_works or mb + size_mb(split[s][0]) > max_mb
                    or (s not in big and cur[-1][0] in big)):
            waves.append(cur)
            cur, mb = [], 0.0
        cur.append((s, 0))
        mb += size_mb(split[s][0])
    if cur:
        waves.append(cur)
    first_of = {s: next(i for i, w in enumerate(waves) if (s, 0) in w) for s in big}
    for s in big:
        for k in range(1, len(split[s])):
            i = first_of[s] + k
            while i >= len(waves):
                waves.append([])
            waves[i].append((s, k))
    return waves


def reports(manifest: Path) -> list[Path]:
    """A manifest's alignment reports: <work>/alignment/<stem>.json and <stem>.<lang>.json."""
    d = default_work_dir(manifest) / "alignment"
    return sorted(p for p in d.glob(f"{manifest.stem}*.json")
                  if p.stem == manifest.stem or re.fullmatch(re.escape(manifest.stem) + r"\.[a-z]{2,3}", p.stem))


def join(manifests: list[Path], out: Path, stem: str, title: str, summary: str,
         max_works: int = 9, max_mb: float = 4.0, lines: int = REPORT_LINES) -> list[Path]:
    """Write the waves; return their manifest paths, in the order they are approved."""
    works, sources, waived, reps = {}, {}, [], {}
    for p in manifests:
        m = json.loads(p.read_text(encoding="utf-8"))
        pre_path = p.with_name(p.stem + ".preflight.json")
        pre = json.loads(pre_path.read_text(encoding="utf-8")) if pre_path.exists() else {}
        if not (pre.get("passed") and pre.get("sha256") == hashlib.sha256(p.read_bytes()).hexdigest()):
            sys.exit(f"REFUSED: {p}: its own preflight has not passed on these bytes")
        if len(m.get("works") or []) != 1 or m.get("authors"):
            sys.exit(f"REFUSED: {p}: one work and no new authors per manifest")
        (w,) = m["works"]
        if w["slug"] in works:
            sys.exit(f"REFUSED: {w['slug']} twice")
        works[w["slug"]] = w
        for s in m.get("sources") or []:
            if sources.setdefault(s["source_key"], s) != s:
                sys.exit(f"REFUSED: source {s['source_key']} differs between manifests")
        waived += [(w["slug"], gate, x) for gate, g in (pre.get("gates") or {}).items() for x in g.get("waived") or []]
        reps[w["slug"]] = [json.loads(r.read_text(encoding="utf-8")) for r in reports(p)]

    wp = out / "preflight-waivers.json"
    W = json.loads(wp.read_text(encoding="utf-8")) if wp.exists() else []
    have = {(x["gate"], x["finding"]) for x in W}
    for slug, gate, x in waived:
        f = {"gate": gate, "finding": f"{slug}/{x['finding']}", "reason": x["reason"]}
        if (gate, f["finding"]) not in have:
            W.append(f)
            have.add((gate, f["finding"]))
    wp.write_text(json.dumps(W, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    # a create work (new text, nothing deleted) rides whole: one part, the work entry itself
    split = {s: parts(w["operations"], lines) if "operations" in w else [w] for s, w in works.items()}
    waves = plan(works, split, max_works, max_mb)
    (out / "manifests").mkdir(parents=True, exist_ok=True)
    (out / "alignment").mkdir(parents=True, exist_ok=True)
    paths = []
    for n, wave in enumerate(waves, 1):
        name = f"{stem}-{n}"
        ws = [dict(works[s], operations=split[s][k]) if "operations" in works[s] else works[s] for s, k in wave]
        text = [summary] if any(k == 0 for _, k in wave) else []
        later = [f"{s} (part {k + 1} of {len(split[s])})" for s, k in wave if k]
        if later:
            text.append("Deletes the remaining old sections of " + ", ".join(later) +
                        f", which the platform's change report (300 lines a work) could not take in one batch. "
                        f"Approve after wave {n - 1}.")
        elif n == 1 and len(waves) > 1:
            text.append(f"Wave 1 of {len(waves)}: approve the waves in order.")
        dump = json.dumps(ws, ensure_ascii=False)
        batch = {"schema_version": 1, "batch_slug": name, "title": f"{title}, wave {n} of {len(waves)}",
                 "summary": " ".join(text),
                 "sources": [x for x in sources.values() if f'"{x["source_key"]}"' in dump],
                 "authors": [], "works": ws}
        path = out / "manifests" / f"{name}.json"
        path.write_text(json.dumps(batch, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        paths.append(path)
        by_lang: dict[str, dict] = {}
        for s, k in wave:
            if k:
                continue  # a deletion part carries no text to pair
            for rep in reps[s]:
                o = by_lang.setdefault(rep["target"], {key: v for key, v in rep.items() if key != "sections"}
                                       | {"sections": {}})
                if o["source_language"] != rep["source_language"]:
                    sys.exit(f"REFUSED: {s}: its {rep['target']} report reads {rep['source_language']}, "
                             f"another work's {o['source_language']}")
                o["sections"].update({(f"{s}/" if len(ws) > 1 else "") + key: v for key, v in rep["sections"].items()})
        for lang, o in by_lang.items():
            suffix = "" if lang == "en" else f".{lang}"
            (out / "alignment" / f"{name}{suffix}.json").write_text(
                json.dumps(o, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(f"{path}: {len(ws)} works, {size_mb(batch):.1f} MB: " +
              ", ".join(s + (f" (part {k + 1}/{len(split[s])})" if len(split[s]) > 1 else "") for s, k in wave))
    (out / "manifests" / f"{stem}.waves.json").write_text(json.dumps(
        [{"manifest": p.name, "works": [w["slug"] for w in json.loads(p.read_text(encoding="utf-8"))["works"]]}
         for p in paths], indent=1) + "\n", encoding="utf-8")
    return paths


def after_ids(plan_rows: list[dict], n: int, staged: dict[str, int]) -> list[int]:
    """The batch ids of every earlier wave that shares a work with wave n (0-based)."""
    mine = set(plan_rows[n]["works"])
    return [staged[r["manifest"]] for r in plan_rows[:n] if mine & set(r["works"])]


@app.command("join")
def join_cmd(
    manifests: Annotated[list[Path], typer.Argument(help="Per-work manifests, each past its own preflight")],
    out: Annotated[Path, typer.Option(help="The work dir the waves are written to")],
    stem: Annotated[str, typer.Option(help="Wave N is <stem>-N")],
    title: Annotated[str, typer.Option(help="Batch title; « , wave N of M » is added")],
    summary: Annotated[str, typer.Option(help="What the pass does, for every wave carrying new text")],
    max_works: Annotated[int, typer.Option(help="Works a wave (Cloudflare's 100 s on /validate)")] = 9,
    max_mb: Annotated[float, typer.Option(help="MB a wave")] = 4.0,
):
    """Join per-work manifests into waves under the platform's limits."""
    join(manifests, out, stem, title, summary, max_works, max_mb)


def _staged(work: Path) -> dict[str, tuple[int, str]]:
    """manifest -> (batch id, sha256) of its latest row in <work>/staged.jsonl."""
    out = {}
    if (work / "staged.jsonl").exists():
        for line in (work / "staged.jsonl").read_text(encoding="utf-8").splitlines():
            if line.strip():
                r = json.loads(line)
                out[r["manifest"]] = (r["batch_id"], r.get("sha256"))
    return out


@app.command("stage")
def stage_cmd(
    work: Annotated[Path, typer.Argument(help="The work dir join wrote to")],
    stem: Annotated[str, typer.Option()],
    submit: Annotated[str, typer.Option(help="The submit command")] = f"{sys.executable} -m exscriptor.submit",
    preflight_args: Annotated[str, typer.Option(help="Extra preflight arguments")] = "",
    only: Annotated[Optional[list[int]], typer.Option(help="Stage only these waves (1-based); earlier ones are read "
                                                           "from staged.jsonl")] = None,
):
    """Preflight and stage each wave in order, each after every earlier wave on its works."""
    rows = json.loads((work / "manifests" / f"{stem}.waves.json").read_text(encoding="utf-8"))
    for n, row in enumerate(rows):
        if only and n + 1 not in only:
            continue
        path = work / "manifests" / row["manifest"]
        print(f"== {row['manifest']}", flush=True)
        done = _staged(work).get(row["manifest"])
        if done and done[1] == hashlib.sha256(path.read_bytes()).hexdigest():
            print(f"   already staged as batch {done[0]}, unchanged: skipped", flush=True)  # a rerun after a later wave stopped
            continue
        pre = subprocess.run([sys.executable, "-m", "exscriptor.preflight", str(path), *shlex.split(preflight_args)])
        if pre.returncode:
            sys.exit(f"STOP: {row['manifest']} did not pass preflight")
        staged = {m: b for m, (b, _) in _staged(work).items()}
        missing = [r["manifest"] for r in rows[:n] if set(row["works"]) & set(r["works"]) and r["manifest"] not in staged]
        if missing:
            sys.exit(f"STOP: {row['manifest']} must follow {', '.join(missing)}, not staged")
        after = [a for b in after_ids(rows, n, staged) for a in ("--after-batch-id", str(b))]
        res = subprocess.run([*shlex.split(submit), str(path), *after])
        if res.returncode:
            sys.exit(f"STOP: {row['manifest']} did not stage cleanly (exit {res.returncode})")


if __name__ == "__main__":
    app()
