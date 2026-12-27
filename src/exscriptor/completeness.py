"""How much of a work each of its languages covers, live and after a batch.

    python3 -m exscriptor.completeness                       # every live work with a partial language
    python3 -m exscriptor.completeness <slug>                # one live work, the missing sections named
    python3 -m exscriptor.completeness --manifest m.json     # the works as the batch would leave them

The reader counts a language's sections against the sections that hold any text, and marks the
language partial below 100%. Preflight's ``completeness`` gate counts the same way on the live work
plus the batch, and refuses a batch that adds a language, or a section, and leaves that language
partial: a section added in Greek alone made a finished translation 89% complete, and the agent
reported the work ready. A gap that is meant (a translation staged in parts, a translator who stops
early) is waived with its reason.
"""
from __future__ import annotations

import json
import math
import urllib.parse
from pathlib import Path
from typing import Annotated, Optional

import typer

from exscriptor import facsimile, snapshot

NAMED = 6  # sections named in a finding


def share(done: float, whole: float) -> str:
    """A percentage that says 100% only for the whole."""
    if done >= whole:
        return "100%"
    return f"{math.floor(1000 * done / whole) / 10:g}%"


def live_works(api: str | None = None) -> dict[str, list[dict]]:
    """{slug: its sections with ``id`` and ``text_bytes`` per language} for every live work."""
    return {w["slug"]: w["sections"] for w in snapshot.get(_api(api), "/api/works/text-inventory")}


def _api(api: str | None) -> str:
    return api or snapshot.credential("SCHOLA_API_URL", required=False) or snapshot.API


def live_sections(slug: str, inventory: dict[str, list[dict]], api: str | None = None) -> dict:
    """{section id: {title, path, texts: {language: bytes}}} of a live work; empty when it is not live."""
    if slug not in inventory:
        return {}
    texts = {s["id"]: {k: n for k, n in (s.get("text_bytes") or {}).items() if n} for s in inventory[slug]}
    out: dict = {}

    def walk(nodes, parent):
        for s in nodes:
            path = f"{parent}/{s.get('slug')}" if parent else str(s.get("slug"))
            out[s["id"]] = {"title": s.get("title") or "", "path": path, "texts": texts.get(s["id"], {})}
            walk(s.get("children") or [], path)

    walk(snapshot.get(_api(api), f"/api/works/{urllib.parse.quote(slug)}/outline").get("sections") or [], "")
    return out


def _sizes(section: dict) -> dict[str, int]:
    return {t["language"]: len(t["content"].encode()) for t in section.get("texts") or []
            if t.get("language") and str(t.get("content") or "").strip()}


def _added(node):
    """Every section an add_sections operation creates, at any depth."""
    if isinstance(node, dict):
        if "section_key" in node or "texts" in node:
            yield node
        for v in node.values():
            yield from _added(v)
    elif isinstance(node, list):
        for v in node:
            yield from _added(v)


def apply(work: dict, live: dict) -> dict:
    """The live sections as this manifest work leaves them."""
    state = {k: {**v, "texts": dict(v["texts"])} for k, v in live.items()}
    by_path = {v["path"]: k for k, v in live.items()}

    def put(key, path, section):
        old = state.get(key) or {"title": section.get("title") or "", "path": path, "texts": {}}
        state[key] = {**old, "texts": {**old["texts"], **_sizes(section)}}

    sections = work.get("sections") or []
    paths = {id(s): p for p, s in facsimile.section_paths(sections)[0].items()}
    for i, s in enumerate(sections):
        path = paths.get(id(s)) or f"{s.get('slug')} #{i}"
        if s.get("parent_path"):
            path = f"{s['parent_path']}/{path}"
        put(s.get("existing_section_id") or by_path.get(path, path), path, s)
    for n, o in enumerate(work.get("operations") or []):
        if o.get("op") == "put_text":
            put(o.get("section_id"), f"section {o.get('section_id')}", {"texts": [o]})
        elif o.get("op") == "delete_section":
            state.pop(o.get("section_id"), None)
        elif o.get("op") == "add_sections":
            for i, s in enumerate(_added(o.get("sections") or [])):
                put(("added", n, i), str(s.get("slug") or s.get("section_key")), s)
    return state


