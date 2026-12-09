"""Review a pending batch or correction on Vetera Novis, with your
editorial-review key, and stage your recommendation or proposed fix.

    python3 -m exscriptor.editorial queue batch --output Q.json
    python3 -m exscriptor.editorial get-item batch 123 --output ITEM.json
    python3 -m exscriptor.editorial sample-batch ITEM.json --output SAMPLE.json
    python3 -m exscriptor.editorial get-page 123 <sha256> --output PAGE.webp
    python3 -m exscriptor.editorial source <source-key> --output SOURCE.json
    python3 -m exscriptor.editorial screen ITEM.json [--review REVIEW.json]
    python3 -m exscriptor.editorial clean ITEM.json --output EDITS.json   (a batch)
    python3 -m exscriptor.editorial diff ITEM.json [--review REVIEW.json]
    python3 -m exscriptor.editorial validate-review REVIEW.json
    python3 -m exscriptor.editorial stage-review batch 123 REVIEW.json --idempotency-key K --output R.json
    python3 -m exscriptor.editorial preview batch 123 [--proposal-id N] --output P.json

A kind is ``batch`` (agent batches and website-form submissions alike) or
``correction``. Fetched evidence is unpublished: every ``--output`` is a new
file only you can read, refused before anything is sent if it exists.
``screen``, ``clean`` and ``diff`` read a saved item; ``screen`` and ``clean``
send a batch's texts to the platform's own check (``/api/text-screen``, no
key), so they report what the review pages show. A correction's screen is the
one get-item saved: the platform's, of what the edit adds. ``diff`` compares
texts only.

A review stages a recommendation (``approve``, ``reject``,
``request_revision``) or ``propose_revision`` with field edits. The platform
takes edits only from the Custos's key; every other key recommends.
Nothing here publishes: the Custos decides.

``SCHOLA_EDITORIAL_REVIEW_TOKEN`` and ``SCHOLA_API_URL`` come from the
environment or the ``.env`` file ``exscriptor.credentials`` reads. The key is
never printed.
"""
from __future__ import annotations

import copy
import difflib
import json
import os
import random
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from enum import Enum
from pathlib import Path
from typing import Optional

import typer
from typing_extensions import Annotated

from exscriptor import https
from exscriptor.credentials import credential
from exscriptor.manifest import API

app = typer.Typer(add_completion=False, help=__doc__.split("\n\n")[0])

ROOT = "/api/editorial-review"
TOKEN = "SCHOLA_EDITORIAL_REVIEW_TOKEN"
RECOMMENDATIONS = ("approve", "reject", "request_revision", "propose_revision")
HASH = re.compile(r"[0-9a-f]{64}")
CHUNK = 3_000_000  # characters per screen request, under the server's limit
SHORT = 300  # a changed paragraph this short is printed whole


class Kind(str, Enum):
    batch = "batch"
    correction = "correction"


Output = Annotated[Path, typer.Option(help="A new file; refused if it exists")]
ItemFile = Annotated[Path, typer.Argument(help="The file get-item saved")]
ReviewFile = Annotated[Optional[Path], typer.Option(help="Read this review's candidate instead")]


def api() -> str:
    return (credential("SCHOLA_API_URL", required=False) or API).rstrip("/")


