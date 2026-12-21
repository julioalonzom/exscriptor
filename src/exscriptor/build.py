#!/usr/bin/env python3
"""Rebuild a work forward from its page files, in one command:

    python3 -m exscriptor.build <work> [--lexicon .cache/latin-lexicon.json] [--languages la,en]
        [--screen "<command that takes the manifest path>"]

expand -> [structure builder] -> assemble -> manifest -> facsimile (filed from the page files, again
whenever they change or the section tree does; offsets fixed after) -> manifest -> preflight [-> screen].
A ``facsimile-manifest.json`` that something else wrote or edited since (a work's own builder, a hand
repair) is kept and only its offsets fixed, unless the tree changed. One build of a work runs at a time. Every step reads the work dir's contract
(``work.json``: ``page_files``, ``pages``, ``manifest.batch_slug``, and
``structure_builder`` when the tree is built from the headings; ``structure.json``; ``decisions.tsv``; ``abbreviations.tsv``), so a fix is
always: edit the page files (or ``decisions.tsv``, ``structure.json``), then run
this again. It stops at the first step that fails, prints that step's own
output and what to do, and exits 1; ``status`` names the same next step.

``--check`` writes nothing in the work: it rebuilds a throwaway copy as far as the assembly and says
whether today's rules still take the page files, and how many edition pages and sections would change.

Never edits a page file, never stages: staging is the submit wrapper's.
"""
from __future__ import annotations

import contextlib
import fcntl
import hashlib
import io
import json
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import typer
from typing_extensions import Annotated

from exscriptor.facsimile import section_paths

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

LATIN_FILES = ("abbreviations.tsv", "decisions.tsv", "orthography-allow.txt",
               "punctuation.tsv", "joins.json", "edition_rules.py")


def _hash_paths(work: Path, paths: list[Path], extra: str = "") -> str:
    h = hashlib.sha256()
    if extra:
        h.update(extra.encode("utf-8") + b"\0")
    for f in paths:
        if f.is_file():
            try:
                rel = str(f.relative_to(work))
            except ValueError:
                rel = str(f)
            h.update(f"{rel}\0".encode("utf-8") + f.read_bytes() + b"\0")
    return h.hexdigest()


# Written by the build or the gates, never read to make the text.
DERIVED = {"BUILD.json", "expansions.tsv", "pending.tsv", "long-s.tsv", "facsimile-manifest.json",
           "facsimile-uploads.json", "preflight-waivers.json", "lexicon-verdicts.tsv"}


def latin_inputs_sha(work: Path, pages: Path, cfg: dict, flags: dict) -> str:
    extra_files = [work / n for n in LATIN_FILES]
    # a work's own code reads what it likes (``citations.tsv``, ``simpson-paragraphs.json``): with any,
    # every data file in the work dir is an input. A rebuild too many costs seconds; a stale one, a batch.
    if cfg.get("edition_rules") or cfg.get("structure_builder"):
        extra_files += sorted(f for f in work.iterdir()
                              if f.suffix in (".tsv", ".json", ".txt", ".py") and f.name not in DERIVED)
    if builder := cfg.get("structure_builder"):
        extra_files.append(work / builder)
    else:
        extra_files.append(work / "structure.json")
    # a file an option names (the corpus lexicon, rebuilt in place) is an input by its content, not its path
    extra_files += [work / v for v in flags.values() if isinstance(v, str)]
    norm_flags = {k: (str((work / v).resolve()) if isinstance(v, str) else v) for k, v in flags.items()}
    cfg_subset = json.dumps({
        k: cfg.get(k) for k in ("pages", "page_files", "uv", "drop_layers", "edition_rules", "structure_builder")
    }, sort_keys=True) + json.dumps(norm_flags, sort_keys=True)
    return _hash_paths(work, [*extra_files, *sorted(pages.glob("pg-*.md"))], extra=cfg_subset)


def facsimile_inputs_sha(work: Path, cfg: dict) -> str:
    edition = work / "edition"
    cfg_subset = json.dumps({k: cfg.get(k) for k in ("pages", "facsimile")}, sort_keys=True)
    return _hash_paths(
        work,
        [work / "structure.json", work / "assembled" / "ASSEMBLY.json",
         work / "facsimile-manifest.json", *sorted(edition.glob("pg-*.md"))],
        extra=cfg_subset,
    )


