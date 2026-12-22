#!/usr/bin/env python3
"""Offline mechanical text screen matching Vetera Novis's review-page screen.

Runs the same deterministic checks the platform's ``/api/corpus-imports/validate``
runs (``stray_star``, ``unpaired_quotes``, ``spaced_punctuation``, ``split_word``,
``note_mark``, ``page_marker``, ``code_block``, ``duplicate_paragraph``,
``numeral_case``), plus CommonMark paragraph-block counting for parallel parity.

Wired into three stages so defects are caught where they are introduced rather
than after a full build or at online staging:
  1. ``page_gate`` (diplomatic pages, before promotion),
  2. ``gemini_batch_translate.gate_block`` (per translated block, before harvest),
  3. ``preflight`` (offline, before ``server-validate``).
"""
from __future__ import annotations

import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass

try:
    from markdown_it import MarkdownIt
    _MARKDOWN: MarkdownIt | None = MarkdownIt("commonmark", {"html": False, "linkify": False})
except ImportError:  # pragma: no cover - typer/rich ships markdown-it-py
    _MARKDOWN = None

_EXAMPLES = 3
_RADIUS = 30

_SPLIT_WORD = re.compile(r"\b([^\W\d_]+)-(?:[ \t]+|[ \t]*\n[ \t]*)([^\W\d_A-Z]+)\b")
_SUSPENDED = {"and", "or", "nor", "to", "et", "vel", "ac", "atque", "aut", "y", "e"}
_NOTE_MARK = re.compile(r"[.,;:!?][’”'\"] ?[!?>†]+(?=\s|$)|[’”][>†]+(?=\s|$)")
_SPACED_STOP = re.compile(
    r"(?<=\S)(?<!\.)[ \t\u00a0]+(?=(?:[,;:?!]|\.(?! ?\.))(?:[\s*_»”’)\]]|$))"
)
_SPACED_QUOTE = re.compile(
    r"(?:^|(?<=[\s(\[]))([‘“])[ \t]+(?=\w)|(?<=[.,;:?!])[ \t]+([’”])(?!\w)", re.M
)
_PAGE_MARKER = re.compile(r"\[\s*(?:(?:pag|p|s)\.|pag|page|seite)\s*\d+\s*\]", re.I)
_ROMAN = re.compile(r"^M{0,4}(CM|CD|D?C{0,3})(XC|XL|L?X{0,3})(IX|IV|V?I{0,3})$")
_ROMAN_TOKEN = re.compile(r"\b[IVXLCDMivxlcdm]{2,}\b")
_NOTE_SIGN = re.compile(r"\^\[\*(?=\s)")
_MARGINAL_KEY = re.compile(r"(⟦M⟧\s*)\*\s*(?=\d+[.\s][^*\]]*\])")
_INDENTED_LINE = re.compile(r"(?:^|\n)(?:    | {0,3}\t)")
# Glued closing bold/italic before a letter or '&' (« **366.**Pro », « *d.40.q.1.*alii »)
GLUED_BOLD_NUMERAL = re.compile(r"(\*\*\d+\.?\*\*)(?=[A-Za-zÀ-ÿſæœ])")
# Mid-paragraph bare ordered-list line (« text.\n1. Suppon. ») that CommonMark turns into <ol>
BARE_LIST_LINE = re.compile(r"(?<=[^\n])\n(\d+\.[ \t]+\S)")

_LANGUAGE_ALIASES = {"eng": "en", "fra": "fr", "fre": "fr", "lat": "la"}

Find = Callable[[str, str], list[str]]


@dataclass(frozen=True)
class Finding:
    code: str
    count: int
    examples: tuple[str, ...]


def _language(tag: str) -> str:
    primary = tag.strip().lower().split("-")[0]
    return _LANGUAGE_ALIASES.get(primary, primary)


def _example(text: str, start: int, end: int) -> str:
    left, right = max(0, start - _RADIUS), min(len(text), end + _RADIUS)
    return (
        ("…" if left else "")
        + " ".join(text[left:right].split())
        + ("…" if right < len(text) else "")
    )


def _matches(pattern: re.Pattern[str]) -> Find:
    return lambda text, _language: [_example(text, *m.span()) for m in pattern.finditer(text)]


def _paragraphs(text: str) -> Iterator[tuple[int, str]]:
    offset = 0
    for part in re.split(r"(\n[ \t]*\n)", text):
        if part.strip() and not part.startswith("\n"):
            yield offset, part
        offset += len(part)


def split_words(text: str, _language: str = "") -> list[str]:
    return [
        _example(text, *m.span())
        for m in _SPLIT_WORD.finditer(text)
        if m.group(2).lower() not in _SUSPENDED
    ]


def spaced_punctuation(text: str, language: str = "") -> list[str]:
    lang = _language(language)
    stops = [] if lang == "fr" else _matches(_SPACED_STOP)(text, lang)
    return stops + _matches(_SPACED_QUOTE)(text, lang)


