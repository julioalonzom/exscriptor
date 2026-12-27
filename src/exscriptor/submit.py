"""Stage a manifest as a pending batch, with your corpus-import key.

    python3 -m exscriptor.submit <work>/manifests/<stem>.json [--supersedes-batch-id N] [--after-batch-id N]

Refuses, before anything is sent, a manifest without a passing preflight
report bound to its exact bytes (``exscriptor.preflight``), a source of ours
under the wrong licence (``exscriptor.licence``), and a declared author the
library already holds, and a second pending batch of ours on a work unless
``--after-batch-id`` names the one it is built on (when the library can be
read; otherwise it warns and goes on). The server then applies the batch inside a rolled-back
transaction, so every error approval would raise comes back now.

Prints the batch (id, status, validation report) as JSON and appends it to
``<work>/staged.jsonl``, which ``exscriptor.status`` and
``exscriptor.batch_status`` read. Exit 2 when the batch was staged with a
warning: a warning is a defect, so stage a revision before reporting it done.

``SCHOLA_IMPORT_TOKEN`` and ``SCHOLA_API_URL`` come from the environment or
the ``.env`` file ``exscriptor.credentials`` reads. The key is never printed.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Optional

import typer
from typing_extensions import Annotated

from exscriptor import facsimile, https, licence, preflight, release, validate, work_series
from exscriptor.credentials import credential
from exscriptor.manifest import API, existing_authors

app = typer.Typer(add_completion=False)


def summarize(manifest: dict) -> dict:
    works = manifest.get("works") or []
    sections = [s for w in works for s in w.get("sections") or []]
    texts = [t for s in sections for t in s.get("texts") or []]
    return {"batch_slug": manifest.get("batch_slug"), "title": manifest.get("title"),
            "source_count": len(manifest.get("sources") or []), "work_count": len(works),
            "section_count": len(sections), "text_count": len(texts),
            "languages": sorted({t["language"] for t in texts if isinstance(t.get("language"), str)})}


def post(api: str, token: str, manifest: dict, timeout: float,
         supersedes_batch_id: int | None = None) -> dict:
    body = {"manifest": manifest}
    if supersedes_batch_id is not None:
        # workflow metadata: never part of the manifest or its content hash
        body["supersedes_batch_id"] = supersedes_batch_id
    req = urllib.request.Request(
        f"{api.rstrip('/')}/api/corpus-imports", data=json.dumps(body).encode("utf-8"), method="POST",
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json",
                 "Accept": "application/json"})
    try:
        with https.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        sys.exit(f"Submission failed with HTTP {e.code}: {e.read().decode('utf-8', 'replace')}")
    except OSError as e:  # URLError, a timeout, a reset: the server may still have staged it
        sys.exit(f"Submission of {manifest.get('batch_slug')} got no answer ({e}). It may be staged: "
                 f"send the same file again with the same flags, which the platform treats as a retry, not a second batch.")
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        sys.exit(f"API returned non-JSON: {raw[:500]}")
    if not isinstance(data, dict):
        sys.exit(f"API returned an unexpected response: {raw[:500]}")
    return data


def record_staged(manifest_path: Path, batch: dict, after_batch_ids: list[int] | None = None) -> None:
    line = {"batch_id": batch.get("id"), "status": batch.get("status"), "manifest": manifest_path.name,
            "sha256": hashlib.sha256(manifest_path.read_bytes()).hexdigest(),
            "supersedes_batch_id": batch.get("supersedes_batch_id"),
            # the platform does not hold this order: the record is where it is kept
            **({"after_batch_ids": after_batch_ids} if after_batch_ids else {}),
            "at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")}
    with (preflight.default_work_dir(manifest_path) / "staged.jsonl").open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(line) + "\n")


def coverage(manifest_path: Path) -> dict:
    """What preflight measured: each work's languages after the batch (``exscriptor.completeness``)."""
    path = preflight.report_path(manifest_path)
    report = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    return (report.get("info") or {}).get("completeness") or {}


def refusals(manifest_path: Path, manifest: dict, api: str) -> list[str]:
    """Everything that stops a batch before it is sent."""
    if refusal := preflight.verify(manifest_path):
        return [refusal]
    found = licence.manifest_problems(manifest)
    for w in manifest.get("works") or []:
        found += facsimile.validate_rows(w, require_sha256=True)
    try:
        found += existing_authors(manifest.get("authors") or [], api)
    except OSError as e:
        # the server merges a known author by name with a warning, which exits 2 below
        print(f"warning: could not check the declared authors against the library ({e})", file=sys.stderr)
    ws_findings, ws_offline = work_series.check_manifest_work_series(
        manifest, api=api, check_live=True
    )
    found += ws_findings
    for note in ws_offline:
        # the server also warns on ungrouped multi-volume works, which exits 2 below
        print(f"warning: {note}", file=sys.stderr)
    return found


_PAGE = 100  # the listing's largest page


