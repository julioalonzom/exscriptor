"""Multi-volume ``work_series`` validation and preflight checks.

Keeps ``exscriptor.manifest``, ``exscriptor.preflight`` and ``exscriptor.submit``
on one set of rules matching the platform's ``work_series`` invariants and
multi-volume staging heuristic.
"""
from __future__ import annotations

import re
import unicodedata
import urllib.error
import urllib.parse

from exscriptor.credentials import credential

_LATIN_ORDINAL = (
    r"(?:prim(?:us|a|um|am|ae|o)|secund(?:us|a|um|am|ae|o)|"
    r"terti(?:us|a|um|am|ae|o)|quart(?:us|a|um|am|ae|o)|"
    r"quint(?:us|a|um|am|ae|o)|sext(?:us|a|um|am|ae|o)|"
    r"septim(?:us|a|um|am|ae|o)|octav(?:us|a|um|am|ae|o)|"
    r"non(?:us|a|um|am|ae|o)|decim(?:us|a|um|am|ae|o)|"
    r"alter(?:a|um)?|posterior|prior)"
)
_ROMAN_OR_ARABIC = r"(?:[ivxlcdm]{1,6}|\d{1,3})"

# Singular volume/part markers in titles: catches multi-volume editions while
# ignoring single-volume plural titles ("... libri III") and bare "Liber ..."
# standalone treatises.
_MULTI_VOLUME_TITLE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        rf"\b(?:tomus|tom\.?)\s+(?:{_ROMAN_OR_ARABIC}|{_LATIN_ORDINAL})\b", re.I
    ),
    re.compile(
        rf"\b(?:vol\.?|volumen|volume|tome|band|bd\.?)\s+"
        rf"(?:{_ROMAN_OR_ARABIC}|{_LATIN_ORDINAL})\b",
        re.I,
    ),
    re.compile(
        rf"\b(?:pars\s+(?:{_ROMAN_OR_ARABIC}|{_LATIN_ORDINAL})|"
        rf"{_LATIN_ORDINAL}\s+pars)\b",
        re.I,
    ),
    re.compile(
        rf"\bpart\s+(?:{_ROMAN_OR_ARABIC}|one|two|three|four|five|"
        rf"first|second|third|fourth)\b",
        re.I,
    ),
    re.compile(rf"\bliber\s+(?:{_ROMAN_OR_ARABIC}|{_LATIN_ORDINAL})\b", re.I),
    re.compile(
        rf"\bbooks?\s+{_ROMAN_OR_ARABIC}(?:\s*[–—-]\s*{_ROMAN_OR_ARABIC})?\b", re.I
    ),
    re.compile(
        r"\b(?:prima\s+secundae|secunda\s+secundae|prima\s+pars|secunda\s+pars|"
        r"tertia\s+pars|supplementum)\b",
        re.I,
    ),
    re.compile(
        r"\bin\s+(?:primam|secundam|tertiam|primum|secundum|tertium|quartum|"
        r"i|ii|iii|iv|1|2|3|4)\s+(?:partem|secundae|sententiarum|librum)\b",
        re.I,
    ),
    re.compile(rf"\b{_LATIN_ORDINAL}\s+controversia\b", re.I),
)

_MULTI_VOLUME_SLUG_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"-(?:i|ii|iii|iv|v|vi|vii|viii|ix|x|xi|xii|xiii|xiv|xv)$", re.I),
    re.compile(
        r"(?:^|-)(?:tomus|vol|volume|tome|pars|liber)-"
        r"(?:[ivxlcdm]+|\d+|primus|secundus|tertius|quartus|quintus|alter)(?:-|$)",
        re.I,
    ),
    re.compile(r"-t\d+$", re.I),
    re.compile(
        r"(?:^|-)(?:prima-pars|secunda-pars|tertia-pars|prima-secundae|"
        r"secunda-secundae|in-primam-partem|in-primam-secundae|"
        r"in-secundam-secundae|in-tertiam-partem|supplementum)(?:-|$)",
        re.I,
    ),
)

_GENERIC_TITLE_OPENERS = frozenset(
    {
        "de",
        "in",
        "ad",
        "contra",
        "super",
        "pro",
        "ex",
        "per",
        "tractatus",
        "commentaria",
        "commentarium",
        "commentariorum",
        "commentarius",
        "disputatio",
        "disputationes",
        "quaestio",
        "quaestiones",
        "enarratio",
        "liber",
        "libri",
        "epistola",
        "sermo",
        "sermones",
        "opusculum",
        "introduccion",
        "introductio",
        "expositio",
        "compendium",
        "summa",
        "on",
        "the",
        "of",
        "a",
        "an",
        "to",
        "for",
        "and",
        "et",
        "sive",
        "seu",
        "ac",
        "cum",
    }
)


