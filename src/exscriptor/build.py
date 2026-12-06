#!/usr/bin/env python3
"""Rebuild a work forward from its page files, in one command:

    python3 -m exscriptor.build <work> [--lexicon .cache/latin-lexicon.json] [--languages la]
        [--screen "<command that takes the manifest path>"]

expand -> [structure builder] -> assemble -> manifest -> facsimile (aligned the first time, and again
when the section tree changed; fixed after)
-> manifest -> preflight [-> screen]. Every step reads the work dir's contract
(``work.json``: ``page_files``, ``pages``, ``manifest.batch_slug``, and
``structure_builder`` when the tree is built from the headings; ``structure.json``; ``decisions.tsv``; ``abbreviations.tsv``), so a fix is
always: edit the page files (or ``decisions.tsv``, ``structure.json``), then run
this again. It stops at the first step that fails, prints that step's own
output and what to do, and exits 1; ``status`` names the same next step.

Never edits a page file, never stages: staging is the submit wrapper's.
"""
from __future__ import annotations

import hashlib
import json
import shlex
import subprocess
import sys
from pathlib import Path

import typer
from typing_extensions import Annotated

FIX = {
    "structure": "the builder names each missing or duplicated division and the pages to look at: fix the "
                 "heading in the page file on the scan, then build again",
    "expand": "settle pending.tsv and long-s.tsv in decisions.tsv (an editor pass on the scans), then build again",
    "assemble": "fix the page files (or structure.json) at the pages named above, then build again",
    "manifest": "fix what the builder names (structure titles, assembled sections), then build again",
    "facsimile": "the leaves named above are unresolved: check them on the scans (blank leaves go in "
                 "work.json pages.blank_pdf), then build again",
    "preflight": "fix each finding in the page files (or record a waiver with a reason), then build again",
    "screen": "the review page would warn: fix the texts in the page files, then build again",
}


# What a manifest is built from: the page files and every file the build reads besides them.
INPUTS = ("work.json", "structure.json", "decisions.tsv", "abbreviations.tsv", "facsimile-manifest.json",
          "assembled/ASSEMBLY.json", "edition_rules.py")


def inputs_sha(work: Path) -> str:
    cfg = json.loads((work / "work.json").read_text(encoding="utf-8"))
    pages = work / ((cfg.get("page_files") or {}).get("dir") or "diplomatic")
    h = hashlib.sha256()
    for f in [*(work / n for n in INPUTS), *sorted(pages.glob("pg-*.md"))]:
        if f.exists():
            h.update(f"{f.relative_to(work)}\0".encode() + f.read_bytes() + b"\0")
    return h.hexdigest()


def record(work: Path, manifest: Path) -> None:
    """BUILD.json: each manifest ``exscriptor.manifest`` wrote and the inputs it was made from
    (preflight.gate_build). Never written by hand."""
    rec = work / "BUILD.json"
    made = json.loads(rec.read_text(encoding="utf-8")) if rec.exists() else {}
    made[manifest.name] = {"sha256": hashlib.sha256(manifest.read_bytes()).hexdigest(), "inputs": inputs_sha(work)}
    rec.write_text(json.dumps(made, indent=1, sort_keys=True) + "\n", encoding="utf-8")


def _run(step: str, cmd: list[str]) -> None:
    r = subprocess.run(cmd, capture_output=True, text=True)
    out = (r.stdout + r.stderr).strip()
    last = out.splitlines()[-1] if out else ""
    if r.returncode:
        typer.echo(f"[{step}] FAILED: {' '.join(shlex.quote(c) for c in cmd)}\n{out[-6000:]}\nnext: {FIX[step]}")
        raise typer.Exit(1)
    typer.echo(f"[{step}] ok  {last[:160]}")


def _stale_facsimile(work: Path, fm: Path) -> str:
    """Why the facsimile rows no longer fit the section tree ('' when they do): a row filed under
    a section the tree no longer has, or a section with text that no row files a leaf under."""
    keys = {s["key"] for s in json.loads((work / "structure.json").read_text(encoding="utf-8"))["sections"]}
    filed = {str(r.get("section_path") or "").split("/")[-1] for r in json.loads(fm.read_text(encoding="utf-8"))}
    gone = sorted(filed - keys)
    new = sorted(k for k in keys - filed
                 if (f := work / "assembled" / f"{k}.md").exists() and f.read_text(encoding="utf-8").strip())
    return "; ".join(x for x in (f"rows under {gone[:3]} (no longer sections)" if gone else "",
                                 f"no rows for {new[:3]}" if new else "") if x)