def request(method: str, path: str, *, token: str | None, body: object = None,
            idempotency_key: str | None = None, binary: bool = False) -> object:
    headers = {"Accept": "image/webp" if binary else "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    if idempotency_key:
        headers["Idempotency-Key"] = idempotency_key
    req = urllib.request.Request(f"{api()}{path}", data=data, headers=headers, method=method)
    try:
        with https.urlopen(req, timeout=120) as response:
            return response.read() if binary else json.load(response)
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        sys.exit(f"API request failed ({exc.code}): {detail}")


def fetch(method: str, path: str, **kwargs) -> object:
    return request(method, path, token=credential(TOKEN), **kwargs)


def fresh(output: Path) -> Path:
    """Refuse an existing output before anything is fetched or staged."""
    if output.exists():
        sys.exit(f"{output} exists: give a new file, so no evidence is overwritten")
    return output


def write_private(output: Path, data: bytes) -> None:
    try:
        fd = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except OSError as exc:
        sys.exit(f"Cannot write private evidence: {exc}")
    with os.fdopen(fd, "wb") as file:
        file.write(data)
    print(output)


def emit(value: object, output: Path) -> None:
    write_private(output, (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))


def load_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        sys.exit(f"Cannot read {path}: {exc}")


# --- the review a key stages -------------------------------------------------

def validate_review(value: object) -> list[str]:
    """What the platform would refuse in a review, said before it is sent."""
    if not isinstance(value, dict):
        return ["review must be a JSON object"]
    errors: list[str] = []
    recommendation = value.get("recommendation")
    if recommendation not in RECOMMENDATIONS:
        errors.append(f"recommendation must be one of {list(RECOMMENDATIONS)}")
    if not isinstance(value.get("summary"), str) or not value["summary"].strip():
        errors.append("summary must be a non-empty string")
    if not isinstance(value.get("original_content_hash"), str) or not HASH.fullmatch(
            value["original_content_hash"]):
        errors.append("original_content_hash must be the 64-character content_hash from get-item")
    if not isinstance(value.get("findings", []), list):
        errors.append("findings must be an array")
    edits = value.get("edits", [])
    if not isinstance(edits, list) or (recommendation == "propose_revision") != bool(edits):
        errors.append("edits must be a nonempty array for propose_revision and otherwise empty")
    elif any(
        not isinstance(edit, dict)
        or not isinstance(edit.get("path"), list)
        or not edit["path"]
        or any(type(part) not in (str, int) for part in edit["path"])
        or "value" not in edit
        or type(edit["value"]) not in (str, int, bool, type(None))
        for edit in edits
    ):
        errors.append("each edit needs the path of an existing field and a scalar value")
    retired = sorted(set(value) & {"proposed_payload", "proposed_source_url", "contributor_feedback",
                                   "rights_assessment", "quality_assessment"})
    if retired:
        errors.append(f"the platform no longer takes {', '.join(retired)}: put it in summary or findings")
    return errors


def load_review(path: Path) -> dict:
    review = load_json(path)
    if errors := validate_review(review):
        sys.exit("Invalid review:\n- " + "\n- ".join(errors))
    return review


# --- the batch sample --------------------------------------------------------

def sample_bands(items: list, rng: random.Random, per_band: int) -> list:
    """Draw without replacement from the beginning, middle and end."""
    bands = min(3, len(items))
    selected = []
    for band in range(bands):
        indices = list(range(len(items) * band // bands, len(items) * (band + 1) // bands))
        rng.shuffle(indices)
        selected.extend(items[index] for index in sorted(indices[:per_band]))
    return selected


def printed_page_key(label: str | None) -> tuple[int, str] | None:
    match = re.fullmatch(r"\s*(?:p(?:age)?\.?|f(?:ol)?\.?)?\s*([0-9]+)\s*([rv]?)\s*",
                         label or "", re.IGNORECASE)
    return (int(match[1]), match[2].lower()) if match else None


def scans_in_print_order(page_links: list[dict]) -> tuple[list[dict], str]:
    """One entry per physical scan with every section it serves; in printed
    order when the labels settle it, else in the order supplied."""
    scans: dict[tuple, dict] = {}
    for link in page_links:
        digest = link.get("sha256")
        identity = ("upload", digest) if digest else ("published", link["filename"])
        scan = scans.setdefault(identity, {**link, "section_links": []})
        scan["section_links"].append({
            "section_path": link["section_path"],
            "page_label": link.get("page_label"),
            "sequence": link.get("sequence", 0),
            "text_offset": link.get("text_offset"),
        })
    numbered: dict[tuple, dict] = {}
    for scan in scans.values():
        key = printed_page_key(scan.get("page_label"))
        if key is None or key in numbered or any(
                printed_page_key(link["page_label"]) != key for link in scan["section_links"]):
            return list(scans.values()), "manifest"
        numbered[key] = scan
    if not numbered:
        return [], "manifest"
    return [numbered[key] for key in sorted(numbered)], "print_label"


def sample_batch(item: dict, per_band: int) -> dict:
    """A reproducible sample: the same item always draws the same passages."""
    content_hash = item["content_hash"]
    if not HASH.fullmatch(content_hash):
        raise ValueError("expected the content_hash from get-item batch")
    rng = random.Random(content_hash)
    samples = []
    for work in item["payload"].get("works") or []:
        sections = list(work.get("sections") or [])
        pages = work.get("facsimile") or []
        edited_texts: dict[int, list] = {}
        for operation in work.get("operations") or []:
            if operation["op"] == "add_sections":
                sections.extend(operation["sections"])
            elif operation["op"] == "put_text":
                edited_texts.setdefault(operation["section_id"], []).append(operation)
            elif operation["op"] == "set_facsimile":
                pages = operation["pages"]
        sections.extend({"section_id": section_id, "texts": texts}
                        for section_id, texts in edited_texts.items())
        text_sections = [section for section in sections if section.get("texts")]
        scans, scan_order = scans_in_print_order(pages)
        samples.append({
            "slug": work["slug"],
            "import_mode": work.get("import_mode", "create"),
            "text_section_count": len(text_sections),
            "facsimile_page_count": len(pages),
            "distinct_scan_count": len(scans),
            "missing_text_offset_count": sum(page.get("text_offset") is None for page in pages),
            "scan_order": scan_order,
            "sections": sample_bands(text_sections, rng, per_band),
            "pages": sample_bands(scans, rng, per_band),
        })
    return {"batch_id": item["id"], "content_hash": content_hash, "per_band": per_band,
            "works": samples}


# --- reading the texts -------------------------------------------------------

def texts_of(item: dict, payload: dict) -> list[tuple[list, str, str, str]]:
    """(path, where, language, content) for every text of ``payload``."""
    if item["kind"] == "correction":
        context = (item.get("evidence") or {}).get("context") or {}
        content = payload.get("content")
        if not isinstance(content, str):
            return []
        where = context.get("section_title") or f"Correction {item['id']}"
        return [(["content"], where, context.get("edited_language") or "la", content)]
    found = []

    def walk(value, path, where):
        if isinstance(value, list):
            for i, child in enumerate(value):
                walk(child, [*path, i], where)
        elif isinstance(value, dict):
            where = value.get("title") or value.get("slug") or where
            if isinstance(value.get("language"), str) and isinstance(value.get("content"), str):
                found.append(([*path, "content"], f"{where} · {value['language']}",
                              value["language"], value["content"]))
            for key, child in value.items():
                walk(child, [*path, key], where)

    walk(payload, [], "Text")
    return found


def set_path(payload: dict, path: list, value) -> None:
    for part in path[:-1]:
        payload = payload[part]
    payload[path[-1]] = value


def candidate(item: dict, review: Path | None) -> dict:
    if review is None:
        return item["payload"]
    payload = copy.deepcopy(item["payload"])
    for edit in load_json(review).get("edits") or []:
        set_path(payload, edit["path"], edit["value"])
    return payload


def screen(texts: list[tuple[list, str, str, str]]) -> list[dict]:
    """The platform's check of each text, in order."""
    results: list[dict] = []
    batch: list[dict] = []
    size = 0

    def send():
        results.extend(request("POST", "/api/text-screen", token=None, body={"texts": batch})["results"])

    for index, (_path, _where, language, content) in enumerate(texts):
        if batch and (size + len(content) > CHUNK or len(batch) == 400):
            send()
            batch, size = [], 0
        batch.append({"key": str(index), "language": language, "content": content})
        size += len(content)
    if batch:
        send()
    return results


def word_diff(before: str, after: str, context: int = 4) -> list[str]:
    """Each changed run of words with a little context: [-old-]{+new+}."""
    a, b = before.split(), after.split()
    hunks = []
    for group in difflib.SequenceMatcher(None, a, b, autojunk=False).get_grouped_opcodes(context):
        parts = []
        for tag, i1, i2, j1, j2 in group:
            if tag == "equal":
                parts.append(" ".join(a[i1:i2]))
                continue
            if i2 > i1:
                parts.append("[-" + " ".join(a[i1:i2]) + "-]")
            if j2 > j1:
                parts.append("{+" + " ".join(b[j1:j2]) + "+}")
        hunks.append(" ".join(p for p in parts if p))
    return hunks


def clip(text: str, limit: int = 600) -> str:
    return text if len(text) <= limit else f"{text[:limit]}… ({len(text)} characters)"


def paragraphs(text: str) -> list[str]:
    return [p for p in re.split(r"\n\s*\n", text or "") if p.strip()]


def diff_lines(item: dict, review: Path | None) -> list[str]:
    if item["kind"] == "correction" and review is None:
        evidence = item.get("evidence") or {}
        context = evidence.get("context") or {}
        # A translation answers to its source; a correction of the source has none.
        source = (context.get("original_text") or ""
                  if context.get("edited_language") != context.get("original_language") else "")
        pairs = [("Correction", (evidence.get("before_snapshot") or {}).get("content") or "",
                  item["payload"].get("content") or "", source)]
    else:
        new = {tuple(path): content for path, _w, _l, content in texts_of(item, candidate(item, review))}
        pairs = [(where, content, new.get(tuple(path), content), "")
                 for path, where, _l, content in texts_of(item, item["payload"])]
    lines, changed = [], 0
    for where, before, after, source in pairs:
        if before == after:
            continue
        a, b, s = paragraphs(before), paragraphs(after), paragraphs(source)
        lines.append(f"== {where}: {len(a)} paragraph(s) before, {len(b)} after"
                     + (f", source {len(s)}" if s else ""))
        for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
            if tag == "equal":
                continue
            for offset in range(max(i2 - i1, j2 - j1)):
                i, j = i1 + offset, j1 + offset
                old_p = a[i] if i < i2 else ""
                new_p = b[j] if j < j2 else ""
                changed += 1
                lines.append(f"-- ¶{(j if j < j2 else i) + 1}")
                if s and i < len(s):
                    lines.append(f"   source: {clip(s[i])}")
                if len(old_p) <= SHORT or not new_p or not old_p:
                    lines.append(f"   before: {clip(old_p)}")
                    lines.append(f"   after:  {clip(new_p)}")
                lines.extend(f"   words:  {clip(hunk)}" for hunk in word_diff(old_p, new_p))
    lines.append(f"{changed} paragraph(s) changed.")
    return lines


# --- commands ----------------------------------------------------------------

@app.command()
def queue(kind: Kind, output: Output,
          limit: Annotated[int, typer.Option(min=1, max=100)] = 25,
          offset: Annotated[int, typer.Option(min=0)] = 0) -> None:
    """The pending items of one kind that your key may review."""
    fresh(output)
    query = urllib.parse.urlencode({"kind": kind.value, "limit": limit, "offset": offset})
    emit(fetch("GET", f"{ROOT}?{query}"), output)


@app.command("get-item")
def get_item(kind: Kind, item_id: int, output: Output) -> None:
    """The item's payload, content_hash, evidence and screen findings."""
    fresh(output)
    emit(fetch("GET", f"{ROOT}/{kind.value}/{item_id}"), output)


@app.command()
def preview(kind: Kind, item_id: int, output: Output,
            proposal_id: Annotated[Optional[int], typer.Option(help="A staged review's id: preview its candidate")] = None,
            work_slug: Annotated[Optional[str], typer.Option(help="Which work, for a batch with several")] = None) -> None:
    """The item as the reader would show it, or a staged candidate's version."""
    fresh(output)
    params = {k: v for k, v in {"proposal_id": proposal_id, "work_slug": work_slug}.items() if v is not None}
    emit(fetch("GET", f"{ROOT}/{kind.value}/{item_id}/preview?{urllib.parse.urlencode(params)}"), output)


@app.command("get-page")
def get_page(batch_id: int, sha256: str, output: Output) -> None:
    """A scan the batch holds, by the full hash its evidence lists."""
    fresh(output)
    if not HASH.fullmatch(sha256):
        sys.exit("Use the full page hash listed in the batch evidence")
    write_private(output, fetch("GET", f"{ROOT}/batch/{batch_id}/scans/{sha256}", binary=True))


@app.command()
def source(source_key: str, output: Output) -> None:
    """A library source's complete record."""
    fresh(output)
    emit(fetch("GET", f"{ROOT}/sources/{urllib.parse.quote(source_key, safe='')}"), output)


@app.command("sample-batch")
def sample(item: ItemFile, output: Output,
           per_band: Annotated[int, typer.Option(min=1, help="Draws from each third")] = 1) -> None:
    """Draw a reproducible sample of sections and scans from a batch."""
    fresh(output)
    try:
        drawn = sample_batch(load_json(item), per_band)
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        sys.exit(f"Not a batch item from get-item: {exc}")
    emit(drawn, output)


@app.command("screen")
def screen_command(item: ItemFile, review: ReviewFile = None) -> None:
    """The platform's mechanical check of every text, with examples."""
    data = load_json(item)
    if data["kind"] == "correction" and review is None:
        # The platform screens a correction for what the edit adds, not the
        # defects the text already had: get-item saved that screen.
        findings = data.get("screen") or []
        for finding in findings:
            print(f"{finding.get('where') or 'Correction'}: {finding['count']} × {finding['code']}")
            print(f"    {finding['message']}")
            for example in finding.get("examples") or []:
                print(f"    | {example}")
        print(f"{sum(f['count'] for f in findings)} finding(s) the correction adds.")
        return
    texts = texts_of(data, candidate(data, review))
    total = 0
    for (_path, where, _language, _content), result in zip(texts, screen(texts)):
        for finding in result["findings"]:
            total += finding["count"]
            fix = " (clean repairs it)" if finding["fixable"] else ""
            print(f"{where}: {finding['count']} × {finding['code']}{fix}")
            print(f"    {finding['message']}")
            for example in finding["examples"]:
                print(f"    | {example}")
    print(f"{total} finding(s) in {len(texts)} text(s).")


@app.command()
def clean(item: ItemFile, output: Output) -> None:
    """Make every repair with one right answer in a batch; write them as review edits."""
    fresh(output)
    data = load_json(item)
    if data["kind"] != "batch":
        sys.exit("clean repairs a batch: repair a correction by hand, inside its own hunks")
    payload = copy.deepcopy(data["payload"])
    texts = texts_of(data, payload)
    edits = []
    for (path, where, _language, content), result in zip(texts, screen(texts)):
        fixed = result.get("fixed")
        if fixed is None:
            continue
        set_path(payload, path, fixed)
        edits.append({"path": path, "value": fixed})
        print(f"== {where}")
        for hunk in word_diff(content, fixed):
            print(f"    {hunk}")
    emit(edits, output)
    print(f"{len(edits)} text(s) repaired. Read every hunk above, start your review's edits "
          "from this file, then run screen with --review for what is left.")


@app.command()
def diff(item: ItemFile, review: ReviewFile = None) -> None:
    """Each changed paragraph with its words marked [-old-]{+new+}. Texts
    only: check any other edit (a page offset) in the preview."""
    print("\n".join(diff_lines(load_json(item), review)))


@app.command("validate-review")
def validate(review: Annotated[Path, typer.Argument(help="The review JSON")]) -> None:
    """Check a review before staging it."""
    load_review(review)
    print("valid")


@app.command("stage-review")
def stage_review(kind: Kind, item_id: int,
                 review: Annotated[Path, typer.Argument(help="The review JSON")],
                 idempotency_key: Annotated[str, typer.Option(help="Bind it to the content hash: a rerun returns the same review")],
                 output: Output) -> None:
    """Stage the review for the Custos. It publishes nothing."""
    fresh(output)
    emit(fetch("POST", f"{ROOT}/{kind.value}/{item_id}/reviews", body=load_review(review),
               idempotency_key=idempotency_key), output)


if __name__ == "__main__":
    app()
