"""Build a create / append_sections / attach_facsimile manifest from a work
dir. One builder for every new work, so no work writes its own.

Reads the work-dir contract (see ``exscriptor.status``):

    work.json        "manifest": {"work": {...work fields...}, "authors": [...],
                                  "sources": {"la": {...}, "en": {...}},
                                  "batch_slug": "<prefix>"}
    structure.json   sections: key, type, title, slug, parent, sequence,
                     show_section_label, canonical_locus, commented_locus,
                     printed_start/printed_end, title_translations {lang: title},
                     live_path (an EXISTING section's slug path, for a parent
                     already on the site: append_sections only),
                     text_sources {lang: name} (a section whose text in lang
                     comes from another source: the name of an extra entry in
                     manifest.sources, e.g. "en-cresswell" for the one book
                     another translator supplies)
    assembled/<key>.md               the Latin (source language)
    translation-<lang>/<key>.md      each translation

Two works in one batch (a volume printing a text and its commentary): give
``manifest.works`` instead of ``manifest.work``, a list of
``{"id": ..., "work": {...}, "languages": [...]}``, and tag each structure
section with ``"work": <id>``; section keys must be unique across the works
(``thomas-q50a1``, ``caietanus-q50a1``). Sources and authors are shared.

A guarded edit to another existing work can accompany this batch: pass
``--edit-work <file.json>`` for each edit work. The file contains an edit-mode
work object with its slug and guarded operations; the submission schema validates it.

The facsimile: when ``<work>/facsimile-manifest.json`` exists,
a single-work ``create`` batch carries it as the work's ``facsimile``, so the
same approval publishes the scans. It must be aligned to the text of THIS
manifest. Any other batch
leaves it out: a facsimile replaces ALL of a work's scans, and one built before
an append would drop the pages it does not know. An ``append_sections`` batch
carries it only with ``--with-facsimile``, and only when the file covers every
appended section (aligned against the work as it will stand after the append:
live sections plus this batch); otherwise the builder refuses. A live work
can also get its facsimile from ``--mode attach_facsimile``, built against the
live text after the approval; that batch carries the slug and title and
changes nothing else.

A section may carry ``source_locator`` (overrides the printed-page locator
of its source-language text) and ``citation``.

Refuses (exit 1, nothing written) when a selected text-bearing section has no
assembled text, a translation's block count differs from the Latin's, a
translation is missing for a requested language, or a parent cannot be
resolved. The manifest then goes to `exscriptor.alignment` and
`exscriptor.preflight`.

Usage:

    python3 -m exscriptor.manifest <work> --mode create --languages la,en \\
        --out <work>/manifests/<stem>-v1.json [--sections key1,key2]
    python3 -m exscriptor.manifest <work> --mode attach_facsimile \\
        --out <work>/manifests/<slug>-facsimile.json
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.parse
from pathlib import Path

from exscriptor import facsimile as facsimile_mod, https, licence, scripture, upload_scans, work_series
from exscriptor.alignment import blocks
from exscriptor.credentials import credential

API = "https://api.scholathomistica.com"


def house_titles(work_dir: Path):
    """structure.json keeps the print's titles; a Latin title takes the house
    pass its text took in ``expand`` (the spelling map, stop spacing), with the
    allow-file the edition recorded in edition/EXPAND.json."""
    from exscriptor import house
    from exscriptor.orthography_screen import read_allow_file
    pages = sorted((work_dir / "edition").glob("*.md"))
    # the pair rows take the work's majority, as `expand` took it over these pages
    rows = house.work_rows(house.default_map(), [p.read_text(encoding="utf-8") for p in pages])[0]
    flags = work_dir / "edition" / "EXPAND.json"
    allow_file = json.loads(flags.read_text(encoding="utf-8")).get("allow_file") if flags.exists() else None
    if allow_file:
        allow_path = work_dir / allow_file
        if not allow_path.is_file():
            sys.exit(f"REFUSED: recorded allow-file {allow_path} does not exist (from {flags})")
        allow = read_allow_file(allow_path)
    else:
        allow = set()
    return lambda t: house.fix_spacing(house.apply_spelling(t, rows, allow)[0])[0]


def locator(sec: dict, by_key: dict) -> str | None:
    s, e = sec.get("printed_start"), sec.get("printed_end")
    if s is not None:
        e = s if e is None else e
    else:
        kids = [x for x in by_key.values() if x.get("parent") == sec["key"]]
        spans = [(locator_span(k, by_key)) for k in kids]
        spans = [x for x in spans if x[0] is not None]
        if not spans:
            return None
        s, e = min(x[0] for x in spans), max(x[1] for x in spans)
    return f"p. {s}" if s == e else f"pp. {s}-{e}"


def locator_span(sec: dict, by_key: dict):
    if sec.get("printed_start") is not None:
        return sec["printed_start"], sec.get("printed_end", sec["printed_start"])
    kids = [x for x in by_key.values() if x.get("parent") == sec["key"]]
    spans = [locator_span(k, by_key) for k in kids]
    spans = [x for x in spans if x[0] is not None]
    return (min(x[0] for x in spans), max(x[1] for x in spans)) if spans else (None, None)


# The batch shape of a facsimile page; the older Git manifests also carried
# section_slug / section_id, which the API refuses. Preserve ``sha256`` and
# re-attach verified upload receipts from ``<work>/facsimile-uploads.json`` so
# rebuilding a manifest never drops uploaded scan hashes.
FACSIMILE_KEYS = ("filename", "section_path", "sequence", "page_label", "text_offset", "sha256")


def facsimile(work_dir: Path) -> list[dict] | None:
    path = work_dir / "facsimile-manifest.json"
    if not path.exists():
        return None
    receipts = upload_scans.load_receipts(work_dir, work_dir / "pages")
    rows = []
    for e in json.loads(path.read_text(encoding="utf-8")):
        row = {k: e[k] for k in FACSIMILE_KEYS if k in e}
        if not row.get("sha256") and row.get("filename") in receipts:
            row["sha256"] = receipts[row["filename"]]
        rows.append(row)
    return rows


APPEND_WORK_KEYS = {"slug", "title", "canonical_key", "relations"}
# CorpusCreateWork in the platform's schema (``skills/reference/manifest-schema.json``; sections
# and facsimile are the builder's own). The server refuses any other field; refuse it here first.
CREATE_WORK_KEYS = {"import_mode", "author_key", "author_slug", "title", "original_title",
                    "original_language", "slug", "canonical_key", "relations", "description",
                    "publication_year", "catalogue_position", "series_key", "series_slug",
                    "part_title", "standalone", "is_complete", "align_parallel_paragraphs",
                    "contributors", "reference_scheme"}
# CorpusWorkSeriesManifest in the platform's schema (``skills/reference/manifest-schema.json``).
WORK_SERIES_KEYS = {"series_key", "author_key", "author_slug", "title", "slug",
                    "description", "unit_label", "catalogue_position"}


def attach_facsimile(work_dir: Path, m: dict, slug: str | None = None,
                     title: str | None = None) -> dict:
    pages = facsimile(work_dir)
    if not pages:
        print(f"REFUSED: no {work_dir / 'facsimile-manifest.json'}")
        sys.exit(1)
    w = m.get("work") or {}
    slug = w.get("slug") or slug
    title = w.get("title") or title or slug
    if not slug:
        print("REFUSED: no work.json manifest work slug; pass --work-slug (legacy work)")
        sys.exit(1)
    images = len({p["filename"] for p in pages})
    sections = len({p["section_path"] for p in pages})
    return {
        "schema_version": 1,
        "batch_slug": f"{slug}-facsimile",
        "title": f"{title}: facsimile",
        "summary": f"attach_facsimile: {images} page images across {sections} sections, "
                   "already in the media store, each placed at its offset in the live text.",
        "sources": [],
        "authors": [],
        "works": [{"import_mode": "attach_facsimile", "slug": slug, "title": title,
                   "facsimile": pages}],
    }


def build(work_dir: Path, mode: str, languages: list[str] | None, keys: list[str] | None,
          with_facsimile: bool = False, work_slug: str | None = None,
          title: str | None = None) -> dict:
    cfg_path = work_dir / "work.json"
    cfg = json.loads(cfg_path.read_text(encoding="utf-8")) if cfg_path.exists() else {}
    m = cfg.get("manifest") or {}
    if mode == "attach_facsimile":
        return attach_facsimile(work_dir, m, work_slug, title)
    if not isinstance(m.get("sources", {}), dict):
        print('REFUSED: work.json manifest.sources is keyed by language: {"la": {...}, "en": {...}} (--help)')
        sys.exit(1)
    structure = json.loads((work_dir / "structure.json").read_text(encoding="utf-8"))
    errors: list[str] = []
    # Each work's languages, narrowed by an explicit --languages (a Latin-first batch of a work
    # whose translations come later); a single work takes --languages, Latin by default.
    specs = [dict(s, languages=[l for l in s["languages"] if l in languages] if languages else s["languages"])
             for s in m.get("works") or []] or [{"id": None, "work": m.get("work") or {}, "languages": languages or ["la"]}]
    works, used, n_text, words = [], set(), 0, 0
    for spec in specs:
        secs = [s for s in structure["sections"] if spec["id"] is None or s.get("work") == spec["id"]]
        langs = spec["languages"]
        work, nt, nw = _build_work(work_dir, mode, langs, keys, spec["work"], secs, structure, m, errors)
        works.append(work)
        n_text += nt
        words += nw
        used |= {t["source_key"] for s in work["sections"] for t in s["texts"]}
    for src in (m.get("sources") or {}).values():
        if src.get("source_key") in used:
            errors += licence.problems(src)
    if keys:
        known = {s["key"] for s in structure["sections"]}
        if set(keys) - known:
            errors.append(f"unknown section keys: {sorted(set(keys) - known)}")

    if mode == "create" and m.get("authors"):
        try:
            errors += existing_authors(m["authors"])
        except OSError as e:
            print(f"warning: could not check the authors against the library ({e}); exscriptor.submit checks again")
    declared_series: list[dict] = []
    if mode == "create" and m.get("work_series") is not None:
        raw_series = m["work_series"]
        if not isinstance(raw_series, list):
            errors.append("work.json manifest.work_series must be a list of objects")
        else:
            for idx, entry in enumerate(raw_series):
                if not isinstance(entry, dict):
                    errors.append(f"work.json manifest.work_series[{idx}] must be an object")
                    continue
                if extra := set(entry) - WORK_SERIES_KEYS:
                    errors.append(
                        f"work.json manifest.work_series[{idx}] fields the platform refuses: "
                        f"{sorted(extra)} (remove them)"
                    )
                declared_series.append(entry)
    if mode == "create":
        errors += work_series.work_series_invariant_errors(
            {"work_series": declared_series, "works": works}
        )
    if errors:
        print(f"REFUSED: {len(errors)} problem(s)")
        for e in errors:
            print("  ", e)
        sys.exit(1)

    pages = facsimile(work_dir)
    if with_facsimile and mode == "create":
        print("REFUSED: --with-facsimile is only for append_sections; create batches carry "
              "facsimile-manifest.json automatically")
        sys.exit(1)
    if pages and mode == "create":
        if len(works) > 1:
            print(f"REFUSED: {work_dir / 'facsimile-manifest.json'} cannot be carried on a "
                  f"{len(works)}-work create batch; attach each work's facsimile separately")
            sys.exit(1)
        # A row filed under a section the batch does not emit (a hollow division handed its
        # children up) cannot attach, and would refuse the whole facsimile. When its page is filed
        # under an emitted section too, the row goes (Billuart V, attach_facsimile.py); otherwise
        # it stays, and the check below names it.
        emitted, _ = facsimile_mod.section_paths(works[0]["sections"])
        filed = {r.get("filename") for r in pages if r.get("section_path") in emitted}
        kept = [r for r in pages if r.get("section_path") in emitted or r.get("filename") not in filed]
        if len(kept) < len(pages):
            print(f"facsimile: {len(pages) - len(kept)} row(s) for sections the batch does not emit dropped")
        works[0]["facsimile"] = pages = kept
        # The leaves are anchored to the text as staged, Scripture links included (build's facsimile
        # step reads the written manifest): link before measuring an offset against it. Unlinked,
        # a last leaf near a section's end read as past it (William de la Mare art. 104, 2026-12-11).
        scripture.link_manifest({"works": works})
        if fac_errors := facsimile_mod.validate_rows(works[0]):
            print(f"REFUSED: {len(fac_errors)} facsimile problem(s)")
            for e in fac_errors:
                print("  ", e)
            sys.exit(1)
    if with_facsimile:
        # a facsimile replaces ALL the work's scans: it must file every leaf of the
        # work, live and appended, or approval unlinks the pages it leaves out
        filed = {e["section_path"] for e in pages or []}
        nodes = structure["sections"]
        by_path, _ = facsimile_mod.section_paths(nodes)
        parents = {x.get("parent") for x in nodes if x.get("parent")}
        leaves = [p for p, s in by_path.items() if s.get("key") not in parents]
        missing = [p for p in leaves if p not in filed]
        if mode != "append_sections" or len(works) != 1 or not pages or missing:
            print(f"REFUSED: --with-facsimile needs a single-work append_sections batch and a "
                  f"facsimile-manifest.json filing every section of the work, live and appended; "
                  f"missing {missing[:5]}")
            sys.exit(1)
        works[0]["facsimile"] = pages
        # The leaves are anchored to the text as staged, Scripture links included (build's facsimile
        # step reads the written manifest): link before measuring an offset against it. Unlinked,
        # a last leaf near a section's end read as past it (William de la Mare art. 104, 2026-12-11).
        scripture.link_manifest({"works": works})
        if fac_errors := facsimile_mod.validate_rows(works[0]):
            print(f"REFUSED: {len(fac_errors)} facsimile problem(s)")
            for e in fac_errors:
                print("  ", e)
            sys.exit(1)

    sources = m.get("sources") or {}
    all_langs = sorted({l for spec in specs for l in spec["languages"]})
    title = m.get("title") or " + ".join(w.get("title", cfg.get("slug", work_dir.name)) for w in works)
    out = {
        "schema_version": 1,
        "batch_slug": m.get("batch_slug", work_dir.name),
        "title": f"{title} ({', '.join(all_langs)})",
        "summary": m.get("summary") or (
            f"{mode}: {n_text} sections, {words} words of source text"
            + (f" with paragraph-aligned {', '.join(l for l in all_langs if l != 'la')}"
               if len(all_langs) > 1 else "")
            + ". Adjudicated against the page images; preflight passed."),
        "sources": [s for s in sources.values() if s["source_key"] in used],
        "authors": m.get("authors", []) if mode == "create" else [],
        "works": works,
    }
    if mode == "create" and declared_series:
        out["work_series"] = declared_series
    return out


def fetch_json(url: str):
    """Raises OSError when the library cannot be read, including a reply that is not JSON."""
    with https.urlopen(url, timeout=20) as r:
        try:
            return json.loads(r.read().decode("utf-8"))
        except ValueError as e:
            raise OSError(f"{url} did not answer JSON (is SCHOLA_API_URL the API's address?)") from e


def existing_authors(authors: list[dict], api: str | None = None) -> list[str]:
    """A declared author the library already holds, by name or alias, goes in as the work's
    author_slug, not as a new record (the server once merged one by name, with a
    warning nobody read). Raises OSError when the library cannot be reached."""
    api = (api or credential("SCHOLA_API_URL", required=False) or API).rstrip("/")
    out, slugs = [], None
    for a in authors:
        name = a.get("name", "").strip()
        hits = fetch_json(f"{api}/api/authors?q={urllib.parse.quote(name)}").get("items", []) if len(name) > 1 else []
        for h in hits:
            if name.casefold() in {n.casefold() for n in [h["name"], *h.get("aliases", [])]}:
                if slugs is None:
                    slugs = {p["id"]: p["slug"] for p in fetch_json(f"{api}/api/authors/profiles")}
                held = slugs.get(h["id"], f"id {h['id']}")
                out.append(f"author {a.get('author_key')!r} ({name}) is in the library as {held} ({h['name']}): "
                           f"drop it from manifest.authors and set work.author_slug to {held}, without author_key")
    return out


def _build_work(work_dir, mode, languages, keys, work_meta, sections, structure, m, errors):
    by_key = {s["key"]: s for s in sections}
    source_lang = work_meta.get("original_language", "la")

    wanted = (set(keys) & set(by_key)) if keys else set(by_key)
    # ancestors of every wanted section travel with it (texts: []), unless
    # they are already live (append_sections with live_path)
    include = set()
    for k in wanted:
        include.add(k)
        p = by_key[k].get("parent")
        while p and p in by_key and not (mode == "append_sections" and by_key[p].get("live_path")):
            include.add(p)
            p = by_key[p].get("parent")

    sources = m.get("sources") or {}
    edition_title = house_titles(work_dir) if source_lang == "la" else (lambda t: t)
    # A printed division can own no text of its own: the press sets
    # « DISSERTATIO UNICA. Complectens omnia … » and goes straight into
    # « ARTICULUS I. », so the node's assembled file is empty and its articles
    # carry everything. The schema requires a non-empty text, so a hollow node is
    # not emitted and its children attach to its parent — which is what that
    # hierarchy means. (Billuart T5, t-confirmatione-diss-1.) Only an *unica*:
    # hollow divisions with siblings of their kind are the contents, and travel
    # as bare containers (texts: []).
    children: dict = {}
    for s in sections:
        children.setdefault(s.get("parent"), []).append(s["key"])

    def _hollow(sec):
        """A division the press sets but gives no words of its own.

        Told apart from a bare container (an ancestor travelling with its
        children, which the batch emits with texts: []) by its printed heading:
        the structure records one for every division it reads off the page.
        """
        p = work_dir / "assembled" / f"{sec['key']}.md"
        empty = not p.exists() or not p.read_text(encoding="utf-8").strip()
        return empty and bool(str(sec.get("heading") or "").strip())

    types = {s["key"]: s["type"] for s in sections}

    def _unica(sec):
        """The only division of its kind under its parent (« DISSERTATIO UNICA »).
        Albert's two books and their treatises are hollow too, but each has
        siblings of its kind: lifting them would flatten the printed contents."""
        return [types[k] for k in children[sec.get("parent")]].count(sec["type"]) == 1

    hollow = {s["key"] for s in sections
              if s["key"] in include and s["key"] in wanted and _hollow(s) and _unica(s)
              and any(c in include for c in children.get(s["key"], []))}
    include -= hollow
    out_sections = []
    for sec in sections:  # document order
        if sec["key"] not in include or sec["key"] in hollow:
            continue
        entry = {
            # `key` names the files (assembled/<key>.md); `section_key` is the
            # key the server persists, when the live work has its own scheme
            # (« q50-a1 ») that a two-work dir cannot use as file names.
            "section_key": sec.get("section_key", sec["key"]),
            "parent_key": None,
            "title": edition_title(sec["title"]),
            "slug": sec.get("slug", sec["key"]),
            "section_type": sec["type"],
            "show_section_label": sec.get("show_section_label", True),
            "canonical_locus": sec.get("canonical_locus"),
            "commented_locus": sec.get("commented_locus"),
            "texts": [],
        }
        loc = sec.get("canonical_locus")
        if loc is not None and not re.fullmatch(r"[^./]+\.[^./]+(?:/[^./]+\.[^./]+)*", str(loc)):
            # the platform's parse_locus_path: type.ordinal steps joined by "/" (« liber.1/caput.2 »);
            # a bare « textus » passed every local gate and only staging refused it (Aristotle, 2026-12-19)
            errors.append(f"{sec['key']}: canonical_locus {loc!r} is not type.ordinal steps (« textus.1 »)")
        if "sequence" in sec:  # absent: the server places it in list order
            entry["sequence"] = sec["sequence"]
        if sec.get("citation"):
            entry["citation"] = sec["citation"]
        parent = sec.get("parent")
        while parent in hollow:  # a hollow division hands its children up
            parent = (by_key.get(parent) or {}).get("parent")
        if parent:
            if parent in include:
                entry["parent_key"] = by_key[parent].get("section_key", parent)
            elif mode == "append_sections" and by_key[parent].get("live_path"):
                entry["parent_path"] = by_key[parent]["live_path"]
            else:
                errors.append(f"{sec['key']}: parent {parent} is neither in the batch nor live_path")
        titles = {lang: t for lang, t in (sec.get("title_translations") or {}).items() if lang in languages}
        for lang in languages:
            if lang != source_lang and not str(titles.get(lang) or "").strip():
                errors.append(f"{sec['key']}: missing nonblank title_translations[{lang!r}] for staged translation (including parent headings)")
        if titles:
            entry["title_translations"] = titles
        if sec["key"] in wanted:
            la_path = work_dir / "assembled" / f"{sec['key']}.md"
            if la_path.exists():
                la = la_path.read_text(encoding="utf-8").strip()
                la_blocks = len(blocks(la))
                # A division with a title and no words of its own (Scotus Academicus XII's
                # « TRACTATUS TERTIUS », whose preface is a section) is a bare container:
                # texts: [], never an empty text, which the schema refuses.
                bare = not la and any(x.get("parent") == sec["key"] for x in sections)
                for lang in ([] if bare else languages):
                    name = (sec.get("text_sources") or {}).get(lang, lang)
                    src = sources.get(name)
                    if not src:
                        errors.append(f"work.json manifest.sources has no {name!r} source")
                        continue
                    if lang == source_lang:
                        content = la
                        role = "transcription"
                    else:
                        tpath = work_dir / f"translation-{lang}" / f"{sec['key']}.md"
                        if not tpath.exists():
                            errors.append(f"{sec['key']}: no {tpath.relative_to(work_dir)}")
                            continue
                        content = tpath.read_text(encoding="utf-8").strip()
                        role = "translation"
                        if len(blocks(content)) != la_blocks:
                            errors.append(f"{sec['key']}: {lang} has {len(blocks(content))} blocks, "
                                          f"{source_lang} has {la_blocks}")
                    text = {"language": lang, "content": content, "source_key": src["source_key"],
                            "role": role, "license_code": src["license_code"],
                            "rights_basis": src["rights_basis"]}
                    if src.get("license_url"):
                        text["license_url"] = src["license_url"]
                    if src.get("attribution_text"):
                        text["attribution_text"] = src["attribution_text"]
                    loc = (sec.get("source_locator") or locator(sec, by_key)) if role == "transcription" \
                        else sec.get("slug", sec["key"])
                    if loc:
                        text["source_locator"] = loc
                    entry["texts"].append(text)
            elif (sec["type"] not in (structure.get("node_types") or []) and not sec.get("node")
                  and not any(x.get("parent") == sec["key"] for x in sections)):
                errors.append(f"{sec['key']}: no assembled/{sec['key']}.md")
        out_sections.append(entry)

    work = dict(work_meta)
    if mode == "create":
        work.setdefault("align_parallel_paragraphs", len(languages) > 1)
        if set(work) - CREATE_WORK_KEYS:
            errors.append(f"work.json manifest work fields the platform refuses: "
                          f"{sorted(set(work) - CREATE_WORK_KEYS)} (remove them)")
    else:
        # work.json's work block is the create-time record; a live work takes only
        # these, and its own fields change through update_work
        work = {k: v for k, v in work.items() if k in APPEND_WORK_KEYS}
    work["import_mode"] = mode
    work["sections"] = out_sections
    n_text = sum(1 for s in out_sections if s["texts"])
    words = sum(len(t["content"].split()) for s in out_sections for t in s["texts"] if t["language"] == source_lang)
    return work, n_text, words


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("work_dir", type=Path)
    ap.add_argument("--mode", choices=["create", "append_sections", "attach_facsimile"], required=True)
    ap.add_argument("--languages", help="comma-separated; default: each work's own (work.json), or la")
    ap.add_argument("--sections", help="comma-separated section keys (default: all)")
    ap.add_argument("--batch-slug", help="override work.json manifest.batch_slug")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--with-facsimile", action="store_true",
                    help="append_sections: carry facsimile-manifest.json (the whole work's scans)")
    ap.add_argument("--update-work", type=Path, metavar="JSON",
                    help="append_sections: a guarded {expected, set} on the work's own fields "
                         "(is_complete, description) for the batch that completes it")
    ap.add_argument("--edit-work", type=Path, action="append", default=[], metavar="JSON",
                    help="include an edit-mode work from a guarded operations JSON file (repeatable)")
    ap.add_argument("--work-slug", help="attach_facsimile on a legacy work (no work.json): its live slug")
    ap.add_argument("--title", help="attach_facsimile on a legacy work: the live work's title")
    args = ap.parse_args()
    keys = [k.strip() for k in args.sections.split(",")] if args.sections else None
    langs = [l.strip() for l in args.languages.split(",")] if args.languages else None
    manifest = build(args.work_dir, args.mode, langs, keys,
                     with_facsimile=args.with_facsimile, work_slug=args.work_slug, title=args.title)
    version = re.search(r"-v(\d+)$", args.out.stem)
    if args.batch_slug:
        manifest["batch_slug"] = args.batch_slug
    elif version and int(version[1]) > 1:
        # A slug is consumed by its first submission, so a revision (manifest-v2.json) needs its own:
        # the file's version replaces or extends the slug's (a v2 under the old slug was refused with HTTP 409).
        manifest["batch_slug"] = re.sub(r"(-v\d+)?$", version[0], manifest["batch_slug"], count=1)
    if args.update_work:
        if args.mode != "append_sections" or len(manifest["works"]) != 1:
            ap.error("--update-work goes on a single-work append_sections batch")
        manifest["works"][0]["update_work"] = json.loads(args.update_work.read_text(encoding="utf-8"))
    for edit_path in args.edit_work:
        edit = json.loads(edit_path.read_text(encoding="utf-8"))
        if (not isinstance(edit, dict) or edit.get("import_mode") != "edit"
                or not isinstance(edit.get("slug"), str) or not edit["slug"]
                or not isinstance(edit.get("operations"), list) or not edit["operations"]):
            ap.error("--edit-work needs an edit-mode work with a slug and nonempty operations")
        if any(w.get("slug") == edit["slug"] for w in manifest["works"]):
            ap.error("--edit-work cannot repeat a work slug in the batch")
        manifest["works"].append(edit)
    # before the facsimile is anchored to this text (build's next step), and before preflight asks
    linked = scripture.link_manifest(manifest)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if (args.work_dir / "work.json").exists():
        from exscriptor.build import record
        record(args.work_dir, args.out)
    secs = manifest["works"][0].get("sections", [])
    pages = manifest["works"][0].get("facsimile") or []
    print(f"{args.out}: {len(secs)} sections, {sum(len(s['texts']) for s in secs)} texts, "
          f"{len(pages)} facsimile entries, {len(linked)} Scripture citation(s) linked")
    print(f"next: python3 -m exscriptor.alignment screen {args.out} ... ; python3 -m exscriptor.preflight {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