def unpaired_quotes(text: str, language: str = "") -> list[str]:
    """Double quotation marks that do not pair up (checked on non-Latin translations)."""
    if _language(language) == "la":
        return []
    found = []
    for opening, closing in (("“", "”"), ("«", "»")):
        open_at: int | None = None
        low = False  # inside „…“, the German and Greek-print pair, “ closes
        for offset, paragraph in _paragraphs(text):
            for i, ch in enumerate(paragraph):
                if ch == opening and not (low and ch == "“") or ch == "„" and opening == "“":
                    if open_at is not None and paragraph[:i].strip():
                        found.append(_example(text, open_at, open_at + 1))
                    open_at, low = offset + i, ch == "„"
                elif ch == closing or low and ch == "“":
                    low = False
                    if open_at is None:
                        found.append(_example(text, offset + i, offset + i + 1))
                    open_at = None
        if open_at is not None:
            found.append(_example(text, open_at, open_at + 1))
    return found


def stray_stars(text: str, _language: str = "", *, mask_marginal_key: bool = False) -> list[str]:
    """Stars CommonMark renders as literal '*' (broken italics, glued bold/italic, OCR marks)."""
    if "*" not in text and "&" not in text:
        return []
    source = _NOTE_SIGN.sub("^[", text).replace("\\*", "")
    if mask_marginal_key:
        source = _MARGINAL_KEY.sub(r"\1", source)
    if "*" not in source and "&" not in source:
        return []
    if _MARKDOWN is None:
        return []
    found = []
    for token in _MARKDOWN.parse(source):
        for child in token.children or []:
            if child.type == "text":
                found.extend(
                    _example(child.content, m.start(), m.end())
                    for m in re.finditer(r"\*", child.content)
                )
    return found


def code_blocks(text: str, _language: str = "") -> list[str]:
    if _MARKDOWN is None or not _INDENTED_LINE.search(text):
        return []
    lines = text.split("\n")
    return [
        lines[token.map[0]].strip()[: 2 * _RADIUS]
        for token in _MARKDOWN.parse(text)
        if token.type == "code_block" and token.level == 0 and token.map
    ]


def numeral_case(text: str, _language: str = "") -> list[str]:
    found = []
    for m in _ROMAN_TOKEN.finditer(text):
        word = m.group(0)
        if word.isupper() or word.islower() or (word[0].isupper() and word[1:].islower()):
            continue
        if _ROMAN.match(word.upper()):
            found.append(_example(text, *m.span()))
    return found


def duplicate_paragraphs(text: str, _language: str = "") -> list[str]:
    found, previous = [], None
    for offset, paragraph in _paragraphs(text):
        key = " ".join(paragraph.split())
        if key == previous and len(key) > 40:
            found.append(_example(text, offset, offset))
        previous = key
    return found


CHECKS: tuple[tuple[str, Find], ...] = (
    ("split_word", split_words),
    ("stray_star", stray_stars),
    ("note_mark", _matches(_NOTE_MARK)),
    ("page_marker", _matches(_PAGE_MARKER)),
    ("code_block", code_blocks),
    ("duplicate_paragraph", duplicate_paragraphs),
    ("spaced_punctuation", spaced_punctuation),
    ("unpaired_quotes", unpaired_quotes),
    ("numeral_case", numeral_case),
)


def screen_text(content: str, language: str = "la", *, codes: set[str] | None = None) -> list[Finding]:
    """Run all (or selected) platform text-screen checks on one text."""
    lang = _language(language)
    out = []
    for code, fn in CHECKS:
        if codes is not None and code not in codes:
            continue
        hits = fn(content, lang)
        if hits:
            out.append(Finding(code=code, count=len(hits), examples=tuple(hits[:_EXAMPLES])))
    return out


_NOTE_DEFINITION = re.compile(r"^\[\^[^\]\n]+\]:.*(?:\n(?:[ \t]+\S.*|[ \t]*(?=\n[ \t]+\S)))*", re.M)


def markdown_block_count(content: str) -> int | None:
    """Top-level CommonMark alignment-unit count (matching Vetera Novis parallel_block_counts)."""
    if _MARKDOWN is None:
        return None
    # the platform lifts « [^1]: … » definitions (and their indented paragraphs) out before it counts
    # (vetera-novis parallel_alignment.py); CommonMark without the footnote plugin reads each as a paragraph
    content = _NOTE_DEFINITION.sub("", content)
    count = 0
    for tok in _MARKDOWN.parse(content):
        if tok.type == "list_item_open":
            if tok.level == 1:
                count += 1
        elif (
            tok.level == 0
            and tok.nesting >= 0
            and tok.type not in {"inline", "ordered_list_open", "bullet_list_open"}
            and not tok.type.startswith("footnote")
        ):
            count += 1
    return max(1, count)