def manifest_inputs_sha(work: Path, languages: str) -> str:
    langs = [l.strip() for l in languages.split(",") if l.strip()]
    files = [work / "work.json", work / "structure.json", work / "facsimile-manifest.json",
             *sorted(work.glob("titles-*.json")),
             *sorted((work / "assembled").glob("*.md"))]
    for lang in langs:
        tdir = work / f"translation-{lang}"
        if tdir.is_dir():
            files.extend(sorted(tdir.glob("*.md")))
    return _hash_paths(work, files, extra=languages)


def _load_stages(work: Path) -> dict:
    rec = work / "BUILD.json"
    if not rec.is_file():
        return {}
    try:
        return json.loads(rec.read_text(encoding="utf-8")).get("_stages") or {}
    except (OSError, ValueError):
        return {}


def _save_stages(work: Path, stages: dict) -> None:
    rec = work / "BUILD.json"
    made = json.loads(rec.read_text(encoding="utf-8")) if rec.is_file() else {}
    made["_stages"] = stages
    rec.write_text(json.dumps(made, indent=1, sort_keys=True) + "\n", encoding="utf-8")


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


def _file_sha(path: Path) -> str | None:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None


def _stale_facsimile(work: Path, fm: Path) -> str:
    """Why the facsimile rows no longer fit the section tree ('' when they do): a row filed under
    a section the tree no longer has, or a section with text that no row files a leaf under."""
    # whole paths: a section moved under another parent keeps its own slug
    nodes = json.loads((work / "structure.json").read_text(encoding="utf-8"))["sections"]
    paths, _ = section_paths(nodes)
    filed = {str(r.get("section_path") or "") for r in json.loads(fm.read_text(encoding="utf-8"))}
    if not any(n.get("parent") or n.get("live_path") for n in nodes):    # a flat tree names no parents
        paths, filed = {n["key"]: n for n in nodes}, {p.split("/")[-1] for p in filed}
    gone = sorted(filed - set(paths))
    new = sorted(k for p, node in paths.items() if p not in filed
                 and (f := work / "assembled" / f"{(k := node['key'])}.md").exists()
                 and f.read_text(encoding="utf-8").strip())
    return "; ".join(x for x in (f"rows under {gone[:3]} (no longer sections)" if gone else "",
                                 f"no rows for {new[:3]}" if new else "") if x)


def check(work: Path, lexicon: Path | None = None) -> tuple[bool, str]:
    """Would ``work`` rebuild forward today? Built in a copy laid out like the original (its sibling
    works and the corpus cache linked beside it, for relative paths); the scans are not needed."""
    work = work.resolve()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "works").mkdir()
        for other in work.parent.iterdir():
            if other.name != work.name:
                (root / "works" / other.name).symlink_to(other)
        copy = root / "works" / work.name
        shutil.copytree(work, copy, ignore=shutil.ignore_patterns("pages", "tmp", "runs", "spotcheck", "manifests", "*.pdf"))
        # the files EXPAND.json names outside the work (the corpus lexicon), copied to the same place
        # beside the copy: expand compares the paths, so a link back to the original would read as a change
        record = work / "edition" / "EXPAND.json"
        for v in (json.loads(record.read_text(encoding="utf-8")) if record.is_file() else {}).values():
            if isinstance(v, str) and (work / v).is_file() and not (copy / v).is_file():
                (copy / v).resolve().parent.mkdir(parents=True, exist_ok=True)
                shutil.copy(work / v, copy / v)
        said = io.StringIO()
        try:
            with contextlib.redirect_stdout(said):
                _build(copy, lexicon, "la", "", True, assemble_only=True)
        except (Exception, SystemExit, typer.Exit) as e:     # any way a work can fail to build is the answer
            lines = [x.strip(" │") for x in said.getvalue().splitlines() if x.strip(" │╭╮╰╯─")]
            step = next((x.split("]")[0] + "]" for x in lines if "] FAILED" in x), "")
            why = next((x for x in reversed(lines) if not x.startswith("next:")), "") if step else repr(e)
            own = "" if (work / "BUILD.json").is_file() else " (never built with `build`: the work's own scripts)"
            return False, f"does not build{own}: {step} {why}".replace(str(root), "")[:300]
        changed = []
        for kind, pattern in (("edition page", "edition/pg-*.md"), ("section", "assembled/*.md")):
            names = {p.relative_to(base) for base in (work, copy) for p in base.glob(pattern)}
            n = sum(not ((work / x).is_file() and (copy / x).is_file()
                         and (work / x).read_bytes() == (copy / x).read_bytes()) for x in names)
            changed.append(f"{n} {kind}(s)")
        return True, f"builds; would change {', '.join(changed)}"