def _fold(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    stripped = "".join(c for c in decomposed if unicodedata.category(c) != "Mn")
    return stripped.casefold()


def detect_multi_volume_markers(title: str, slug: str) -> list[str]:
    """Return high-signal multi-volume markers found in a work's title or slug."""
    hits: list[str] = []
    for pattern in _MULTI_VOLUME_TITLE_PATTERNS:
        if match := pattern.search(title):
            token = match.group(0).strip()
            if token not in hits:
                hits.append(token)
    for pattern in _MULTI_VOLUME_SLUG_PATTERNS:
        if match := pattern.search(slug):
            token = f"slug '{match.group(0).strip('-')}'"
            if token not in hits:
                hits.append(token)
    return hits


def shared_multi_word_title_prefix(title_a: str, title_b: str) -> str | None:
    """Return a shared leading title prefix of >=3 words (>=2 non-generic) if any."""
    tokens_a = re.findall(r"[a-z]+", _fold(title_a))
    tokens_b = re.findall(r"[a-z]+", _fold(title_b))
    common: list[str] = []
    for left, right in zip(tokens_a, tokens_b, strict=False):
        if left != right:
            break
        common.append(left)
    content = [w for w in common if w not in _GENERIC_TITLE_OPENERS and len(w) > 1]
    if len(common) >= 3 and len(content) >= 2:
        return " ".join(common)
    return None


def fetch_author_series_and_works(
    author_slug: str, api: str | None = None
) -> tuple[list[str], list[tuple[str, str]]]:
    """Read an author's live work_series slugs and existing works from the API.

    Returns ``([], [])`` on HTTP 404 (author not yet in the library); raises
    ``OSError`` when the library cannot be reached or does not return JSON.
    """
    from exscriptor import manifest as bm

    base = (api or credential("SCHOLA_API_URL", required=False) or bm.API).rstrip("/")
    url = f"{base}/api/authors/{urllib.parse.quote(author_slug, safe='')}"
    try:
        detail = bm.fetch_json(url)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return [], []
        raise OSError(f"{url} returned HTTP {exc.code}") from exc
    if not isinstance(detail, dict):
        raise OSError(f"{url} did not answer an author object")

    series_slugs: list[str] = []
    seen_series: set[str] = set()
    for entry in detail.get("work_series") or []:
        if isinstance(entry, dict) and isinstance(entry.get("slug"), str):
            slug = entry["slug"]
            if slug not in seen_series:
                seen_series.add(slug)
                series_slugs.append(slug)

    works: list[tuple[str, str]] = []
    for w in detail.get("works") or []:
        if not isinstance(w, dict):
            continue
        w_slug = w.get("slug")
        w_title = w.get("title")
        if isinstance(w_slug, str) and isinstance(w_title, str):
            works.append((w_slug, w_title))
        # Fallback for an older server before AuthorDetail.work_series existed.
        series_obj = w.get("series")
        if isinstance(series_obj, dict) and isinstance(series_obj.get("slug"), str):
            slug = series_obj["slug"]
            if slug not in seen_series:
                seen_series.add(slug)
                series_slugs.append(slug)

    return series_slugs, works


def work_series_invariant_errors(manifest: dict) -> list[str]:
    """Check local schema invariants for ``work_series`` and ``create`` works."""
    errors: list[str] = []
    declared_keys: set[str] = set()
    declared_slugs: set[str] = set()
    for idx, entry in enumerate(manifest.get("work_series") or []):
        if not isinstance(entry, dict):
            errors.append(f"work_series[{idx}]: must be an object")
            continue
        skey = entry.get("series_key")
        sslug = entry.get("slug")
        if isinstance(skey, str):
            if skey in declared_keys:
                errors.append(f"duplicate work_series series_key {skey!r}")
            declared_keys.add(skey)
        if isinstance(sslug, str):
            if sslug in declared_slugs:
                errors.append(f"duplicate work_series slug {sslug!r}")
            declared_slugs.add(sslug)
        if bool(entry.get("author_key")) == bool(entry.get("author_slug")):
            errors.append(
                f"work_series {skey or idx}: set exactly one of author_key or author_slug"
            )

    for w in manifest.get("works") or []:
        if not isinstance(w, dict) or w.get("import_mode", "create") != "create":
            continue
        slug = w.get("slug") or "?"
        has_key = bool(w.get("series_key"))
        has_slug = bool(w.get("series_slug"))
        has_series = has_key or has_slug
        if has_key and has_slug:
            errors.append(f"{slug}: set at most one of series_key or series_slug")
        if has_key and w["series_key"] not in declared_keys:
            errors.append(
                f"{slug}: unknown series_key {w['series_key']!r} "
                "(declare it in manifest.work_series)"
            )
        if w.get("standalone") and has_series:
            errors.append(
                f"{slug}: standalone: true cannot be combined with series_key or series_slug"
            )
        part_title = w.get("part_title")
        if isinstance(part_title, str) and part_title.strip() and not has_series:
            errors.append(
                f"{slug}: part_title requires series_key or series_slug "
                "(a standalone work cannot carry a part_title)"
            )
    return errors


def check_manifest_work_series(
    manifest: dict,
    *,
    api: str | None = None,
    check_live: bool = True,
) -> tuple[list[str], list[str]]:
    """Validate ``work_series`` invariants and multi-volume grouping on a manifest.

    Returns ``(findings, offline_notes)``. Network errors during live author
    lookups are recorded in ``offline_notes`` rather than raising, so offline
    runs stay deterministic while title/slug markers and same-batch siblings
    still run.
    """
    findings = work_series_invariant_errors(manifest)
    offline_notes: list[str] = []
    author_cache: dict[str, tuple[list[str], list[tuple[str, str]]]] = {}

    create_works = [
        w
        for w in (manifest.get("works") or [])
        if isinstance(w, dict) and w.get("import_mode", "create") == "create"
    ]
    declared_series_by_author: dict[tuple[str, str], list[str]] = {}
    for s in manifest.get("work_series") or []:
        if not isinstance(s, dict):
            continue
        if isinstance(s.get("author_slug"), str) and isinstance(s.get("slug"), str):
            declared_series_by_author.setdefault(
                ("slug", s["author_slug"]), []
            ).append(s["slug"])
        elif isinstance(s.get("author_key"), str) and isinstance(s.get("slug"), str):
            declared_series_by_author.setdefault(
                ("key", s["author_key"]), []
            ).append(s["slug"])

    for work in create_works:
        if work.get("series_key") or work.get("series_slug") or work.get("standalone"):
            continue
        slug = str(work.get("slug") or "")
        title = str(work.get("title") or "")
        reasons: list[str] = []

        markers = detect_multi_volume_markers(title, slug)
        if markers:
            reasons.append(f"multi-volume markers ({', '.join(markers)})")

        author_ref: tuple[str, str] | None = None
        if isinstance(work.get("author_slug"), str):
            author_ref = ("slug", work["author_slug"])
        elif isinstance(work.get("author_key"), str):
            author_ref = ("key", work["author_key"])

        series_slugs: list[str] = []
        if author_ref is not None:
            series_slugs.extend(declared_series_by_author.get(author_ref, []))

        prefix_matches: list[str] = []
        # Check same-batch siblings by the same author even offline.
        if author_ref is not None:
            for other in create_works:
                if other is work:
                    continue
                other_ref = (
                    ("slug", other["author_slug"])
                    if isinstance(other.get("author_slug"), str)
                    else (
                        ("key", other["author_key"])
                        if isinstance(other.get("author_key"), str)
                        else None
                    )
                )
                if other_ref != author_ref:
                    continue
                other_slug = str(other.get("slug") or "")
                other_title = str(other.get("title") or "")
                if prefix := shared_multi_word_title_prefix(title, other_title):
                    prefix_matches.append(f"{other_slug} ('{prefix}')")

        # Live author check when online and author_slug is known.
        if check_live and isinstance(work.get("author_slug"), str):
            author_slug = work["author_slug"]
            if author_slug not in author_cache:
                try:
                    author_cache[author_slug] = fetch_author_series_and_works(
                        author_slug, api=api
                    )
                except OSError as exc:
                    author_cache[author_slug] = ([], [])
                    offline_notes.append(
                        f"{slug}: could not check live work_series for author "
                        f"{author_slug!r} ({exc})"
                    )
            live_series, live_works = author_cache[author_slug]
            for s_slug in live_series:
                if s_slug not in series_slugs:
                    series_slugs.append(s_slug)
            for live_slug, live_title in live_works:
                if live_slug == slug:
                    continue
                if prefix := shared_multi_word_title_prefix(title, live_title):
                    entry = f"{live_slug} ('{prefix}')"
                    if entry not in prefix_matches:
                        prefix_matches.append(entry)

        if series_slugs:
            reasons.append(f"author already owns work series ({', '.join(series_slugs)})")
        if prefix_matches:
            reasons.append(
                f"shares title prefix with existing work(s) ({', '.join(prefix_matches[:3])})"
            )

        if reasons:
            findings.append(
                f"{slug}: possible multi-volume work without series grouping: "
                + "; ".join(reasons)
                + ". Set series_slug or series_key (with part_title and "
                "catalogue_position), or set standalone: true if this is a "
                "standalone work."
            )

    return findings, offline_notes
