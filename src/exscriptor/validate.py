"""Authoritative read-only server validation for corpus-import manifests.

    python3 -m exscriptor.validate <work>/manifests/<stem>.json [--supersedes-batch-id N]

Calls ``POST /api/corpus-imports/validate`` with the corpus-import or
editorial-review token so agents and external contributors run the server's
exact schema, engine, facsimile, revision-link, and ``text_screen`` checks
without creating a pending batch or needing a checkout of ``vetera-novis``.

When used inside ``exscriptor.preflight``, offline runs (no ``stci_`` token,
unreachable API, or ``--offline``) record a skipped/offline note in the
report's ``info`` section without breaking offline preflight; such a report
cannot stage (``preflight.verify`` refuses it), since the review page's warnings
were never seen.
"""
from __future__ import annotations

import json
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Optional

import typer
from typing_extensions import Annotated

from exscriptor import https
from exscriptor.credentials import credential
from exscriptor.manifest import API

TOKEN_ENV_NAMES = (
    "SCHOLA_IMPORT_TOKEN",
    "SCHOLA_EDITORIAL_REVIEW_TOKEN",
    "SCHOLA_REVIEW_TOKEN",
)


def resolve_token(explicit: str | None = None) -> str | None:
    if explicit:
        return explicit.strip() or None
    for name in TOKEN_ENV_NAMES:
        val = credential(name, required=False)
        if val and val.strip():
            return val.strip()
    return None


def _parse_422(raw: str) -> list[str]:
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return [f"HTTP 422: {raw[:400]}"]
    detail = data.get("detail") if isinstance(data, dict) else None
    if isinstance(detail, list):
        out: list[str] = []
        for item in detail:
            if isinstance(item, dict):
                loc = ".".join(str(p) for p in (item.get("loc") or ()))
                msg = str(item.get("msg") or item)
                out.append(f"{loc}: {msg}" if loc else msg)
            else:
                out.append(str(item))
        return out or [f"HTTP 422: {raw[:400]}"]
    if detail is not None:
        return [f"HTTP 422: {detail}"]
    return [f"HTTP 422: {raw[:400]}"]