def pending_on_its_works(manifest: dict, api: str, token: str, expected: frozenset[int | None] = frozenset(),
                         timeout: float = 30) -> list[str]:
    """Our pending batches on a work this manifest changes, other than the
    ``expected`` ones (the batch it corrects, the batches it is built on). A
    second batch nobody ordered after the first is built on text the first
    changes, and the two cannot both land. Best effort: it reads, then the
    caller sends, so two submissions at the same moment can still both stage."""
    slugs = {w.get("slug") for w in manifest.get("works") or []} - {None}
    if not slugs:
        return []
    pending: list[dict] = []
    while True:
        req = urllib.request.Request(
            f"{api.rstrip('/')}/api/corpus-imports?status=pending&include_manifest=false"
            f"&limit={_PAGE}&offset={len(pending)}",
            headers={"Authorization": f"Bearer {token}", "Accept": "application/json"})
        with https.urlopen(req, timeout=timeout) as resp:
            page = json.load(resp)
        items = page.get("items") if isinstance(page, dict) else None
        if not isinstance(items, list) or not all(
                isinstance(b, dict) and isinstance(b.get("id"), int) and isinstance(b.get("work_slugs"), list)
                for b in items):
            # also a platform older than the light listing, whose items carry manifests instead
            raise ValueError("the pending listing is not in the shape this version reads")
        pending += items
        if len(items) < _PAGE:  # a full page may have another behind it, whatever `total` says
            break
    # an older revision of a pending batch is not in the way, nor is a retry of this one
    passed_over = {b.get("supersedes_batch_id") for b in pending} | expected
    return [
        f"batch {b['id']} ({b.get('batch_slug')}) is pending on {', '.join(sorted(shared))}: wait for its "
        f"decision, pass --supersedes-batch-id {b['id']} if this batch corrects it, or "
        f"--after-batch-id {b['id']} if this batch is built on it and must be approved after it"
        for b in pending
        if (shared := slugs & set(b["work_slugs"])) and b["id"] not in passed_over
        and b.get("batch_slug") != manifest.get("batch_slug")
    ]


@app.command()
def main(
    manifest: Annotated[Path, typer.Argument(help="The manifest preflight passed")],
    supersedes_batch_id: Annotated[Optional[int], typer.Option(
        help="The pending batch this one corrects (same works, same owner, still the tip)")] = None,
    after_batch_id: Annotated[Optional[list[int]], typer.Option(
        help="A pending batch on the same work that this one is built on (repeatable). The platform does not "
             "enforce the order: say in the batch summary which batch is approved first")] = None,
    timeout: Annotated[float, typer.Option(help="Seconds to wait for the staging report")] = 120,
    dry_run: Annotated[bool, typer.Option("--dry-run", help="Validate via /api/corpus-imports/validate without staging")] = False,
) -> None:
    """Stage the manifest as a pending batch and record it in staged.jsonl."""
    if not manifest.is_file():
        sys.exit(f"REFUSED: no such manifest: {manifest}")
    if found := release.problems():
        sys.exit("REFUSED:\n  " + "\n  ".join(found))
    token = credential("SCHOLA_IMPORT_TOKEN")
    if not token.startswith("stci_"):
        sys.exit("SCHOLA_IMPORT_TOKEN should start with stci_")
    api = credential("SCHOLA_API_URL", required=False) or API
    path = manifest.resolve()
    try:
        m = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        sys.exit(f"Invalid JSON in {path}: {e}")
    if found := refusals(path, m, api):
        sys.exit("REFUSED:\n  " + "\n  ".join(found))
    try:
        found = pending_on_its_works(m, api, token, frozenset([supersedes_batch_id, *(after_batch_id or [])]))
    except (OSError, ValueError, TypeError) as e:  # unreachable, not JSON, or not the listing's shape
        print(f"warning: could not check for a pending batch on the same works ({e})", file=sys.stderr)
    if found:
        sys.exit("REFUSED:\n  " + "\n  ".join(found))
    if dry_run:
        res = validate.validate_manifest(
            m, api=api, token=token, supersedes_batch_id=supersedes_batch_id, timeout=timeout
        )
        json.dump({"submitted": summarize(m), "validation": res}, sys.stdout, ensure_ascii=False, indent=2)
        sys.stdout.write("\n")
        for err in res.get("errors") or []:
            print(f"ERROR: {err}", file=sys.stderr)
        warnings = [w for w in res.get("warnings") or [] if not validate.refreshes_pages(w, m)]
        for w in warnings:
            print(f"WARNING: {w}", file=sys.stderr)
        if res["status"] in ("invalid", "offline"):
            if res["status"] == "offline":
                print(f"ERROR: {res.get('reason')}", file=sys.stderr)
            raise typer.Exit(1)
        raise typer.Exit(2 if warnings else 0)
    resp = post(api, token, m, timeout, supersedes_batch_id)
    batch = {k: resp.get(k) for k in ("id", "status", "batch_slug", "title", "content_hash",
                                      "validation_report", "supersedes_batch_id",
                                      "superseded_by_batch_id", "is_current_revision")}
    record_staged(path, batch, after_batch_id)
    json.dump({"submitted": summarize(m), "batch": batch, "after_batch": coverage(path)}, sys.stdout,
              ensure_ascii=False, indent=2)
    sys.stdout.write("\n")
    # a page-list refresh that drops no leaf is no defect (validate.refreshes_pages)
    warnings = [w for w in (resp.get("validation_report") or {}).get("warnings") or []
                if not validate.refreshes_pages(w, m)]
    for w in warnings:
        print(f"WARNING (fix with a revision): {w}", file=sys.stderr)
    raise typer.Exit(2 if warnings else 0)


if __name__ == "__main__":
    app()