def main(work: Annotated[Path, typer.Argument(help="The work dir")],
         lexicon: Annotated[Path | None, typer.Option(help="Corpus lexicon (default: the one EXPAND.json recorded)")] = None,
         languages: Annotated[str, typer.Option(help="Languages to stage (default: la, and every language "
                                                "of work.json that has a translation-<lang>/ folder)")] = "",
         screen: Annotated[str, typer.Option(help="A command run with the manifest path appended (the platform screen)")] = "",
         force: Annotated[bool, typer.Option("--force", help="Re-run every stage even when inputs are unchanged")] = False,
         dry: Annotated[bool, typer.Option("--check", help="Write nothing: say whether the work still "
                                           "builds and what would change")] = False):
    if dry:
        ok, said = check(work, lexicon)
        typer.echo(f"{work.resolve().name}: {said}")
        raise typer.Exit(0 if ok else 1)
    (work / "tmp").mkdir(exist_ok=True)
    with open(work / "tmp" / "build.lock", "w") as lock:     # two builds of one work race on its files
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            typer.echo(f"[lock] waiting for the other build of {work}")
            fcntl.flock(lock, fcntl.LOCK_EX)
        _build(work, lexicon, languages, screen, force)


def _build(work: Path, lexicon: Path | None, languages: str, screen: str, force: bool,
           assemble_only: bool = False) -> None:
    py = sys.executable
    cfg = json.loads((work / "work.json").read_text(encoding="utf-8"))
    pf = cfg.get("page_files") or {}
    if not languages:
        # A translation the folder holds is part of the batch: a bare rebuild after a fix dropped it, and a
        # Latin-only batch passes preflight (ablation eval 2026-12-12: 3 of 6 agents ran « build . »).
        languages = ",".join(["la"] + [l for l in cfg.get("languages") or [] if l != "la"
                                       and any((work / f"translation-{l}").glob("*.md"))])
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
    else:
        # a table or decisions file written after the first build is an input too (Correctorium,
        # 2026-12-11: abbreviations.tsv added in QA, and « etc. » went on expanding)
        for k, name in (("table", "abbreviations.tsv"), ("decisions", "decisions.tsv"), ("allow_file", "orthography-allow.txt")):
            if k not in flags and (work / name).exists():
                flags[k] = name
        if lexicon:
            flags["lexicon"] = str(Path(lexicon).resolve())  # an explicit --lexicon is never dropped
    for k, v in flags.items():
        cmd += [f"--{k.replace('_', '-')}"] if v is True else [f"--{k.replace('_', '-')}", str((work / v).resolve())]

    stages = {} if force else _load_stages(work)
    # the facsimile rows this build last wrote: while the file is still those, it is derived, and remade
    ours = _load_stages(work).get("facsimile_file")
    if ours:
        stages["facsimile_file"] = ours
    lat_sha = latin_inputs_sha(work, pages, cfg, flags)
    latin_cached = (
        not force
        and stages.get("latin") == lat_sha
        and edition.is_dir()
        and (work / "structure.json").is_file()
        and (work / "assembled" / "ASSEMBLY.json").is_file()
    )
    if latin_cached:
        typer.echo("[expand/structure/assemble] cached (diplomatic inputs unchanged)")
    else:
        _run("expand", cmd + (["--no-cache"] if force else []))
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
        for a, b in (cfg.get("pages") or {}).get("exclude") or ():      # leaves scanned twice, plates
            voices += ["--skip-range", f"{a}-{b}"]
        for zone in cfg.get("drop_layers") or ():
            voices += ["--drop-layer", zone]
        # scan-adjudicated page joins (``joins.json``, assemble's docstring): a sentence the print carries over
        # a page after a citation's full stop reads as a paragraph break to the mechanical join (Scotus XI).
        if (work / "joins.json").is_file():
            voices += ["--join-decisions", str(work / "joins.json")]
        _run("assemble", [py, "-m", "exscriptor.assemble", "--pages", str(edition / "pg-{n:03d}.md"),
                          "--range", f"{first}-{last}", "--structure", str(work / "structure.json"),
                          "--out-dir", str(work / "assembled"), *voices])
        stages["latin"] = latin_inputs_sha(work, pages, cfg, flags)
        _save_stages(work, stages)

    if assemble_only:
        return

    # ``"facsimile": false`` in work.json: the work attaches no scan images (a print whose every
    # page carries a modern apparatus the project may not publish); no leaf is aligned or filed.
    with_facsimile = cfg.get("facsimile", True) is not False
    fm = work / "facsimile-manifest.json"
    if with_facsimile and fm.exists() and (stale := _stale_facsimile(work, fm)):
        # the section tree changed since the leaves were aligned: align again (the leaf OCR is kept)
        typer.echo(f"[facsimile] realign: {stale}")
        fm.unlink()
        stages.pop("facsimile", None)
    build = [py, "-m", "exscriptor.manifest", str(work), "--mode", cfg.get("mode", "create"),
             "--languages", languages, "--out", str(manifest)]

    fac_sha = facsimile_inputs_sha(work, cfg) if (with_facsimile and fm.exists()) else None
    fac_cached = (
        not force
        and with_facsimile
        and fm.exists()
        and stages.get("facsimile") == fac_sha
    )
    owned = not fm.exists() or _file_sha(fm) == ours
    if with_facsimile and owned and not fac_cached:
        fm.unlink(missing_ok=True)      # before the manifest, which refuses rows that no longer fit the text
    man_sha = manifest_inputs_sha(work, languages)
    man_rec = (json.loads((work / "BUILD.json").read_text(encoding="utf-8")).get(manifest.name) or {}) if (work / "BUILD.json").is_file() else {}
    manifest_cached = (
        not force
        and (not with_facsimile or fac_cached)
        and manifest.is_file()
        and stages.get("manifest") == man_sha
        and man_rec.get("sha256") == hashlib.sha256(manifest.read_bytes()).hexdigest()
        and man_rec.get("inputs") == inputs_sha(work)
    )
    if manifest_cached:
        typer.echo("[manifest/facsimile] cached (manifest inputs unchanged)")
    else:
        _run("manifest", build)
        if with_facsimile and not fm.exists():
            _run("facsimile", [py, "-m", "exscriptor.facsimile", str(manifest), "--from-pages"])
            _run("manifest", build)
        if with_facsimile:
            if fac_cached:
                typer.echo("[facsimile] cached (edition and facsimile inputs unchanged)")
            else:
                _run("facsimile", [py, "-m", "exscriptor.facsimile", str(manifest), "--fix", *(["--no-cache"] if force else [])])
                _run("manifest", build)
                stages["facsimile"] = facsimile_inputs_sha(work, cfg)
                if owned:
                    stages["facsimile_file"] = _file_sha(fm)
        stages["manifest"] = manifest_inputs_sha(work, languages)
        _save_stages(work, stages)
    pre = [py, "-m", "exscriptor.preflight", str(manifest)]
    _run("preflight", pre + (["--lexicon", str(lexicon)] if lexicon else []) + (["--no-cache"] if force else []))
    if screen:
        _run("screen", shlex.split(screen) + [str(manifest)])
    typer.echo(f"built {manifest}: stage it with the submit wrapper")


app = typer.Typer(add_completion=False)
app.command()(main)

if __name__ == "__main__":
    app()