def measure(state: dict) -> dict[str, dict]:
    """{language: sections with it, sections with any text, share of the text, sections without it}.
    A section weighs what its longest text weighs."""
    full = [s for s in state.values() if s["texts"]]
    weight = [max(s["texts"].values()) for s in full]
    out = {}
    for lang in sorted({k for s in full for k in s["texts"]}):
        have = [lang in s["texts"] for s in full]
        out[lang] = {"sections": sum(have), "of": len(full), "percent": share(sum(have), len(full)),
                     "text": share(sum(w for w, h in zip(weight, have) if h), sum(weight)),
                     "lacks": [s["path"] for s, h in zip(full, have) if not h]}
    return out


def line(slug: str, found: dict[str, dict]) -> str:
    return f"{slug}: " + ("; ".join(f"{lang} {m['percent']} ({m['sections']} of {m['of']} sections, {m['text']} of the text)"
                                    for lang, m in found.items()) or "no text")


def check(manifest: dict, companions: list[dict] = (), api: str | None = None) -> tuple[list[str], dict[str, dict]]:
    """The gate's findings, and each work's languages after the batch (with its companions)."""
    findings, after = [], {}
    works = manifest.get("works") or []
    inventory = live_works(api) if any(w.get("import_mode") != "create" for w in works) else {}
    for w in works:
        slug = str(w.get("slug"))
        if slug in after:
            continue  # its other entries were applied with the first
        before = state = live_sections(slug, inventory, api)
        for part in [*works, *(c for m in companions for c in m.get("works") or [])]:
            if str(part.get("slug")) == slug:
                state = apply(part, state)
        had, has = measure(before), measure(state)
        after[slug] = has
        for lang, m in has.items():
            lacked = set(had.get(lang, {}).get("lacks", ()))
            adds = any(lang in s["texts"] and lang not in before.get(k, {"texts": {}})["texts"] for k, s in state.items())
            # a correction of a text that stands neither opens the gap nor claims to close it
            if m["lacks"] and (adds or (before and set(m["lacks"]) - lacked)):
                more = len(m["lacks"]) - NAMED
                findings.append(
                    f"{slug}: after this batch {lang} covers {m['sections']} of {m['of']} sections ({m['percent']}); "
                    f"without it: {', '.join(m['lacks'][:NAMED])}{f' and {more} more' if more > 0 else ''}")
    return findings, after


def main(slug: Annotated[Optional[str], typer.Argument(help="A live work (default: every live work)")] = None,
         manifest: Annotated[Optional[Path], typer.Option(help="Measure this batch's works as it would leave them")] = None) -> None:
    """What share of the work each language covers; exits 1 when one is partial."""
    if manifest:
        found = check(json.loads(manifest.read_text(encoding="utf-8")))[1]
    elif slug:
        inventory = live_works()
        if slug not in inventory:
            raise SystemExit(f"REFUSED: no live work {slug}")
        found = {slug: measure(live_sections(slug, inventory))}
    else:
        found = {k: measure({s["id"]: {"path": str(s["id"]), "texts": {x: n for x, n in (s.get("text_bytes") or {}).items() if n}}
                             for s in v}) for k, v in live_works().items()}
    partial = {k: v for k, v in found.items() if any(m["lacks"] for m in v.values())}
    for k, v in (partial if not (slug or manifest) else found).items():
        print(line(k, v))
        if slug or manifest:
            for lang, m in v.items():
                for path in m["lacks"]:
                    print(f"  no {lang}: {path}")
    if not (slug or manifest):
        print(f"{len(partial)} of {len(found)} live works have a partial language")
    raise typer.Exit(1 if partial else 0)


if __name__ == "__main__":
    typer.run(main)