def validate_manifest(
    manifest: dict,
    *,
    api: str | None = None,
    token: str | None = None,
    supersedes_batch_id: int | None = None,
    timeout: float = 120.0,
) -> dict:
    """POST ``manifest`` to ``/api/corpus-imports/validate``.

    Returns a dict with ``status`` in ``{"ok", "warnings", "invalid", "offline"}``,
    plus ``errors``, ``warnings``, ``screen_findings``, and ``validation_report``
    (or ``reason`` when ``status == "offline"``).
    """
    tok = resolve_token(token)
    if not tok:
        return {
            "status": "offline",
            "reason": "no SCHOLA_IMPORT_TOKEN configured",
            "errors": [],
            "warnings": [],
            "screen_findings": [],
        }
    if not tok.startswith("stci_"):
        return {
            "status": "invalid",
            "valid": False,
            "errors": ["validation token must start with stci_"],
            "warnings": [],
            "screen_findings": [],
        }
    base = (api or credential("SCHOLA_API_URL", required=False) or API).rstrip("/")
    body: dict = {"manifest": manifest}
    if supersedes_batch_id is not None:
        body["supersedes_batch_id"] = supersedes_batch_id
    req = urllib.request.Request(
        f"{base}/api/corpus-imports/validate",
        data=json.dumps(body).encode("utf-8"),
        method="POST",
        headers={
            "Authorization": f"Bearer {tok}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
    )
    started = time.monotonic()

    def unfinished(why) -> str:  # a big batch's dry run outlives the gateway: not a defect of the batch
        return (f"the platform's dry run did not finish ({why} after {time.monotonic() - started:.0f} s): "
                "not a defect of the batch; run again")

    try:
        for attempt in range(3):  # a dropped connection, not a slow answer; the dry run writes nothing
            try:
                with https.urlopen(req, timeout=timeout) as resp:
                    raw = resp.read().decode("utf-8")
                break
            except OSError as e:
                if isinstance(e, urllib.error.HTTPError) or attempt == 2 \
                        or not isinstance(getattr(e, "reason", e), ConnectionError):
                    raise
                time.sleep(2 ** attempt)
    except urllib.error.HTTPError as e:
        raw_err = e.read().decode("utf-8", "replace")
        if e.code == 422:
            return {
                "status": "invalid",
                "valid": False,
                "errors": _parse_422(raw_err),
                "warnings": [],
                "screen_findings": [],
            }
        if e.code == 404:
            return {
                "status": "offline",
                "reason": "server does not expose /api/corpus-imports/validate (HTTP 404)",
                "errors": [],
                "warnings": [],
                "screen_findings": [],
            }
        if e.code in (401, 403):
            return {
                "status": "invalid",
                "valid": False,
                "errors": [f"server refused validation token (HTTP {e.code}): {raw_err[:300]}"],
                "warnings": [],
                "screen_findings": [],
            }
        return {
            "status": "offline",
            "reason": (unfinished(f"HTTP {e.code}") if e.code in (502, 504, 524)
                       else f"server validation unavailable (HTTP {e.code}): {raw_err[:200]}"),
            "errors": [],
            "warnings": [],
            "screen_findings": [],
        }
    except OSError as e:
        return {
            "status": "offline",
            "reason": (unfinished("timed out") if isinstance(getattr(e, "reason", e), TimeoutError)
                       else f"server unreachable ({e})"),
            "errors": [],
            "warnings": [],
            "screen_findings": [],
        }

    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return {
            "status": "offline",
            "reason": f"API returned non-JSON: {raw[:200]}",
            "errors": [],
            "warnings": [],
            "screen_findings": [],
        }
    if not isinstance(data, dict):
        return {
            "status": "offline",
            "reason": f"API returned unexpected payload: {raw[:200]}",
            "errors": [],
            "warnings": [],
            "screen_findings": [],
        }

    errors = list(data.get("errors") or [])
    warnings = list(data.get("warnings") or [])
    screen_findings = list(data.get("screen_findings") or [])
    valid = bool(data.get("valid", not errors))
    status = "invalid" if (not valid or errors) else ("warnings" if warnings else "ok")
    return {
        "status": status,
        "valid": valid,
        "errors": errors,
        "warnings": warnings,
        "screen_findings": screen_findings,
        "validation_report": data.get("validation_report"),
        "seconds": round(time.monotonic() - started, 1),
    }


REPLACES = re.compile(r"Work (\S+): facsimile replaces (\d+) existing pages")


def refreshes_pages(warning: str, manifest: dict) -> bool:
    """The import engine's "facsimile replaces N existing pages" for a ``set_facsimile`` that
    files at least N pages: an edit batch re-sending the page list with new text offsets drops
    no leaf (the coverage gate holds the sequence), so the warning is not a finding."""
    m = REPLACES.fullmatch(warning)
    if not m:
        return False
    pages = [p for w in manifest.get("works") or [] if w.get("slug") == m[1]
             for op in w.get("operations") or [] if op.get("op") == "set_facsimile" for p in op.get("pages") or []]
    return len({p.get("filename") for p in pages}) >= int(m[2])


def gate_server_validate(
    manifest: dict,
    *,
    offline: bool = False,
    api: str | None = None,
    token: str | None = None,
    supersedes_batch_id: int | None = None,
    timeout: float = 120.0,
) -> tuple[list[str], dict]:
    """Preflight gate wrapper: returns ``(findings, info)``.

    Offline or tokenless runs return ``([], {"skipped": ...})`` so offline
    preflight and unit tests never fail for lack of network access.
    """
    if offline:
        return [], {"skipped": "offline"}
    res = validate_manifest(
        manifest,
        api=api,
        token=token,
        supersedes_batch_id=supersedes_batch_id,
        timeout=timeout,
    )
    if res["status"] == "offline":
        return [], {"skipped": res["reason"]}
    findings = [f"error: {e}" for e in res["errors"]] + [
        f"warning: {w}" for w in res["warnings"] if not refreshes_pages(w, manifest)
    ]
    info = {
        "valid": res["valid"],
        "errors": len(res["errors"]),
        "warnings": len(res["warnings"]),
        "screen_findings": len(res["screen_findings"]),
        "seconds": res.get("seconds"),  # a refused request (422, 401) carries no time
    }
    return findings, info


app = typer.Typer(add_completion=False)


@app.command()
def main(
    manifest: Annotated[Path, typer.Argument(help="Manifest JSON to validate against the server")],
    supersedes_batch_id: Annotated[
        Optional[int],
        typer.Option(help="Optional pending batch id this revision would supersede"),
    ] = None,
    timeout: Annotated[float, typer.Option(help="Seconds to wait for validation")] = 120.0,
    as_json: Annotated[bool, typer.Option("--json", help="Print the raw JSON result")] = False,
) -> None:
    """Validate a manifest against POST /api/corpus-imports/validate without staging."""
    if not manifest.is_file():
        sys.exit(f"REFUSED: no such manifest: {manifest}")
    tok = resolve_token()
    if not tok:
        sys.exit("SCHOLA_IMPORT_TOKEN (or SCHOLA_EDITORIAL_REVIEW_TOKEN) is not set")
    if not tok.startswith("stci_"):
        sys.exit("validation token must start with stci_")
    try:
        m = json.loads(manifest.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        sys.exit(f"Invalid JSON in {manifest}: {e}")
    res = validate_manifest(
        m,
        token=tok,
        supersedes_batch_id=supersedes_batch_id,
        timeout=timeout,
    )
    if as_json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        if res["status"] == "offline":
            sys.exit(f"Validation unavailable: {res['reason']}")
        for e in res["errors"]:
            print(f"ERROR: {e}", file=sys.stderr)
        for w in res["warnings"]:
            print(f"WARNING: {w}", file=sys.stderr)
        if res["status"] == "ok":
            print(f"VALID: {manifest.name} (0 errors, 0 warnings)")
    if res["status"] == "invalid" or res["status"] == "offline":
        raise typer.Exit(1)
    if res["status"] == "warnings":
        raise typer.Exit(2)


if __name__ == "__main__":
    app()