def main(work: Annotated[Path, typer.Argument(help="The work dir")],
         lexicon: Annotated[Path | None, typer.Option(help="Corpus lexicon (default: the one EXPAND.json recorded)")] = None,
         languages: Annotated[str, typer.Option(help="Languages to stage")] = "la",
         screen: Annotated[str, typer.Option(help="A command run with the manifest path appended (the platform screen)")] = ""):
    py = sys.executable
    cfg = json.loads((work / "work.json").read_text(encoding="utf-8"))
    pf = cfg.get("page_files") or {}
    pages, first, last = work / (pf.get("dir") or "diplomatic"), cfg["pages"]["first"], cfg["pages"]["last"]
    edition = work / "edition"
    # The edition's options are the ones EXPAND.json recorded (paths relative to the work dir):
    # expand refuses a rebuild under other ones. The first build picks them from the work dir.
    rec = edition / "EXPAND.json"
    flags = json.loads(rec.read_text(encoding="utf-8")) if rec.exists() else None
    if lexicon is None and flags and flags.get("lexicon"):
        lexicon = (work / flags["lexicon"]).resolve()
    slug = (cfg.get("manifest") or {}).get("batch_slug")
    if not slug:
        typer.echo("[manifest] FAILED: work.json has no manifest.batch_slug\nnext: set it (<work-slug>-v1)")
        raise typer.Exit(1)
    manifest = work / "manifests" / f"{slug}.json"
    manifest.parent.mkdir(exist_ok=True)

    cmd = [py, "-m", "exscriptor.expand", "run", "--pages", str(pages / "pg-*.md"), "--out-dir", str(edition),
           "--record", str(work / "expansions.tsv")]
    if flags is None:
        flags = {k: str(v) for k, v in (("table", work / "abbreviations.tsv"), ("decisions", work / "decisions.tsv"),
                                         ("allow_file", work / "orthography-allow.txt"), ("lexicon", lexicon))
                 if v and Path(v).exists()}
        flags = {k: str(Path(v).resolve()) for k, v in flags.items()}
    elif lexicon:
        flags["lexicon"] = str(Path(lexicon).resolve())  # an explicit --lexicon is never dropped
    for k, v in flags.items():
        cmd += [f"--{k.replace('_', '-')}"] if v is True else [f"--{k.replace('_', '-')}", str((work / v).resolve())]
    _run("expand", cmd)
    # A work whose tree comes from its headings names its builder (``"structure_builder":
    # "build_structure.py"``): it runs here, on the edition just built, so a heading fixed in a page
    # file reaches the tree, and its refusal (a missing or duplicated division) stops the build.
    if builder := cfg.get("structure_builder"):
        _run("structure", [py, str(work / builder), str(work), "--write"])
    if not (work / "structure.json").exists():
        typer.echo("[structure] FAILED: no structure.json\nnext: build the section tree from the headings "
                   "(the scout's TOC, or the work's structure builder), then build again")
        raise typer.Exit(1)
    # A print that carries two voices (a commentary printing the text it comments on) publishes one:
    # ``"edition_rules": "edition_rules.py"`` (a file in the work dir exposing ``edition(text)``) and
    # ``"drop_layers": ["NAME"]`` reach assemble, so the choice is rebuilt, never patched.
    voices = []
    if cfg.get("edition_rules"):
        voices += ["--edition-rules", str(work / cfg["edition_rules"])]
    for zone in cfg.get("drop_layers") or ():
        voices += ["--drop-layer", zone]
    # scan-adjudicated page joins (``joins.json``, assemble's docstring): a sentence the print carries over
    # a page after a citation's full stop reads as a paragraph break to the mechanical join (Scotus XI).
    if (work / "joins.json").is_file():
        voices += ["--join-decisions", str(work / "joins.json")]
    _run("assemble", [py, "-m", "exscriptor.assemble", "--pages", str(edition / "pg-{n:03d}.md"),
                      "--range", f"{first}-{last}", "--structure", str(work / "structure.json"),
                      "--out-dir", str(work / "assembled"), *voices])
    # ``"facsimile": false`` in work.json: the work attaches no scan images (a print whose every
    # page carries a modern apparatus the project may not publish); no leaf is aligned or filed.
    with_facsimile = cfg.get("facsimile", True) is not False
    fm = work / "facsimile-manifest.json"
    if with_facsimile and fm.exists() and (stale := _stale_facsimile(work, fm)):
        # the section tree changed since the leaves were aligned: align again (the leaf OCR is kept)
        typer.echo(f"[facsimile] realign: {stale}")
        fm.unlink()
    build = [py, "-m", "exscriptor.manifest", str(work), "--mode", cfg.get("mode", "create"),
             "--languages", languages, "--out", str(manifest)]
    _run("manifest", build)
    if with_facsimile and not (work / "facsimile-manifest.json").exists():
        ocr = work / "tmp" / "facsimile-ocr.json"
        if not ocr.exists():
            ocr.parent.mkdir(exist_ok=True)
            scans = sorted(str(p) for p in (work / (pf.get("scans") or "pages")).glob("pg-*.jpg"))
            _run("facsimile", [py, "-m", "exscriptor.shared", "ocr", *scans, "--out", str(ocr)])
        _run("facsimile", [py, "-m", "exscriptor.facsimile", str(manifest), "--align", str(ocr),
                           "--page-offset", str(-int(cfg["pages"].get("printed_offset", 0)))])
        _run("manifest", build)
    if with_facsimile:
        _run("facsimile", [py, "-m", "exscriptor.facsimile", str(manifest), "--fix"])
        _run("manifest", build)
    pre = [py, "-m", "exscriptor.preflight", str(manifest)]
    _run("preflight", pre + (["--lexicon", str(lexicon)] if lexicon else []))
    if screen:
        _run("screen", shlex.split(screen) + [str(manifest)])
    typer.echo(f"built {manifest}: stage it with the submit wrapper")


app = typer.Typer(add_completion=False)
app.command()(main)

if __name__ == "__main__":
    app()
