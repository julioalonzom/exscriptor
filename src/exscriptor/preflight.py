#!/usr/bin/env python3
"""Every pre-staging gate, run on the exact manifest that will be submitted.

A staged batch must be finished: nobody reviews it after the agent. Each gate
below exists because its defect reached production while every other check
passed. Running them by hand, from a checklist, is how one gets skipped; so
``preflight`` runs all of them on the manifest file itself and writes
``<manifest stem>.preflight.json`` beside it, bound to the file's sha256. A
submit wrapper accepts a manifest only with a passing report whose hash
matches -- edit one byte after preflight and it must run again. A report from an
older exscriptor commit stands while no file preflight imports differs.

Gates:

  residue      sentinels (⟦…⟧ ⟪…⟫), comments, zone markers, wrapper tags, soft
               hyphens, [illegible] / [?] / (?), TODO/TBD/FIXME, placeholder
               blocks; inline notes unclosed, doubled, nested or cut mid-word, or
               an editor's note standing in for a note's missing rest; and a
               batch title/summary that hands work to a person.
  metadata     every text has source_key, role, license_code, rights_basis;
               a transcription also has source_locator; every slug, path and
               key matches the platform's pattern (slugs a-z0-9-), and titles, loci,
               URLs and descriptions keep within its lengths.
  orthography  the Latin texts and titles carry no print letterforms
               (``orthography_screen``; ``<work>/orthography-allow.txt``).
  breathing    no Greek word carries a breathing past its opening vowels: words run
               together (« ἔφη.ἀλλὰ ») or a displaced mark (« δοῦναἰ »); crasis and
               the medial rho breathing pass (``greek_screen``, after John H. Boyer). Nor the
               marks of a converted digital text: a lone rho with a breathing (« παῤ »), an elided
               word without its apostrophe, « ? », digits or Latin letters inside a word, a
               line-end fragment printed twice, a « ] » never opened.
  spelling     no form the corpus spelling map changes, and no space before a stop
               (``house``; the corpus list shipped with exscriptor, each pair row at
               the batch's own majority).
  quotes       an English translation has “ ” and ‘ ’, never the Latin's « ».
  seams        no paragraph split or cut at a page seam, in any language
               (``seams.seam_violations``).
  parity       per section, every language has the same number of blocks,
               footnotes (``^[``) and citation links (``[[``).
  continuity   a text with reference milestones (Bekker's « {{632b14}} », Stephanus's
               « {{17a}} ») has no gap in their run: a whole work in a create or
               append_sections batch, else each section; read in the language with the
               most milestones; a commentary is exempt. A treatise's first and last
               page may open or end both columns short.
  scripture    every Scripture citation the Vulgate settles is a link, in every
               language that prints it (``scripture.link_manifest``; the builders
               link as they write, the report names the command for the rest).
  library      the same for every other work in the library the finder knows
               (``citations.find``: the Summa, the Contra Gentiles, Augustine,
               Aristotle…): a citation its outline settles is a link.
  link-targets every Scripture link goes where its words say: the finder, run on the
               text with each link reduced to its words, reads that target there. A
               printer's wrong numeral is corrected in the words (house style rule 4).
  alignment    a batch carrying any translation (with the live source via
               ``--source`` when the batch has none) has a complete alignment report for its
               current text, one per translated language (``alignment check``; default
               ``<work>/alignment/<stem>.json`` and ``<stem>.<lang>.json``).
  duplicates   no block of 12 words or more occurs twice in one language: a
               section that carries its neighbour's text is clean block by block.
  witness      a text whose source record declares a digital transcription (``digital_text``,
               ``supplied_file``, ``cts_urn``, a text-host ``source_url``) has a current second-witness
               collation (``exscriptor.second_witness``) with every flag settled. An edit that changes
               few words of the live text owes none.
  source-order with a supplied source (``<work>/source-flow/*.txt``, one source
               paragraph per line, files in reading order; or ``--source-flow``),
               every transcription block matches the next source paragraph by its
               opening words: out of order, repeated, missing or foreign blocks fail.
               Companion batches approved together (a reconcile and the
               append_texts that follows it) are checked as one: ``--with``.
  title-page   no section is the title page: it is front matter, not the body.
  section-label  no new section prints its label twice: a type that is its own title
               (« Introductio I » over « Introductio »), or a title, in any language,
               that opens with its label (« Liber II: Liber secundus. De … »).
  title-form   every title a batch writes is in the handbook's capitals (never set in
               capitals), holds no bold, note, link, unread mark or placeholder, and
               has single spaces.
  work-title   a new work's title leaves out its author's name
               (« Theodor Meyer, Ius naturae generale »): the reader shows the author.
  work-series  a new create work that carries multi-volume title/slug markers,
               shares a multi-word title prefix with a sibling work, or belongs
               to an author who already owns a work series must declare
               series_slug / series_key (with part_title and catalogue_position)
               or set standalone: true.
  facsimile    a batch with a facsimile: in reading order its printed page
               numbers (labels ``p. N``) never go back, leave no page out, and
               each section's offsets rise with its pages. A blank leaf (its
               ``edition/`` page holds no text) is left out, and its gap is fine.
  facsimile-offsets  with page files (``<work>/edition/<leaf>.md``), each row's
               offset is where its leaf's opening sits in the section text
               (``exscriptor.facsimile``; ``--fix`` rewrites facsimile-manifest.json).
  print-reads  a translation's "the print reads X" note quotes an X some Latin note quotes.
  translation-avoid  no translation carries a rendering the work's calibration
               banned (``<work>/translation-avoid.tsv``: phrase<TAB>reason, matched
               case-insensitively).
  gloss        no translation glosses ordinary Latin (« teacher [*doctor*] ») or repeats
               its English word (« species [*species*] ») in brackets
               (``exscriptor.gloss``; house style, "Latin glosses").
  spot-check   a batch other than an edit that brings original-language text has it checked
               by a blind reader against the scans (``exscriptor.spotcheck``: at most 0.5% wrong
               words on 1,000 sampled words, or the whole text); a text from a digital source
               answers to ``witness`` instead. Never waived.
  spot-check-translation  every translation such a batch brings has passed the critic's
               sample (``spotcheck sample-translation`` / ``grade-translation``). Never waived.
  ledger       ``<work>/ledger.jsonl`` (or ``--ledger``): valid, no open row,
               and every correction present in this manifest's text.
  misreadings  with ``--lexicon`` (built without this work, else refused as info):
               a form seen once that is one letter from a form the corpus has 200+
               times is a likely misreading. The corpus counts a form as Latin only when
               two independent sources attest it (``lexicon.SCREEN_SPREAD``). A batch that
               creates Latin text is refused at submit unless this screen ran. A context decision records a reason and an
               exact unique passage containing the form in the Latin manifest. Otherwise
               a waiver holds when its reason quotes ``blind read: <form>`` and two distinct readers' recorded reads
               (shown the line crop, never told either form) give the form itself, with
               no recorded read of the site giving anything else. A printer's error is corrected
               with an editor's note, never waived. Unknown forms in general are info.

A finding that is genuinely acceptable is waived in
``<work>/preflight-waivers.json``: ``[{"gate": "seams", "finding": "<exact
finding text>", "reason": "..."}]``. Waivers are per finding, never per gate,
and appear in the report.

Usage:

    python3 -m exscriptor.preflight works/x/manifests/x-v3.json [--work-dir works/x] \\
        [--alignment ...] [--source live.json] [--ledger ...] [--lexicon .cache/latin-lexicon.json]

Exits 1 unless every gate passes.
"""
from __future__ import annotations

import ast
import datetime as dt
import difflib
import functools
import hashlib
import json
import re
import subprocess
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

import typer
from typing_extensions import Annotated

from exscriptor import alignment, build, cache, facsimile, gloss, greek_screen, house, layer_zones, ledger, lexicon, page_gate, release, scripture, seams, second_witness, spotcheck, text_screen, validate, work_series
from exscriptor.expand import DROP_CAP_SMALL
from exscriptor.check_markers import NOTE_CUT, note_defects
from exscriptor.orthography_screen import drop_editorial_notes, failing, manifest_units, read_allow_file, screen_text

# XXX is also the numeral 30, and a citation marks it as one: after an
# abbreviation or a title (« qu. XXX », « *Prov.* XXX »), after a numbered
# noun (« chapters XXX », « Distinción XXX »), before a note, a stop or a list
# (« XXX^[Vers. 4.] », « XXX. Ad hoc », « XXX and LV »), or before
# « Distinction » (« in XXX Distinctione »). A placeholder XXX has none of these.
_NUMBERED = ("chapter", "chapters", "question", "questions", "cuestión", "cuestiones",
             "capítulo", "capítulos", "distinction", "distinción", "book", "libro",
             "number", "número", "lecture", "lección", "article", "artículo", "part", "parte",
             "disputatio", "disputatione", "disputationibus", "disputationem",
             "disputationes", "disp.", "disput.", "quaestio", "quaestione", "quaest.",
             "articulo", "psalmo", "psalmi", "psalmus", "psalm.", "ps.")
XXX_PLACEHOLDER = (
    "".join(f"(?<!(?i:{re.escape(w)}) )" for w in _NUMBERED)
    + r"(?<![IVXLCDM] et )"  # a numeral joined by "et" (« disput. XXIX et XXX »)
    + r"(?<![.*,] )(?<!\bin )\bXXX\b(?![.,;:)\]^|])(?!\s*\*)(?! sqq?\b)"  # « in XXX *Moral.* »: a book; « [[Psalm.XXX|… »: a link's own words
    + r"(?!\s+(?:and|et|y|e|ac|atque|vel|or|o)\s+[IVXLCDM]+\b)(?!\s+Distinc)"
)
# An asterisk after a space that opens nothing: an emptied italic (« ** »,
# « * * »), an italic closed after a space (« … - *^[ »), or a printed
# reference mark left beside its note (« propositum **^[ »). Markdown renders
# all of them as literal asterisks.
STRAY_ASTERISK = re.compile(r"(?<=[ \t])\*+(?=\s|[,.;:)\]]|\^\[|\[\*|$)", re.M)
RESIDUE = {
    "sentinel": re.compile(r"[⟦⟪][^⟧⟫]*[⟧⟫]"),
    "html comment": re.compile(r"<!--"),
    "zone marker": re.compile(r"<<<|>>>"),
    "wrapper tag": re.compile(r"</?content>"),
    "soft hyphen": re.compile("­"),
    "uncertainty mark": re.compile(r"\[illegible|\[\?\]|\(\?\)", re.I),
    # a note mark whose note was removed (« Hieronymus^, », « intelligentia*^ *scit »: an
    # apparatus key stripped as « [α] » from « ^[α] »); a superscript's closing caret (« 1^m^ ») is not one
    "stray caret": re.compile(r"(?<!\^[^\s^\[\]])(?<!\^[^\s^\[\]]{2})(?<!\^[^\s^\[\]]{3})"
                              r"\^(?!\[)(?=[\s,.;:!?*)\]»”]|$)", re.M),
    # a remark on the print or on the text left in a bracket (« lect. II. [print faded]. »,
    # « [sigla lost at the foot] », « … natural... [truncated] »): the reader sees a note to
    # the editor. Say it in an ^[Editor's note: …] beside the best reading, or finish the text.
    "editorial remark": re.compile(r"(?<!\^)\[(?![^\]]*Editor['’]s note)[^\[\]\n]{0,60}\b(?:print|faded|"
                                   r"unreadable|smudged|blurred|obscured|truncated|sigla)\b[^\[\]\n]{0,60}\]", re.I),
    # a reader's page-turn mark (« iudicium infalli-[continuat in p. 228] bile »): 58 of them live in
    # Billuart III until 2026-12-22, half of them inside a word
    "page-turn mark": re.compile(r"(?<!\^)\[(?:continuat|continued|contin[uú]a)\b[^\[\]\n]{0,40}\](?!\()", re.I),
    # a raised letter written with an opening caret and no closing one (« II^a II^ae », « qu^a 1 »,
    # « 3^a^m »): the reader prints the caret. The print's form is « IIª IIae », « quª 1 ».
    "open superscript": re.compile(r"(?<=\w)\^[\w(][^\s^\[\]]{0,3}(?!\^)(?=[\s,.;:)\]]|$)", re.M),
    # a note opener written backwards (« vt patet [^1 … »): an inline note is « ^[ … ] », so the
    # reader prints the bracket and caret (work 79, batch 980; schola-thomistica #599). A marker
    # paired with its « [^1]: » definition is a footnote and is set aside first (_paired_footnotes)
    "inverted note opener": re.compile(r"\[\^"),
    # two spaces between words: a key or note removed with the spaces around it (« quia [α] omnino »)
    "double space": re.compile(r"(?<=\S)[ \t]{2,}(?=\S)"),
    # TODO inside a run of capitals is the Spanish word («DE TODO GÉNERO»)
    "todo": re.compile(r"(?<![A-ZÁÉÍÓÚÜÑ] )\b(?:TODO|TBD|FIXME)\b(?! [A-ZÁÉÍÓÚÜÑ]{2})|" + XXX_PLACEHOLDER),
    "placeholder": re.compile(r"\[(?:Block|Translation|Paragraph) \d+[^\]]*\]"),
    # a LaTeX command left by a reader (« \mathrm{ », « \newpage »; lexicon audit 2026-12-06)
    "latex": re.compile(r"\\[A-Za-z]{2,}"),
    "stray asterisk": STRAY_ASTERISK,
    # an italic span that swallows a paragraph numeral (« 1*. Ratio …* »,
    # « *27.* Ad »): rendered as a literal asterisk or an unnumbered paragraph
    "italic numeral": re.compile(r"^(?:\d+\*\.|\*\d+\.\*)\s", re.M),
    # the print's paragraph mark kept as a character (Soto 874, Bontempi V, Torquemada): house
    # style rule 2 makes it a paragraph break, which `expand run --paragraphs` applies; a literal
    # use the reconnaissance recorded is waived with its reason
    "pilcrow": re.compile("¶"),
    # a note cut at the page foot whose continuation was never joined (« ap-] »),
    # or an editor's note standing in for the missing rest
    "note cut mid-word": NOTE_CUT,
    "unfinished note": re.compile(r"Editor['’]s note:[^\]]*?(?:no continuation|ends the note here|"
                                  r"note (?:is )?(?:cut|truncated))", re.I),
}
# A space before a mark of punctuation (« sine causa ; tum »). Latin only:
# French sets a space before ; : ! ? by rule.
SPACE_BEFORE = re.compile(r"(?<=[^\s\"'“‘«(\[{—–-])[ \t]+[,;:!?](?=\s|$)", re.M)
HANDOFF = re.compile(
    r"\b(?:TODO|TBD|needs? (?:(?:human|editorial|maintainer|\w+['’]s) )?review|"
    r"for (?:the )?(?:human|editor|maintainer|reviewer)|"
    r"flagged for|left for a later|later pass|fix (?:it )?in the UI|spot-check)\b",
    re.I,
)
_ROMAN_FULL = re.compile(r"^M{0,4}(CM|CD|D?C{0,3})(XC|XL|L?X{0,3})(IX|IV|V?I{0,3})$")
_ROMAN_TOKEN = re.compile(r"\b[IVXLCDMivxlcdm]{2,}\b")


def _mixed_case_romans(text: str) -> list[tuple[int, int]]:
    """Roman numerals in mixed case (`xvI`, `vIII`, `XLIv`): OCR small-caps debris
    also flagged by the platform's mechanical screen. Capitalised words (`Mix`, `Vi`, `Ii`)
    are skipped."""
    spans = []
    for m in _ROMAN_TOKEN.finditer(text):
        word = m.group(0)
        if word.isupper() or word.islower() or (word[0].isupper() and word[1:].islower()):
            continue
        if _ROMAN_FULL.match(word.upper()):
            spans.append(m.span())
    return spans
FOOTNOTE = re.compile(r"\^\[")
NOTE_NUMBER = re.compile(r"\^\[\s*(\d{1,4})\.\s")
# The one note allowed in one language only (schola-translate, "Footnotes"):
# parity counts the print's apparatus, not the editor's. Editor's notes are
# translated (house style), so a translation's note counts as one too.
EDITORIAL = re.compile(r"\^\[(?:Editor(?:'|’)s note|Editorial note|Nota del editor|Nota editorial|"
                       r"Translator(?:'|’)s note|Nota del traductor)")


def sections_by_key(manifest) -> dict[str, dict[str, str]]:
    out: dict[str, dict[str, str]] = defaultdict(dict)
    for key, lang, content in ledger.manifest_texts(manifest):
        out[key][lang] = content
    return out


text_records = ledger.text_records


FENCE = re.compile(r"^```.*?^```", re.M | re.S)


# A word the print breaks at a line end that the text never rejoined: the hyphen stays and a
# space, an italic seam or a note sits where the line break was (« fa- ciem », « ver-* *santur »,
# « vi-^[note]vorum »). Each half then reads as a word; the corpus lexicon learned « cepta »,
# « ficat », « catur » this way (lexicon audit 2026-12-03). Latin only: English hyphenates
# « pre- and post- ».
# A suspended compound is not one (« praeter- et supernaturalis », « Offenbarungs- und »).
UNJOINED_HYPHEN = re.compile(r"(?<=[a-zæœ]{2})-(?: (?!(?:et|ac|atque|vel|aut|seu|sive|und|oder|of|and|or|ou|y|e|o)\b)"
                             r"|\* \*|\^\[[^\]]*\])(?=[a-zæœ]{2})")
# A drop cap set apart from its word (« **E**XODUS »): the word is split in two for search.
SPLIT_DROP_CAP = re.compile(r"\*\*[A-Z]\*\*(?=[A-Za-z])")
# Two words run together where a line ended, the second capitalized (« dicitDominus »,
# « mittoAngelum »: Billuart t5's quotations, 21; 25 more across 13 live works).
FUSED_CAPITAL = re.compile(r"(?<=[a-zæœ])[A-Z](?=[a-zæœ])")
LATIN_ONLY = {"space before punctuation": SPACE_BEFORE, "unjoined hyphen": UNJOINED_HYPHEN,
              "split drop cap": SPLIT_DROP_CAP, "capital inside a word": FUSED_CAPITAL,
              "drop cap read with its small capital": DROP_CAP_SMALL}


# eight Greek words running, outside notes: a sentence, not a quoted term
GREEK_RUN = re.compile(r"(?:[\u0370-\u03ff\u1f00-\u1fff’'᾽]+[\s,.;:·]+){7}[\u0370-\u03ff\u1f00-\u1fff]+")
# a block that is only a numeral or a letter (« 2 », « E », « 1. »): a marginal number or a
# section letter set as a paragraph, so the texts no longer pair (Aristotle Greek, 1107, 1108).
# A marked heading (« **V.** », « **§. I.** ») is a heading, not a stub.
STUB_BLOCK = re.compile(r"(?:\d{1,4}|[^\W\d_])\.?")


def block_defects(lang: str, content: str, greek_beside: bool = False) -> list[tuple[str, str]]:
    """Blocks that are not paragraphs of this text: a stub, or, where the section carries a
    Greek text beside this one, a block in Greek (Aristotle Greek, 1104-1106: the Bekker text
    staged in the Latin slot). A Latin text that quotes its Greek lemma itself (Leonine
    Physics, Molina's dedication) has no Greek text beside it."""
    out = []
    for b in alignment.blocks(content):
        if STUB_BLOCK.fullmatch(b):
            out.append(("block that is only a numeral or a letter", b))
        elif greek_beside and not lang.startswith(("grc", "el")):
            run = GREEK_RUN.search(strip_notes(b))
            if run:
                out.append(("Greek sentence in a text beside the Greek", run.group(0)[:60]))
    return out


def _residue_check_applicable(label: str, text: str) -> bool:
    """Exact O(1) C-level substring prechecks that skip regex scans guaranteed to match nothing."""
    if label == "todo":
        return "TODO" in text or "TBD" in text or "FIXME" in text or "XXX" in text
    if label == "sentinel":
        return "⟦" in text or "⟪" in text
    if label == "html comment":
        return "<!--" in text
    if label == "zone marker":
        return "<<<" in text or ">>>" in text
    if label == "wrapper tag":
        return "content>" in text
    if label == "soft hyphen":
        return "\u00ad" in text
    if label == "uncertainty mark":
        return "?" in text or "[" in text
    if label in ("stray caret", "open superscript", "note cut mid-word"):
        return "^" in text or "-]" in text
    if label == "inverted note opener":
        return "[^" in text
    if label == "double space":
        return "  " in text or "\t" in text
    if label == "placeholder":
        return "[" in text
    if label == "latex":
        return "\\" in text
    if label in ("stray asterisk", "italic numeral"):
        return "*" in text
    if label == "pilcrow":
        return "¶" in text
    if label == "unfinished note":
        return "note:" in text or "NOTE:" in text or "Note:" in text or "editor" in text.lower()
    if label == "split drop cap":
        return "**" in text
    if label == "unjoined hyphen":
        return "-" in text
    return True


_DEFINED_NOTE = re.compile(r"^ {0,3}\[\^([^\]\s]+)\]:", re.M)


def _paired_footnotes(text: str) -> str:
    """``text`` without the ``[^id]`` markers the reader renders: those referred to and
    defined (« [^id]: … ») in the same text. What is left of ``[^`` is printed as it stands."""
    if "[^" not in text:
        return text
    defined = set(_DEFINED_NOTE.findall(text))
    used = set(re.findall(r"\[\^([^\]\s]+)\]", _DEFINED_NOTE.sub("", text)))
    return re.sub(r"\[\^([^\]\s]+)\]:?", lambda m: "" if m[1] in defined & used else m[0], text)


def _residue_unit(key: str, lang: str, content: str, greek: bool) -> list[str]:
    out: list[str] = []
    checks = {**RESIDUE, **LATIN_ONLY} if lang == "la" else RESIDUE
    de = drop_editorial_notes(content)
    for label, rx in checks.items():
        text = FENCE.sub("", content) if label == "double space" and "```" in content else content
        if label in LATIN_ONLY:
            # an Editor's note quotes the misread on purpose (« the print reads *praeAictum* »)
            text = de
        if label == "inverted note opener":
            text = _paired_footnotes(text)
        if not _residue_check_applicable(label, text):
            continue
        m = rx.search(text)
        if m is not None:
            n = len(rx.findall(text))
            out.append(f"{key} [{lang}]: {n} × {label} near {text[max(0, m.start() - 30):m.end() + 30]!r}")
    low = house.CITATION_ROMAN.findall(de)
    if low:
        out.append(f"{key} [{lang}]: {len(low)} × lower-case roman numeral in a citation "
                   f"({''.join(low[0])!r}; house style rule 1: `expand run` capitalizes them; `python3 -m exscriptor.house citations <files>` for a translation)")
    for kind, at in note_defects(content):
        out.append(f"{key} [{lang}]: {kind} inline note near {content[max(0, at - 30):at + 50]!r}")
    for kind, b in block_defects(lang, content, greek):
        out.append(f"{key} [{lang}]: {kind}: {b!r}")
    romans = _mixed_case_romans(content)
    if romans:
        s0, e0 = romans[0]
        out.append(f"{key} [{lang}]: {len(romans)} × mixed-case roman numeral near "
                   f"{content[max(0, s0 - 25):e0 + 25]!r}")
    return out


def gate_residue(manifest, *, store: cache.Store | None = None) -> list[str]:
    out = []
    live: set[str] = set()
    for key, langs in sections_by_key(manifest).items():
        greek = any(l.startswith(("grc", "el")) for l in langs)
        for lang, content in langs.items():
            if store is not None and store.enabled:
                ck = f"{key}:{lang}:{int(greek)}:{cache.hash_str(content)}"
                live.add(ck)
                hit = store.get("residue", ck)
                if hit is not None:
                    out.extend(hit)
                    continue
                res = _residue_unit(key, lang, content, greek)
                store.set("residue", ck, res)
                out.extend(res)
            else:
                out.extend(_residue_unit(key, lang, content, greek))
    if store is not None and store.enabled:
        store.prune("residue", live)
    if isinstance(manifest, dict):
        for field in ("title", "summary"):
            v = manifest.get(field)
            if isinstance(v, str) and HANDOFF.search(v):
                out.append(f"batch {field} hands work to a person: {HANDOFF.search(v).group(0)!r}")
    return out


# The platform's identifier patterns (corpus_import schema): a batch that
# breaks one is refused at submission, after every other gate has passed.
SLUG = re.compile(r"^[a-z0-9-]+$")
SLUG_PATH = re.compile(r"^[a-z0-9-]+(/[a-z0-9-]+)*$")
KEY = re.compile(r"^[a-z0-9][a-z0-9._:-]*$")
ID_PATTERNS = {"slug": SLUG, "author_slug": SLUG, "series_slug": SLUG, "duplicate": SLUG,
               "section_path": SLUG_PATH, "parent_path": SLUG_PATH, "section_key": KEY,
               "parent_key": KEY, "source_key": KEY, "author_key": KEY, "series_key": KEY}
MAX_LEN = {"title": 500, "original_title": 500, "part_title": 255, "canonical_locus": 500,
           "commented_locus": 500, "source_url": 1000, "license_url": 1000, "description": 10000}


def identifier_findings(node, where="") -> list[str]:
    out = []
    if isinstance(node, dict):
        where = node.get("section_key") if isinstance(node.get("section_key"), str) else where
        for k, v in node.items():
            pat = ID_PATTERNS.get(k)
            if pat and isinstance(v, str) and not pat.match(v):
                out.append(f"{where or 'batch'} {k} {v!r} is not {pat.pattern}")
            elif k in MAX_LEN and isinstance(v, str) and len(v) > MAX_LEN[k]:
                out.append(f"{where or 'batch'} {k} is {len(v)} characters, over the platform's {MAX_LEN[k]}")
            elif isinstance(v, (dict, list)):
                out += identifier_findings(v, where)
    elif isinstance(node, list):
        for v in node:
            out += identifier_findings(v, where)
    return out



# Prose an agent writes *about* a work or an author dates within weeks: a promise about what comes
# next, an inventory of what else the platform holds, a count of tomes. The description describes
# the work; the bio describes the person. Nobody comes back to edit them: the flag is_complete stayed
# false on a finished part, and a bio said its author had no works here the week one was staged
# Only the prose fields are read, never a text: a quoted author may say anything.
STALE_PROSE = (
    (r"\btranslations? (?:will )?follow", "a promise about translations to come"),
    (r"\bwill be (?:added|published|translated|completed|staged)\b", "a promise about the future"),
    (r"\b(?:forthcoming|in preparation|planned|to be added|not yet (?:published|complete))\b", "a claim that dates"),
    (r"\btome by tome\b", "a process claim that ends when the part does"),
    (r"\b(?:has|had) no works\b|\bno works (?:by|of) (?:his|hers|them)\b", "an inventory of the platform's holdings, which changes"),
    (r"\bthe only (?:edition|translation|work|text)\b", "a claim a later upload falsifies"),
    (r"\b(?:currently|so far|at present|at the time of writing)\b", "a present-tense claim that dates"),
    # what this edition has not got: the Leonine Physics said « the Greek is held for a later
    # transcription and is not published here » on two live works, and the Greek came that week
    (r"\bfor (?:a )?later (?:transcription|translation|pass|batch|session)\b", "a promise about a later pass"),
    (r"\bnot (?:yet )?(?:transcribed|published|translated) (?:here|as a text|in full)\b",
     "a claim about what the edition lacks, which dates"),
    (r"\b(?:presented|published|offered) (?:here )?in (?:its|the) \w+ form only\b",
     "a claim about what the edition lacks, which dates"),
    (r"\bno (?:Greek|Latin|English) (?:text )?(?:yet|so far)\b", "an inventory of what the edition lacks"),
)


# A description, a bio or a series blurb says what the work is and who the person is: nothing the
# platform holds elsewhere. Which parts are live, how much is translated, and which edition each
# language comes from are all kept by the sections and by the source records (the information
# button), where they stay true; in a description they were wrong a week later (a bio counting the
# author's works, a description of "the first book of three", a Proclus description listing the
# sources of 65 of 211 propositions). The phrase list above catches the wording agents used before;
# this catches the thing itself: a range of numbered parts, a "we have", a per-language source line.
_UNIT = (r"(?:propositions?|books?|chapters?|volumes?|tomes?|parts?|questions?|quaestiones|articles?|"
         r"sections?|lemmata|distinctions?|disputations?|lectures?|homilies|sermons?|letters?)")
_NUM = r"(?:[IVXLCDM]+|\d+)"
_LANG = r"(?:Greek|Latin|English|Spanish|German|French|Italian|Portuguese|Arabic|Hebrew|Syriac|Armenian)"
CONTINGENT_PROSE = (
    (rf"\b{_UNIT}\s+{_NUM}\s*(?:[-\u2013\u2014]|to|and)\s*{_NUM}\b",
     "a range of parts, which is what the platform holds today"),
    (r"\b(?:only|just)\s+(?:the\s+)?(?:first|second|third|fourth|\d+|[IVX]+)\b",
     "a claim about how much is here"),
    (r"\b(?:on|in|at)\s+(?:this|the)\s+(?:platform|site|website)\b|\bwe\s+(?:have|offer|publish)\s+(?:the|a|an|both|all|only|two|three|four|five|six|\d+)\b",
     "an inventory of the platform's holdings"),
    (rf"(?:^|[.;]\s+){_LANG}(?:\s*\([^)]{{0,80}}\))?:\s", "a per-language source line"),
    (r"\beditions?\b|\b(?:digiti[sz]ed|transcribed|scanned?)\b|\b(?:AI|machine)[- ](?:assisted )?(?:translation|reading)\b",
     "source information"),
    (r"(?-i:\([A-Z][a-z]+(?: [A-Z][a-z]+)?,? (?:1\d{3}|20\d{2})\))", "a bibliographic citation"),
)
RANGE_OF_PARTS = CONTINGENT_PROSE[0]
WHERE_IT_GOES = ("it belongs to the source records (the information button) or to the sections, "
                 "which stay true when more is added; the description says what the work is")


def _edit_fields(manifest) -> list[tuple[str, str]]:
    """The description or bio an `edit` batch sets: `{"op": "update_work", "set": {"description": ...}}`."""
    out = []
    for w in manifest.get("works", []):
        for op in w.get("operations") or []:
            for key in ("description", "bio"):
                value = (op.get("set") or {}).get(key)
                if isinstance(value, str):
                    out.append((f"work {w.get('slug')} {op.get('op')} {key}", value))
    return out


def gate_prose(manifest) -> list[str]:
    """The work descriptions, the author bios and the batch summary must describe, not date."""
    out = []
    fields = [("summary", manifest.get("summary") or "")]  # a batch summary may name its range
    described = []
    for w in manifest.get("works", []):
        work = w.get("work") or w
        described.append((f"work {w.get('slug') or work.get('slug') or work.get('canonical_key')}",
                          work.get("description") or ""))
    for a in manifest.get("authors", []):
        described.append((f"author {a.get('author_key') or a.get('name') or '?'}",
                          a.get("bio") or a.get("description") or ""))
    for s in manifest.get("work_series", []):
        described.append((f"work_series {s.get('series_key') or s.get('slug') or '?'}",
                          s.get("description") or ""))
    described += _edit_fields(manifest)
    fields += described
    for where, text in fields:
        for pat, why in STALE_PROSE:
            for m in re.finditer(pat, text, re.I):
                out.append(f"{where}: «{m.group(0)}» is {why}; say what the work is or who the person "
                           f"is, not what will come or what else exists")
    for where, text in described:
        for pat, why in CONTINGENT_PROSE:
            for m in re.finditer(pat, text, re.I):
                out.append(f"{where}: «{m.group(0).strip()}» is {why}; {WHERE_IT_GOES}")
    # Our own source records outlive the batch that declares them: a later batch attaches more sections
    # to the same key, so a title or credit that names a range of parts is false from then on.
    for src in manifest.get("sources", []):
        if src.get("rights_basis") not in ("public_domain_edition", "own_contribution"):
            continue
        for field in ("title", "attribution_text"):
            for m in re.finditer(RANGE_OF_PARTS[0], src.get(field) or "", re.I):
                out.append(f"source {src.get('source_key')} {field}: «{m.group(0)}» is {RANGE_OF_PARTS[1]}; "
                           "a source record is reused by every later batch of the work, so name the edition, "
                           "not the part of it this batch carries")
    return out


def gate_text_screen(manifest, *, store: cache.Store | None = None) -> list[str]:
    """Offline equivalent of the platform's /validate mechanical text screen.

    Catches stray_star, unpaired_quotes, spaced_punctuation, split_word,
    note_mark, page_marker, code_block, duplicate_paragraph and numeral_case
    before staging, so online /validate never surprises an agent late.
    """
    out = []
    live: set[str] = set()
    for key, langs in sections_by_key(manifest).items():
        for lang, content in langs.items():
            if store is not None and store.enabled:
                ck = f"{key}:{lang}:{cache.hash_str(content)}"
                live.add(ck)
                hit = store.get("text_screen", ck)
                if hit is not None:
                    out.extend(hit)
                    continue
                res = [f"{key} [{lang}]: {f.count} × {f.code} near {f.examples[0]!r}"
                       for f in text_screen.screen_text(content, lang)]
                store.set("text_screen", ck, res)
                out.extend(res)
            else:
                for f in text_screen.screen_text(content, lang):
                    out.append(f"{key} [{lang}]: {f.count} × {f.code} near {f.examples[0]!r}")
    if store is not None and store.enabled:
        store.prune("text_screen", live)
    return out


def gate_metadata(manifest) -> list[str]:
    out = identifier_findings(manifest)
    for key, t in text_records(manifest):
        lang = t.get("language")
        if t.get("op") == "put_text" and t.get("expected_text_id"):
            continue  # a replacement inherits the live text's provenance
        missing = [f for f in ("language", "source_key", "role", "license_code", "rights_basis")
                   if not t.get(f)]
        if t.get("role") == "transcription" and not t.get("source_locator"):
            missing.append("source_locator")
        if missing:
            out.append(f"{key} [{lang}]: missing {', '.join(missing)}")
    # The platform warns on this: the edition's year is what makes the claim checkable.
    for src in manifest.get("sources", []):
        if src.get("rights_basis") == "public_domain_edition" and not src.get("publication_year"):
            out.append(f"source {src.get('source_key')}: public_domain_edition without publication_year "
                       "(the year of the edition transcribed)")
    return out


def gate_orthography(manifest, allow: set[str], language: str = "la", *,
                     store: cache.Store | None = None) -> list[str]:
    out = []
    allow_sha = cache.hash_obj(sorted(allow)) if (store is not None and store.enabled) else ""
    live: set[str] = set()
    for label, text in manifest_units(manifest, language):
        if store is not None and store.enabled:
            ck = f"{label}:{allow_sha}:{cache.hash_str(text)}"
            live.add(ck)
            hit = store.get("orthography", ck)
            if hit is not None:
                out.extend(hit)
                continue
            bad = failing(screen_text(text, allow))
            res = [f"{label}: {cat}: {', '.join(f'{t}×{n}' for t, n in counter.most_common(5))}"
                   for cat, counter in sorted(bad.items())]
            store.set("orthography", ck, res)
            out.extend(res)
        else:
            bad = failing(screen_text(text, allow))
            for cat, counter in sorted(bad.items()):
                ex = ", ".join(f"{t}×{n}" for t, n in counter.most_common(5))
                out.append(f"{label}: {cat}: {ex}")
    if store is not None and store.enabled:
        store.prune("orthography", live)
    return out


def gate_breathing(manifest, *, store: cache.Store | None = None) -> list[str]:
    """Damaged Greek: a breathing past a word's opening vowels, and the marks a converted digital
    text carries (``greek_screen``)."""
    out = []
    live: set[str] = set()
    units = [(key, lang, alignment.link_display(text)) for key, langs in sections_by_key(manifest).items()
             for lang, text in sorted(langs.items()) if lang.startswith("grc") and text]
    counts = Counter(w for _, _, text in units for w in greek_screen.words(text))
    for key, lang, text in units:
        ck = ""
        if store is not None and store.enabled:
            # a fragment is judged by how often it stands in the batch
            ck = f"{key}:{lang}:{cache.hash_str(text)}:{cache.hash_obj(sorted(w for w in set(greek_screen.words(text)) if counts[w] == 1))}"
            live.add(ck)
            hit = store.get("breathing", ck)
            if hit is not None:
                out.extend(hit)
                continue
        res = [f"{key} ({lang}): {n} × {w}: a breathing past the word's opening vowels (words run "
               "together, or a displaced mark): fix it on the print; waive a genuine form"
               for w, n in greek_screen.screen_text(text).most_common()]
        res += [f"{key} ({lang}): {what}: « {excerpt} »: fix it on the print; waive what the print has"
                for what, excerpt in greek_screen.damage(text, counts)]
        if ck:
            store.set("breathing", ck, res)
        out.extend(res)
    if store is not None and store.enabled:
        store.prune("breathing", live)
    return out


def gate_spelling(manifest, rows, allow: set[str], language: str = "la", *,
                  store: cache.Store | None = None) -> list[str]:
    """Forms the corpus spelling map changes, or a space before a stop,
    left in the text (the work's edition was built without the map)."""
    out = []
    cfg_sha = (
        cache.hash_obj([[(r.form, r.edition, r.whole, r.exact_case, r.ending) for r in (rows or ())], sorted(allow)])
        if (store is not None and store.enabled) else ""
    )
    live: set[str] = set()
    for label, text in manifest_units(manifest, language):
        if store is not None and store.enabled:
            ck = f"{label}:{cfg_sha}:{cache.hash_str(text)}"
            live.add(ck)
            hit = store.get("spelling", ck)
            if hit is not None:
                out.extend(hit)
                continue
        res: list[str] = []
        hits = house.screen(text, rows, allow) if rows else Counter()
        if hits:
            ex = ", ".join(f"{k}×{n}" for k, n in hits.most_common(5))
            res.append(f"{label}: {sum(hits.values())} form(s) the spelling map changes: {ex}. "
                       "Re-run `expand run` (or `python3 -m exscriptor.house apply` on a legacy "
                       "transcription/ layer) and rebuild; for an edit batch over live text, apply "
                       "it to the live snapshot and rebuild with build_edit_manifest.py")
        spaced = house.fix_spacing(text)[1]
        if spaced:
            res.append(f"{label}: {spaced} space(s) before a stop (CC [2.10]). Re-run `expand run` "
                       "(or `python3 -m exscriptor.house apply`) and rebuild")
        if store is not None and store.enabled:
            store.set("spelling", ck, res)
        out.extend(res)
    if store is not None and store.enabled:
        store.prune("spelling", live)
    return out


def gate_quotes(manifest, *, store: cache.Store | None = None) -> list[str]:
    """An English translation uses English quotation marks, never « »."""
    out = []
    for key, langs in sections_by_key(manifest).items():
        text = langs.get("en") or ""
        n = sum(text.count(c) for c in "«»‹›")
        if n:
            out.append(f"{key} en: {n} Latin quotation mark(s) « ». Run `python3 -m exscriptor.house "
                       "quotes` on the translation-en/ files and rebuild")
    return out


def _parent_keys(manifest) -> set[str]:
    """Section keys (qualified as in ``sections_by_key``) that have child sections."""
    works = manifest.get("works") if isinstance(manifest, dict) else None
    if not isinstance(works, list):
        return set()
    multi = len(works) > 1
    out: set[str] = set()
    for w in works:
        slug = w.get("slug") or ""
        for s in w.get("sections") or []:
            pk = s.get("parent_key")
            if pk:
                out.add(f"{slug}/{pk}" if multi else pk)
    return out


def gate_seams(manifest, sources: list[dict] = (), *, store: cache.Store | None = None) -> list[str]:
    """Paragraphs cut mid-sentence. ``sources``: the live texts a translation
    batch is read against (``--source``). Their languages the batch does not
    carry are checked too, for the sections it touches: a translation of a
    cut source mirrors the cut, and the finding must name the source, which
    is corrected live first (an ``edit`` batch), then the translation."""
    secs = sections_by_key(manifest)
    parents = _parent_keys(manifest)
    for doc in sources:
        parents |= _parent_keys(doc)
    out = []
    live: set[str] = set()

    def _run_one(key: str, lang: str, content: str, has_ch: bool) -> list[str]:
        if store is not None and store.enabled:
            ck = f"{key}:{lang}:{int(has_ch)}:{cache.hash_str(content)}"
            live.add(ck)
            hit = store.get("seams", ck)
            if hit is not None:
                return hit
            res = _seam_findings(key, lang, content, has_children=has_ch)
            store.set("seams", ck, res)
            return res
        return _seam_findings(key, lang, content, has_children=has_ch)

    for key, langs in secs.items():
        has_ch = key in parents
        for lang, content in langs.items():
            out += _run_one(key, lang, content, has_ch)
    seen = {(k, l) for k, langs in secs.items() for l in langs}
    for doc in sources:
        for key, langs in sections_by_key(doc).items():
            for lang, content in langs.items() if key in secs else ():
                if (key, lang) not in seen:
                    seen.add((key, lang))
                    out += _run_one(key, f"{lang}, source", content, key in parents)
    if store is not None and store.enabled:
        store.prune("seams", live)
    return out


def _seam_findings(key: str, lang: str, content: str, *, has_children: bool = False) -> list[str]:
    return (
        [f"{key} [{lang}] block {idx + 1}: {kind}: {snip[:90]!r}"
         for idx, kind, snip in seams.seam_violations(content, has_children=has_children,
                                                     language=lang.split(",")[0])]
        + [f"{key} [{lang}] block {idx + 1}: {kind}: {snip[:90]!r}"
           for idx, kind, snip in seams.note_violations(content)]
    )


def parity(langs: dict[str, str]) -> list[str]:
    """Block, footnote and link counts that differ across one section's languages."""
    out = []
    for label, measure in (("blocks", lambda c: len(alignment.blocks(c))),
                           ("footnotes", lambda c: len(FOOTNOTE.findall(c)) - len(EDITORIAL.findall(c))),
                           ("links", scripture.link_count)):  # a link, not every « [[ »: « [[Cayetano](/works/…)] » is none
        counts = {lang: measure(c) for lang, c in langs.items()}
        if label == "blocks" and (any(l.startswith("grc") for l in counts) or 1 in counts.values()):
            continue  # a Greek text or a source set as one block has its own paragraphs (2026-12-05)
        if len(set(counts.values())) > 1:
            out.append(f"{label} differ: " + ", ".join(f"{l}={n}" for l, n in sorted(counts.items())))
        elif label == "blocks":
            # a note that left its block: the section's totals agree and the pairs do not
            per = {l: [len(FOOTNOTE.findall(b)) - len(EDITORIAL.findall(b)) for b in alignment.blocks(c)]
                   for l, c in langs.items() if not l.startswith("grc") and len(alignment.blocks(c)) > 1}
            if len(per) > 1 and len(set(map(sum, per.values()))) == 1 and len(set(map(tuple, per.values()))) > 1:
                at = next(i for i, xs in enumerate(zip(*per.values())) if len(set(xs)) > 1)
                out.append(f"footnotes move between blocks, first at block {at + 1}: "
                           + ", ".join(f"{l}={v[at]}" for l, v in sorted(per.items())))
            md_counts = {lang: text_screen.markdown_block_count(c) for lang, c in langs.items()}
            if all(v is not None for v in md_counts.values()) and len(set(md_counts.values())) > 1:
                out.append("markdown blocks differ (check bare '1. ' list lines or indentation): "
                           + ", ".join(f"{l}={n}" for l, n in sorted(md_counts.items())))
    # numbered notes (« ^[1046. …] ») that count alike but number apart: one language's
    # numbering slipped (Lennerz thesis 21, batch 920: the English one behind the Latin)
    nums = {lang: NOTE_NUMBER.findall(c) for lang, c in langs.items()}
    if all(nums.values()) and len({len(v) for v in nums.values()}) == 1 and len({tuple(v) for v in nums.values()}) > 1:
        at = next(i for i, xs in enumerate(zip(*nums.values())) if len(set(xs)) > 1)
        out.append(f"note numbers differ from note {at + 1}: "
                   + ", ".join(f"{l}={v[at]}" for l, v in sorted(nums.items())))
    return out


def gate_parity(manifest, sources: list[dict] = (), *, store: cache.Store | None = None) -> list[str]:
    """``sources``: the live texts a translation-only batch is read against
    (``--source``), so its notes are counted against the Latin it pairs with."""
    secs = sections_by_key(manifest)
    for doc in sources:
        for key, langs in sections_by_key(doc).items():
            if key in secs:
                for lang, content in langs.items():
                    secs[key].setdefault(lang, content)
    if store is None or not store.enabled:
        return [f"{key}: {d}" for key, langs in secs.items()
                if len(langs) > 1 for d in parity(langs)]
    out: list[str] = []
    live: set[str] = set()
    for key, langs in secs.items():
        if len(langs) <= 1:
            continue
        ck = f"{key}:{cache.hash_obj([[l, cache.hash_str(c)] for l, c in sorted(langs.items())])}"
        live.add(ck)
        hit = store.get("parity", ck)
        if hit is not None:
            out.extend(hit)
            continue
        res = [f"{key}: {d}" for d in parity(langs)]
        store.set("parity", ck, res)
        out.extend(res)
    store.prune("parity", live)
    return out


# Reference milestones in sequence: Bekker's line (« {{632b14}} ») and Stephanus's section
# (« {{17a}} »). A gap in the run is text lost: First1K numbers one History of Animals
# chapter « 49b », the English prep read plain numbers only, and IX 632b14-633b8 went
# missing from a staged batch that passed every other gate (2026-12-21).
BEKKER_REF = re.compile(r"\{\{(\d{1,4})([ab])(\d{1,2})\}\}")
STEPHANUS_REF = re.compile(r"\{\{(\d{1,4})([a-e])\}\}")


def _bekker_next(a, b, first, last) -> bool:
    """``first``, ``last``: the run's first and last line. A treatise's first page opens both
    columns below its title (24a10, 24b10), and one that ends mid-page ends both early (24a9, 24b9)."""
    (p, c, n), (q, d, m) = a, b
    if (p, c) == (q, d):
        return m <= n + 5  # a heading's or a grid's gap of up to four lines
    turn = (q == p and c == "a" and d == "b") or (q == p + 1 and c == "b" and d == "a")
    if not turn:
        return False
    if q == first[0] and m <= first[2] + 5:
        return True  # the first page: column b opens where column a did
    return m <= 5 and (n >= 20 or (q, d) == last[:2])


def _stephanus_next(a, b, first, last) -> bool:
    (p, c), (q, d) = a, b
    return (q == p and ord(d) == ord(c) + 1) or (q == p + 1 and d == "a")


def reference_jumps(text: str) -> list[tuple[str, str]]:
    """Each place where a text's reference milestones skip, in reference order: (last held, next held)."""
    out = []
    for rx, conv, ok, fmt in (
            (BEKKER_REF, lambda t: (int(t[0]), t[1], int(t[2])), _bekker_next, lambda r: f"{r[0]}{r[1]}{r[2]}"),
            (STEPHANUS_REF, lambda t: (int(t[0]), t[1]), _stephanus_next, lambda r: f"{r[0]}{r[1]}")):
        refs = sorted({conv(t) for t in rx.findall(text)})
        out += [(fmt(a), fmt(b)) for a, b in zip(refs, refs[1:]) if not ok(a, b, refs[0], refs[-1])]
    return out


def gate_continuity(manifest) -> list[str]:
    """Reference milestones with a gap: a whole work in a create or append_sections batch, else
    each section. Read in the language that carries the most milestones (the original's), and
    not in a commentary, which stops where its author stops."""
    works = manifest.get("works") if isinstance(manifest, dict) else None
    works = works if isinstance(works, list) else []
    if any(s.get("commented_locus") for w in works for s in w.get("sections") or []):
        return []
    whole = manifest.get("mode") in ("create", "append_sections")
    multi = len(works) > 1
    groups: dict[str, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))
    for key, langs in sections_by_key(manifest).items():
        g = (key.split("/")[0] if multi else "") if whole else key
        for lang, content in langs.items():
            groups[g][lang].append(content)
    out = []
    for g, langs in groups.items():
        text = max(("\n".join(v) for v in langs.values()),
                   key=lambda t: len(BEKKER_REF.findall(t)) + len(STEPHANUS_REF.findall(t)))
        out += [f"{g or 'work'}: the reference milestones jump from {a} to {b}: text lost between them, "
                "line numbers never placed, or a gap the print has (waive that with the reason)" for a, b in reference_jumps(text)]
    return out


def gate_scripture(manifest, sources: list[dict] = (), *, store: cache.Store | None = None) -> list[str]:
    return gate_links(manifest, sources, store=store)[0]


def gate_link_targets(manifest, *, store: cache.Store | None = None) -> list[str]:
    """A Scripture link the finder would not make at its place: the words cite another place or none
    (« [[Psalm. 8|psalmi:81:6]] », « Pope [[John XI|ioannes:caput.11]] »). A printer's wrong numeral is
    corrected in the words, with its editor's note (house style rule 4), never linked past them. A right link
    the finder alone does not make takes a waiver saying why."""
    cached = store is not None and store.enabled
    bible, out, live = scripture.index(), [], set()
    for key, langs in sections_by_key(manifest).items():
        for lang, text in langs.items():
            if "[[" not in text:
                continue
            ck = cache.hash_str(text)
            hit = store.get("link_targets", ck) if cached else None
            if hit is None:
                hit = [f"{key} [{lang}]: link {display!r} -> {target}, where the words read "
                       f"{('as ' + finder) if finder else 'as no citation'}"
                       for display, target, finder in scripture.contradicted(text, bible)]
                if cached:
                    store.set("link_targets", ck, hit)
            live.add(ck)
            out.extend(hit)
    if cached:
        store.prune("link_targets", live)
    return out


def gate_links(manifest, sources: list[dict] = (), *, store: cache.Store | None = None) -> tuple[list[str], list[str]]:
    """A citation ``scripture.link_manifest`` would link and the text leaves plain, of Scripture
    and of the library's other works; live texts in ``sources`` are fixed, as ``parity`` reads them."""
    cached = store is not None and store.enabled
    out, live = [], set()
    for key, (records, fixed) in scripture.sections(manifest, sources).items():
        langs = {lang: r["content"] for lang, r in records.items()} | fixed
        ck = f"{key}:{cache.hash_obj([[l, cache.hash_str(c), l in fixed] for l, c in sorted(langs.items())])}"
        hit = store.get("scripture", ck) if cached else None
        if hit is None:
            hit = [f"{key} [{lang}]: unlinked {c.display!r} -> {c.target}"
                   for lang, (_, added) in scripture.pending(langs, frozenset(fixed)).items() for c in added]
            if cached:
                store.set("scripture", ck, hit)
        live.add(ck)
        out.extend(hit)
    if cached:
        store.prune("scripture", live)
    bible = scripture.index()
    verses = [f for f in out if f.rsplit(" -> ", 1)[1].split(":")[0] in bible]
    return verses, [f for f in out if f not in verses]


def scripture_fix(manifest_path: Path, work_dir: Path, manifest: dict, sources=()) -> str:
    """The command that links a manifest: its builder when it has one, else the linker in place."""
    rec = work_dir / "BUILD.json"
    if rec.is_file() and manifest_path.name in json.loads(rec.read_text(encoding="utf-8")):
        # BUILD.json does not record --languages: the manifest's own, source first as the builder wrote them
        langs = ",".join(dict.fromkeys(t["language"] for _, t in text_records(manifest) if t.get("language")))
        return f"python3 -m exscriptor.build {work_dir} --languages {langs} --force"
    if scripture.anchors_pages(manifest):
        return ("this manifest anchors page scans to its text, so linking in place would move them: "
                "the builder that wrote it must link before it anchors (exscriptor.scripture.link_manifest)")
    return (f"python3 -m exscriptor.scripture link {manifest_path}"
            + "".join(f" --source {p}" for p in sources) + ", then preflight again")


def gate_alignment(manifest, reports, sources: list[dict], source_language: str = "la") -> list[str]:
    """One alignment report per translated language (« <stem>.json » or
    « <stem>.<lang>.json »): a batch carrying en and es needs both."""
    # Only a TRANSLATION is aligned to a source; an original text in another
    # language (a modern introduction) has nothing to pair with.
    # A reconcile's corrected translation has role « correction »: a language
    # is a target when it carries translations and is not a source language.
    # A correction of the source language itself (an edit to a text with no
    # provenance to inherit) is never a target.
    # Pairing is of the text without its milestones, as `alignment screen` pairs it: a
    # batch that only numbers a translation changes no pair.
    manifest, sources = alignment.without_milestones(manifest), alignment.without_milestones(sources)
    records = [t for _, t in text_records(manifest) if t.get("language")]
    live_records = [t for doc in sources for _, t in text_records(doc) if t.get("language")]
    originals = {source_language} | {t["language"] for t in records + live_records
                                     if t.get("role") in ("transcription", "source_text")}
    targets = {t["language"] for t in records if t.get("role") == "translation"} | {
        t["language"] for t in records
        if (t.get("role") == "correction" or t.get("op") == "put_text") and t["language"] not in originals}
    # A re-cut original changes the pairing of a live translation the batch does not carry.
    live_langs = {t["language"] for t in live_records} - originals - targets
    targets = sorted(targets | {t for t in live_langs
                                if any(alignment.pairs_by_section(manifest, s, t, sources) for s in originals)})
    if not targets:
        return []
    if isinstance(reports, (str, Path)) or reports is None:
        reports = [reports] if reports else []
    by_target: dict[str, list[dict]] = defaultdict(list)
    for path in reports:
        if path is not None and Path(path).exists():
            rep = json.loads(Path(path).read_text(encoding="utf-8"))
            by_target[rep.get("target")].append(rep)
    out = []
    for target in targets:
        reps = by_target.get(target) or []
        if not reps:
            if not any(alignment.pairs_by_section(manifest, s, target, sources) for s in originals):
                continue  # a reconcile that changes nothing in this language
            out.append(f"batch carries {target!r} and no alignment report for it among "
                       f"{[str(p) for p in reports] or 'none'} "
                       f"(python3 -m exscriptor.alignment screen ... --target {target})")
            continue
        if len(reps) == 1:
            rep = reps[0]
            src_lang = rep.get("source_language", source_language)
            pairs = alignment.pairs_by_section(manifest, src_lang, target, sources)
            out += alignment.check(pairs, rep)
            continue
        all_keys: set[str] = set()
        covered_keys: set[str] = set()
        for rep in reps:
            src_lang = rep.get("source_language", source_language)
            raw_pairs = alignment.pairs_by_section(manifest, src_lang, target, sources)
            all_keys |= set(raw_pairs)
            matched = {k: v for k, v in raw_pairs.items() if v[0]}
            covered_keys |= set(matched)
            out += alignment.check(matched, rep)
        for missing_key in sorted(all_keys - covered_keys):
            out.append(f"{missing_key}: no source text for this section (pass --source)")
    return out


def section_slugs(manifest) -> dict[tuple[str | None, str], str]:
    """{(work slug, section slug): manifest key}, plus (None, slug) when the
    slug is unambiguous; keys are qualified as in a multi-work manifest."""
    works = manifest.get("works") if isinstance(manifest, dict) else None
    if not isinstance(works, list):
        return {}
    out: dict = {}
    seen: dict = {}
    for w in works:
        for s in w.get("sections") or []:
            if not (isinstance(s, dict) and s.get("slug") and s.get("section_key")):
                continue
            key = f"{w.get('slug')}/{s['section_key']}" if len(works) > 1 else s["section_key"]
            out[(w.get("slug"), s["slug"])] = key
            seen.setdefault(s["slug"], set()).add(key)
    out.update({(None, slug): next(iter(keys)) for slug, keys in seen.items() if len(keys) == 1})
    return out


NOTE_OPEN = "^["


def strip_notes(text: str) -> str:
    """Text without its inline notes (« ^[…] », brackets nested)."""
    if NOTE_OPEN not in text:
        return text
    out, i, n = [], 0, len(text)
    while i < n:
        j = text.find(NOTE_OPEN, i)
        if j == -1:
            out.append(text[i:])
            break
        if j > i:
            out.append(text[i:j])
        depth, k = 1, j + 2
        while k < n and depth:
            c = text[k]
            if c == "[":
                depth += 1
            elif c == "]":
                depth -= 1
            k += 1
        i = k
    return "".join(out)


def words(text: str) -> list[str]:
    """Lowercased words of a block, notes, markup and link targets ignored."""
    return re.findall(r"[^\W_]+", strip_notes(alignment.link_display(text)).lower())


DUPLICATE_MIN_WORDS = 12


def duplicate_pages(work_dir: Path, *, min_words: int = 40, threshold: float = 0.85,
                    store: cache.Store | None = None) -> list[str]:
    """Detect page files whose normalized text copies another page file (#2).

    A pasted/duplicated page creates both a duplicate passage and a missing-page
    hole elsewhere. Uses 5-word shingles across all pages in O(N) time so both
    adjacent and block-offset copies (e.g. p208-212 copying p202-206) are caught
    with zero external dependencies. Legitimate repeated tables/indices can be
    waived in ``preflight-waivers.json``.
    """
    candidates: list[Path] = []
    try:
        cfg = json.loads((work_dir / "work.json").read_text(encoding="utf-8"))
        pf_dir = (cfg.get("page_files") or {}).get("dir")
        if pf_dir:
            candidates.append(work_dir / pf_dir)
    except (OSError, ValueError):
        pass
    for name in ("edition", "diplomatic", "transcription", "cleanup"):
        p = work_dir / name
        if p not in candidates:
            candidates.append(p)
    page_dir = next((d for d in candidates if d.is_dir() and any(d.glob("*.md"))), None)
    if page_dir is None:
        return []
    files = sorted(page_dir.glob("*.md"))
    dir_ck = ""
    if store is not None and store.enabled:
        file_shas = [(f.name, cache.hash_bytes(f.read_bytes())) for f in files]
        dir_ck = cache.hash_obj([page_dir.name, min_words, threshold, file_shas])
        hit = store.get("dup_pages", dir_ck)
        if hit is not None:
            return hit
    shingle_size = 5
    pages_data: list[tuple[str, int, set[tuple[str, ...]]]] = []
    index: dict[tuple[str, ...], list[int]] = defaultdict(list)
    for f in files:
        raw = re.sub(r"<!--.*?-->", " ", f.read_text(encoding="utf-8"), flags=re.S)
        words = re.findall(r"[^\W\d_]+", raw.lower())
        if len(words) < min_words:
            continue
        shingles = {tuple(words[i:i + shingle_size]) for i in range(len(words) - shingle_size + 1)}
        if not shingles:
            continue
        idx = len(pages_data)
        pages_data.append((f.name, len(words), shingles))
        for sh in shingles:
            index[sh].append(idx)

    pair_hits: dict[tuple[int, int], int] = defaultdict(int)
    for posting in index.values():
        if len(posting) < 2 or len(posting) > 20:
            continue  # skip boilerplate shingles repeated across >20 pages (running heads)
        for a_i in range(len(posting)):
            for b_i in range(a_i + 1, len(posting)):
                pair_hits[(posting[a_i], posting[b_i])] += 1

    out: list[str] = []
    for (i, j), shared in sorted(pair_hits.items()):
        if shared < 10:
            continue
        name_i, words_i, sh_i = pages_data[i]
        name_j, words_j, sh_j = pages_data[j]
        denom = min(len(sh_i), len(sh_j))
        ratio = len(sh_i & sh_j) / denom if denom else 0.0
        if ratio >= threshold:
            out.append(
                f"{page_dir.name}/{name_j} duplicates {page_dir.name}/{name_i} "
                f"({ratio:.0%} overlap across {min(words_i, words_j)} words): "
                "one page file copied another instead of reading its own scan"
            )
    if store is not None and store.enabled:
        store.set("dup_pages", dir_ck, out)
        store.prune("dup_pages", {dir_ck})
    return out


# Blocks the print itself repeats (live audit 2026-12-05, 18 of 19 duplicate findings):
# the *Parallela* list under each article, a short « Sed contra est » citing the same
# verse, a one-line bold heading.
PRINTED_REPEAT = re.compile(r"^\s*(?:\*Parallela:|\*\*Sed contra est\*\*.{0,200}$|\*\*[^*\n]{1,116}\*\*\s*$)", re.S)


def gate_duplicates(manifest, *, store: cache.Store | None = None) -> list[str]:
    seen: dict[tuple[str, str], str] = {}
    out = []
    live: set[str] = set()
    for key, lang, content in ledger.manifest_texts(manifest):
        if store is not None and store.enabled:
            ck = cache.hash_str(content)
            live.add(ck)
            entries = store.get("dup_display", ck)
            if entries is None:
                entries = []
                for i, block in enumerate(alignment.blocks(content)):
                    w = words(block)
                    if len(w) < DUPLICATE_MIN_WORDS or PRINTED_REPEAT.match(block):
                        continue
                    # quoted as a reader sees it, so the finding reads the same before and after its
                    # citations are linked, and a link batch's ratchet knows it for the live text's own
                    entries.append([i, cache.hash_str(" ".join(w)), alignment.link_display(block)[:80]])
                store.set("dup_display", ck, entries)
            for i, whash, preview in entries:
                k = (lang, whash)
                if k in seen:
                    out.append(f"{key} [{lang}] block {i + 1} repeats {seen[k]}: {preview!r}")
                else:
                    seen[k] = f"{key} block {i + 1}"
        else:
            for i, block in enumerate(alignment.blocks(content)):
                w = words(block)
                if len(w) < DUPLICATE_MIN_WORDS or PRINTED_REPEAT.match(block):
                    continue
                k = (lang, " ".join(w))
                if k in seen:
                    out.append(f"{key} [{lang}] block {i + 1} repeats {seen[k]}: {alignment.link_display(block)[:80]!r}")
                else:
                    seen[k] = f"{key} block {i + 1}"
    if store is not None and store.enabled:
        store.prune("dup_display", live)
    return out


def read_source_flow(paths) -> list[str]:
    """Source paragraphs in reading order: files given, or a directory's
    ``*.txt`` in name order; one paragraph per non-empty line."""
    files: list[Path] = []
    for p in map(Path, paths):
        files += sorted(p.glob("*.txt")) if p.is_dir() else [p]
    return [line for f in files for line in f.read_text(encoding="utf-8").splitlines() if line.strip()]


SOURCE_KEY_WORDS = 8


def gate_source_order(manifest, flow: list[str], language: str = "la") -> list[str]:
    """Every transcription block, in manifest order, is the next paragraph of
    the supplied source, matched by its opening words.

    A source line skipped between two matched blocks must be accounted for:
    a label in capitals (« SECTIO II », « PROOEMIUM »), or present in the batch
    as a title, a note or inside a block, with or without a leading label and
    numeral (« SECTIO II Utrum … » against the title « Utrum … »). A short
    line is no exception: a dropped marginal is two or three words.

    An edit batch replaces some texts, not the work: each of its texts is
    checked on its own, and the source between them is not missing."""
    if not flow:
        return []
    partial = any(w.get("import_mode") == "edit" for w in manifest.get("works") or [])
    src = [words(line) for line in flow]
    index: dict[tuple[str, ...], list[int]] = defaultdict(list)
    for j, w in enumerate(src):
        index[tuple(w[:SOURCE_KEY_WORDS])].append(j)
    texts = [(k, c) for k, lang, c in ledger.manifest_texts(manifest) if lang == language]
    titles = [str(t) for t in _titles(manifest)]
    whole = " " + " ".join(" ".join(words(x)) for x in titles + [c for _, c in texts]
                           + re.findall(r"\^\[([^\]]*)\]", " ".join(c for _, c in texts))) + " "

    def covered(k: int) -> bool:
        w, line = src[k], flow[k].strip()
        if not w or (len(w) <= 2 and line == line.upper()):
            return True
        return f" {' '.join(w)} " in whole or (len(w) > 3 and f" {' '.join(w[2:])} " in whole)

    def find(w: list[str], cursor: int, used: dict) -> int | None:
        hits = index.get(tuple(w[:SOURCE_KEY_WORDS]))
        if not hits:   # a reading corrected inside the opening words
            head = w[:12]
            hits = [j for j, s in enumerate(src)
                    if s and difflib.SequenceMatcher(None, s[:12], head).ratio() >= 0.75]
        if not hits:
            return None
        return next((j for j in hits if j > cursor and j not in used),
                    next((j for j in hits if j not in used), hits[0]))

    out, used, cursor = [], {}, -1
    for key, content in texts:
        if partial:
            cursor = -1
        for i, block in enumerate(alignment.blocks(content)):
            w = words(block)
            if len(w) < 4:
                continue
            where = f"{key} block {i + 1}"
            j = find(w, cursor, used)
            if j is None:
                out.append(f"{where}: not in the source: {block[:70]!r}")
                continue
            if j in used:
                out.append(f"{where}: repeats source paragraph {j + 1}, already at {used[j]}: {block[:60]!r}")
            elif j < cursor:
                out.append(f"{where}: out of order, source paragraph {j + 1} after {cursor + 1}: {block[:60]!r}")
            else:
                if cursor >= 0:
                    out += [f"source paragraph {k + 1} missing before {where}: {flow[k][:70]!r}"
                            for k in range(cursor + 1, j) if not covered(k)]
                cursor = j
            used.setdefault(j, where)
    return out


def _sections(node):
    if isinstance(node, dict):
        if "section_key" in node or "section_type" in node:
            yield node
        for k, v in node.items():
            if k != "texts":
                yield from _sections(v)
    elif isinstance(node, list):
        for v in node:
            yield from _sections(v)


def with_companions(manifest, companions: list) -> dict:
    """One manifest out of batches staged together: the fullest tree, with
    every other batch's texts added to its sections (by key, else slug)."""
    if not companions:
        return manifest
    batches = [manifest, *companions]
    tree = max(batches, key=lambda m: sum(1 for _ in _sections(m)))
    merged = json.loads(json.dumps(tree))
    index = {}
    for sec in _sections(merged):
        for k in (sec.get("section_key"), sec.get("slug")):
            if k:
                index.setdefault(k, sec)
    for m in batches:
        if m is tree:
            continue
        for sec in _sections(m):
            target = index.get(sec.get("section_key")) or index.get(sec.get("slug"))
            if target is None:
                raise ValueError(f"companion section {sec.get('section_key') or sec.get('slug')} "
                                 "is not in the fullest batch's tree")
            target.setdefault("texts", []).extend(json.loads(json.dumps(sec.get("texts") or [])))
    return merged


# « p. 12 », or « t. II, p. 12 » in a multi-volume work: each volume numbers anew.
PAGE_LABEL = re.compile(r"^(?:(?P<vol>[^,]+),\s*)?p\.\s*(?P<n>\d+)$")


def blank_leaves(work_dir: Path) -> set[str]:
    """Leaves whose edition page holds no text (comments, layer tags, ``⟪OMITTED: …⟫``
    markers and the layers the assembly drops aside): blank pages, a verso with only an
    owner's mark, a plate (Franzelin, De divina traditione: leaves 168-172)."""
    pages = work_dir / "edition"
    if not pages.is_dir():
        return set()
    record = work_dir / "assembled" / "ASSEMBLY.json"
    zones = json.loads(record.read_text(encoding="utf-8")).get("drop_layers", []) if record.exists() else []
    drop = [re.compile(rf"<<<{re.escape(z)}>>>.*?<<<END {re.escape(z)}>>>", re.S) for z in zones]

    def text(p):
        t = re.sub(r"<!--.*?-->", "", p.read_text(encoding="utf-8"), flags=re.S)
        for rx in drop:
            t = rx.sub("", t)
        return re.sub(r"<<<(?:END )?[^<>]*>>>|⟪OMITTED:[^⟫]*⟫", "", t).strip()
    return {p.stem for p in pages.glob("*.md") if not text(p)}


def _leaves_between(a: str, b: str) -> set[str]:
    """The leaf stems strictly between two filenames (``pg-183.jpg``, ``pg-185.jpg`` -> {pg-184})."""
    ma, mb = (re.fullmatch(r"(.*?)(\d+)", Path(f).stem) for f in (a, b))
    if not (ma and mb) or ma[1] != mb[1]:
        return set()
    width = len(ma[2])
    return {f"{ma[1]}{k:0{width}d}" for k in range(int(ma[2]) + 1, int(mb[2]))}


def gate_facsimile(manifest, blank: set[str] = frozenset(), *, require_sha256: bool = False) -> list[str]:
    """Pages in reading order: no step back, no gap, offsets rising per
    section from 0 (a first page at a later offset leaves the opening on none).

    Also enforces the server import contract via ``facsimile.validate_rows``:
    valid hierarchical ``section_path``s, non-null ``text_offset`` only on
    sections with original-language text and within length, unique sequences,
    and ``sha256`` hashes when ``require_sha256`` is set.

    A page may be listed twice in a row (it ends one section and opens the
    next); a page listed earlier than its predecessor, or a page number
    skipped, is what a facsimile aligned against the wrong text looks like.
    A volume prefix (« t. II, p. 1 ») starts the count again. A blank leaf
    (``blank``, from ``blank_leaves``) is no page of the work: its row is
    refused, and the gap it leaves is not."""
    out = []
    for w in manifest.get("works") or []:
        out.extend(facsimile.validate_rows(w, require_sha256=require_sha256))
        rows = w.get("facsimile") or []
        order = {}
        for r in rows:
            order.setdefault(r.get("section_path"), len(order))
        rows = sorted(rows, key=lambda r: (order[r.get("section_path")], r.get("sequence") or 0))
        prev = vol = prev_file = None
        last_offset: dict = {}
        for r in rows:
            where = f"{r.get('section_path')} {r.get('page_label')}"
            off, path = r.get("text_offset"), r.get("section_path")
            if Path(str(r.get("filename"))).stem in blank:
                out.append(f"{where}: {r.get('filename')} is a blank leaf: leave it out of the facsimile")
            if path not in last_offset and off:
                out.append(f"{where}: the section's first page starts at offset {off}: its opening is on no page")
            if off is not None and last_offset.get(path) is not None and off < last_offset[path]:
                out.append(f"{where}: offset {off} before the previous page's {last_offset[path]}")
            if off is not None:
                last_offset[path] = off
            m = PAGE_LABEL.match(str(r.get("page_label") or "").strip())
            if not m:
                continue
            n = int(m.group("n"))
            if m.group("vol") != vol:
                prev, vol = None, m.group("vol")
            if prev is not None and n < prev:
                out.append(f"{where}: page {n} after page {prev} in reading order")
            elif prev is not None and n > prev + 1:
                skipped = _leaves_between(prev_file, r.get("filename")) if prev_file else set()
                if not (skipped and len(skipped) == n - prev - 1 and skipped <= blank):
                    gap = f"{prev + 1}" if n == prev + 2 else f"{prev + 1}-{n - 1}"
                    out.append(f"{where}: no row for p. {gap}")
            if prev is None or n >= prev:
                prev_file = r.get("filename")
            prev = n if prev is None else max(prev, n)
    return out


TITLE_PAGE = re.compile(r"(titulus|title[- ]?page|frontispi\w*)", re.I)


def gate_title_page(manifest) -> list[str]:
    """The title page is front matter, not the work's body."""
    out = []
    for w in manifest.get("works") or []:
        for s in w.get("sections") or []:
            key = s.get("section_key") or s.get("slug") or ""
            if TITLE_PAGE.fullmatch(key) or TITLE_PAGE.fullmatch(str(s.get("title") or "").strip()):
                out.append(f"{key}: a title-page section. The title page is front matter, not the work's "
                           "body: drop it (its edition, place and year belong in the source record)")
    return out


# Words a print numbers its divisions with, in the corpus's languages (_plain form).
LABEL_WORDS = {
    "liber", "libellus", "caput", "capitulum", "quaestio", "questio", "articulus", "disputatio",
    "sectio", "subsectio", "tractatus", "tractatio", "pars", "lectio", "distinctio", "dubium",
    "paragraphus", "membrum", "controuersia", "thesis", "propositio", "assertio", "conclusio",
    "book", "chapter", "part", "question", "article", "disputation", "section", "treatise",
    "lecture", "distinction", "doubt", "libro", "capitulo", "parte", "cuestion", "articulo",
    "disputacion", "seccion", "tratado", "leccion", "distincion", "duda", "tesis"}
# A roman numeral (upper case: « Caput dici » is Latin), a number, or an ordinal or cardinal word.
LABEL_NUMBER = re.compile(
    r"[IVXLCDM]+|\d+|(?i:unic\w*|ultim\w*|(?:prim|secund|terti|quart|quint|sext|septim|octau|octav|non|decim|"
    r"undecim|duodecim|uices|uiges|vices|viges|trices|quadrages|quinquages|sexages|septuages|octoges|nonages|"
    r"centes)\w*|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|first|second|third|"
    r"\w+(?:teen|th)|primer\w*|segund\w*|tercer\w*|cuart\w*|s[eé]ptim\w*|noven\w*|d[eé]cim\w*|"
    r"uno|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez)")
_SEP = "\\s.,:;\u2014\u2013\\-()"


def label_prefix(title: str, section_type: str = "") -> str:
    """The label a title opens with (« Liber secundus. » in « Liber secundus. De attributis »,
    « Caput decimum tertium. — » in « Caput decimum tertium. — De … »), or ''. The reader
    already prints « Liber II: » before every title, so the label reads twice."""
    title = title or ""
    m = re.match(r"\W*([^\W\d_]+)", title)
    if not m or _plain(m.group(1)) not in LABEL_WORDS | ({_plain(section_type)} if section_type else set()):
        return ""
    pos, words = m.end(), 0
    while words < 3 and (t := re.match(rf"\s+([^{_SEP}]+)", title[pos:])) and LABEL_NUMBER.fullmatch(t.group(1)):
        pos, words = pos + t.end(), words + 1
    if not words or (pos < len(title) and not re.match(rf"[{_SEP}]", title[pos])):
        return ""
    return title[:pos + re.match(r"(?:\s*[.,:;\u2014\u2013-])*\s*", title[pos:]).end()]


_ROMAN = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100, "D": 500, "M": 1000}
_NUMBER_WORDS = [  # (_plain stem, value), longest first where one stem begins another
    ("undecim", 11), ("duodecim", 12), ("nonages", 90), ("uices", 20), ("uiges", 20), ("trices", 30),
    ("triges", 30), ("quadrages", 40), ("quinquages", 50), ("prim", 1), ("secund", 2), ("terti", 3),
    ("quart", 4), ("quint", 5), ("sext", 6), ("septim", 7), ("octau", 8), ("non", 9), ("decim", 10),
    ("unic", 1), ("first", 1), ("second", 2), ("third", 3), ("fourth", 4), ("fifth", 5), ("sixth", 6),
    ("seuenth", 7), ("eighth", 8), ("ninth", 9), ("tenth", 10), ("one", 1), ("two", 2), ("three", 3),
    ("four", 4), ("fiue", 5), ("six", 6), ("seuen", 7), ("eight", 8), ("nine", 9), ("ten", 10),
    ("eleuen", 11), ("twelue", 12), ("tercer", 3), ("cuart", 4), ("noueno", 9), ("uno", 1),
    ("dos", 2), ("tres", 3), ("cuatro", 4), ("cinco", 5), ("seis", 6), ("siete", 7), ("ocho", 8),
    ("nueue", 9), ("diez", 10)]


def label_number(prefix: str) -> int | None:
    """The number a label prints (« Caput decimum tertium. » 13, « Book XVI. » 16), or None
    when it cannot be read with certainty (« Capitulum ultimum »)."""
    total = 0
    for tok in re.findall(rf"[^{_SEP}]+", prefix)[1:]:
        if re.fullmatch(r"[IVXLCDM]+", tok):
            vals = [_ROMAN[c] for c in tok]
            total += sum(-v if i + 1 < len(vals) and v < vals[i + 1] else v for i, v in enumerate(vals))
        elif tok.isdigit():
            total += int(tok)
        elif hit := next((v for stem, v in _NUMBER_WORDS if _plain(tok).startswith(stem)), None):
            total += hit
        else:
            return None
    return total or None


def new_titles(manifest):
    """(work slug, section key, section-like dict) for every section title a batch writes:
    sections a create or append_sections adds, and in an edit, add_sections and the fields an
    update_section sets (a live section's type is not in the batch: its type is '')."""
    for w in manifest.get("works") or []:
        mode = w.get("import_mode", "create")
        if mode in ("create", "append_sections"):
            for s in w.get("sections") or []:
                yield w.get("slug"), s.get("section_key") or s.get("slug") or s.get("title"), s
        for op in w.get("operations") or [] if mode == "edit" else []:
            if op.get("op") == "add_sections":
                for s in op.get("sections") or []:
                    yield w.get("slug"), s.get("section_key") or s.get("slug") or s.get("title"), s
            elif op.get("op") == "update_section" and ({"title", "title_translations"} & set(op.get("set") or {})):
                sets = op["set"]
                yield w.get("slug"), f"section {op.get('section_id')}", {
                    "title": sets.get("title"), "title_translations": sets.get("title_translations"),
                    "section_type": sets.get("section_type", ""),
                    "show_section_label": sets.get("show_section_label", (op.get("expected") or {}).get(
                        "show_section_label"))}


def gate_section_label(manifest) -> list[str]:
    """The reader prints a section's label before its title (« Liber II: »). A title that is
    its type (« Introductio ») or opens with its own label (« Liber secundus. De attributis »,
    « Book Two. The Moral Attributes ») prints it twice (Meyer 2026-11-22, live). Every
    title the batch writes is checked, in every language, an edit's included (`new_titles`)."""
    out = []
    for _, key, s in new_titles(manifest):
        typ = str(s.get("section_type") or "").strip()
        if s.get("show_section_label") is False:
            continue
        titles = [("", str(s.get("title") or "").strip())] + [
            (f" [{lang}]", str(t or "").strip()) for lang, t in (s.get("title_translations") or {}).items()]
        for lang, title in titles:
            if title and typ and _plain(typ) and _plain(typ) == _plain(title):
                out.append(f"{key}{lang}: the section type «{typ}» is its own title «{title}», so the reader "
                           "prints the word twice. Set \"show_section_label\": false for this section in "
                           "structure.json and rebuild")
            elif title and (head := label_prefix(title, typ)):
                rest = title[len(head):].strip()
                fix = (f"title it «{rest}»" if rest else "set \"show_section_label\": false (the label is "
                       "the whole title)")
                out.append(f"{key}{lang}: the title «{title}» opens with its label «{head.strip()}», and the "
                           f"reader prints the label before every title, so it reads twice: {fix} in "
                           "structure.json (or the titles file) and rebuild")
    return out


TITLE_MARKUP = re.compile(r"\*\*|\^\[|⟦|\[\[|<[a-z!/]|\b_|_\b|\b(?:TODO|FIXME|frag_\w*)\b")


# Latin words no sentence-cased title capitalizes past its first: « Quotuplex Sit Malum », « Ac
# Termino » (195 titles in the manifests, 2026-12). « In », « De », « Ad » may open a work's name
# inside a title (*De amicitia*), so they say nothing.
LATIN_TITLE_CASE = re.compile(r"(?<![.:;,?«(—–*-]) (?:Sit|Sint|Est|Sunt|Et|Ac|Atque|Vel|Sive|Seu|Quam)\b(?![.'’])")
ENGLISH_TITLE = re.compile(r"\b(?:the|of|and)\b", re.I)


def title_form(title: str, latin: bool = False) -> str:
    """What is wrong with a title's form, or ''. Capitals follow the handbook, not the print
    (« DE FIDE » is « De fide »); a title carries no bold, note, link, unread mark or
    placeholder; single spaces, none before a stop."""
    words = [w for w in re.findall(r"[^\W\d_]{2,}", title) if not re.fullmatch(r"[IVXLCDM]+", w)]
    if sum(w.isupper() for w in words) * 2 > len(words) and any(len(w) >= 4 and w.isupper() for w in words):
        return "is set in capitals: write it as the handbook capitalizes (« De fide », not « DE FIDE »)"
    if m := TITLE_MARKUP.search(title):
        return f"carries {m.group(0)!r}: a title holds the words alone (italics as *…* only)"
    if title.count("*") % 2:
        return "has an unpaired '*'"
    if "\n" in title:
        return "runs over two lines"
    if title != title.strip() or "  " in title or re.search(r"\s[,.;:!?]", title):
        return "has a stray space"
    if latin and not ENGLISH_TITLE.search(title) and (m := LATIN_TITLE_CASE.search(title)):
        return (f"capitalizes{m.group(0)!s}: a Latin title takes a capital on its first word and on "
                "names only (handbook), « Quotuplex sit malum »")
    return ""


def gate_title_form(manifest) -> list[str]:
    """Titles in capitals, with markup or placeholders, or loose spaces (the live library on
    2026-11-22: 1,534 titles in capitals in 17 works, « **AN ET QUOMODO …** », « Utrum*
    **DONO INTELLECTUS** *respondeat », « Section frag_1 »). Every title the batch writes,
    every language, and a new work's title."""
    out = []
    for _, key, s in new_titles(manifest):
        for lang, title in [("", s.get("title"))] + list((s.get("title_translations") or {}).items()):
            if title and (why := title_form(str(title), latin=lang in ("", "la"))):
                out.append(f"{key}{f' [{lang}]' if lang else ''}: the title «{str(title)[:80]}» {why}")
    for w in manifest.get("works") or []:
        for title in [w.get("title")] if w.get("import_mode", "create") == "create" else [
                (op.get("set") or {}).get("title") for op in w.get("operations") or [] if op.get("op") == "update_work"]:
            if title and (why := title_form(str(title), latin=True)):
                out.append(f"{w.get('slug')}: the work title «{title[:80]}» {why}")
    return out


def _surname(name: str) -> str:
    words = [t for t in re.findall(r"[^\W\d_]+", name or "") if len(t) >= 4
             and _plain(t) not in {"saint", "sanctus", "sancti", "beatus", "blessed", "pater", "frater"}]
    return _plain(words[-1]) if words else ""


def gate_work_title(manifest) -> list[str]:
    """A new work's title is the work's own: the reader shows the author beside it, so
    « Theodor Meyer, Ius naturae generale » prints the name twice (Meyer 2026-11-22, live).
    A printed title that itself names the author (« Declaración y réplica del padre Báñez »)
    is waived with the title page's wording."""
    names = {a.get("author_key"): a.get("name") for a in manifest.get("authors") or []}
    out = []
    for w in manifest.get("works") or []:
        if w.get("import_mode", "create") != "create":
            continue
        key = w.get("author_key") or w.get("author_slug") or ""
        surnames = {s for s in (_surname(names.get(key) or ""), _surname(key.replace("-", " "))) if s}
        for field in ("title",):  # original_title is the title page's, which may name him
            title = str(w.get(field) or "")
            words = {_plain(t) for t in re.findall(r"[^\W\d_]+", title)}
            hit = [n for n in surnames for t in words if t.startswith(n[:max(4, len(n) - 2)])]
            if hit:
                out.append(f"{w.get('slug')}: the work {field} «{title}» holds the author's name ({hit[0]}); the "
                           "reader shows the author beside every title, so the name reads twice. Title the work "
                           "as the print titles it, without the author, in work.json's manifest work")
    return out


def gate_guillemets(manifest, *, store: cache.Store | None = None) -> list[str]:
    """Every « closes. A print that opens each line of a quotation with « leaves
    marks the diplomatic contract drops (§5); one kept reads as a quote that
    never closes, and breaks the English conversion (Billot 1906, 19 sites)."""
    from exscriptor.house import english_quotes
    out = []
    live: set[str] = set()
    for w in manifest.get("works") or []:
        for s in w.get("sections") or []:
            skey = s.get("section_key")
            for t in s.get("texts") or []:
                content = t.get("content") or ""
                lang = t.get("language")
                if "«" not in content and "»" not in content:
                    continue
                if store is not None and store.enabled:
                    ck = f"{skey}:{lang}:{cache.hash_str(content)}"
                    live.add(ck)
                    hit = store.get("guillemets", ck)
                    if hit is not None:
                        out.extend(hit)
                        continue
                    res: list[str] = []
                    try:
                        english_quotes(content)
                    except ValueError as e:
                        res.append(f"{skey} [{lang}]: {str(e).split(':')[0]}: drop "
                                   "line-start repetition marks in the page files (diplomatic §5), close a lost mark, "
                                   "or waive a print-omitted closer in preflight-waivers.json with scan evidence")
                    store.set("guillemets", ck, res)
                    out.extend(res)
                else:
                    try:
                        english_quotes(content)
                    except ValueError as e:
                        out.append(f"{skey} [{lang}]: {str(e).split(':')[0]}: drop "
                                   "line-start repetition marks in the page files (diplomatic §5), close a lost mark, "
                                   "or waive a print-omitted closer in preflight-waivers.json with scan evidence")
    if store is not None and store.enabled:
        store.prune("guillemets", live)
    return out


def _plain_title(text: str) -> str:
    """A heading compared across bold/italic marks, case and punctuation."""
    return re.sub(r"[\W_]+", " ", text.replace("*", "")).strip().casefold()


STRUCTURE_LABEL = re.compile(r"\b(?:[A-Z]{0,3}SECTIO|DISP[UV]TATIO|QU?AESTIO|ARTICULUS|CAPUT|LIBER|LECTIO|"
                             r"TRACTATUS|LIBELLUS|PARS)\s+[IVXLCDM]+\b\.?", re.I)
HEADING_BLOCK = re.compile(r"\*\*[^*\n]+\*\*")


def gate_structure(manifest) -> list[str]:
    """The printed hierarchy is in the sections, not in their text (Hurtado 1624, pilot 3):
    no section is an empty shell, no heading stands as a line of text, no title holds two
    headings, and no two siblings carry the same label (Summulae and Logica each have a
    Disputatio I: they need their book as parent)."""
    out = []
    for w in manifest.get("works") or []:
        secs = w.get("sections") or []
        parents = {s.get("parent_key") for s in secs}
        labels: dict[tuple, str] = {}
        sequences: dict[tuple, str] = {}
        for s in secs:
            key = s.get("section_key") or s.get("slug") or ""
            # The server refuses siblings that share a sequence (pilot 3: Logica's sectiones all 1).
            if s.get("sequence") is not None:
                k = (s.get("parent_key"), s["sequence"])
                if k in sequences:
                    out.append(f"{key}: same sequence {s['sequence']} as its sibling {sequences[k]}: "
                               "number siblings in print order in structure.json, or leave sequence out")
                else:
                    sequences[k] = key
            texts = [t for t in s.get("texts") or [] if (t.get("content") or "").strip()]
            title_text = str(s.get("title") or "").strip()
            section_type = str(s.get("section_type") or "").lower()
            toc = section_type in {"toc", "contents", "table_of_contents"} or bool(
                re.fullmatch(r"(?:table of contents|contents|tabula (?:contentorum|materiarum)|index capitulorum)", title_text, re.I))
            is_index = section_type == "index" or bool(re.match(r"^index\b", title_text, re.I))
            locator_list = False
            if is_index:
                for t in texts:
                    blocks = [b.strip() for b in alignment.blocks(t["content"]) if b.strip()]
                    locators = sum(bool(re.search(r"\b\d{1,4}[.\s*]*$", b)) for b in blocks)
                    all_text = t["content"]
                    numbers = len(re.findall(r"\b\d{1,4}\b", all_text))
                    words = len(re.findall(r"[^\W\d_]+", all_text, re.UNICODE))
                    if ((len(blocks) >= 10 and locators * 2 >= len(blocks))
                            or (re.search(r"\b(?:sententiarum|rerum|materiarum|locorum|verborum|"
                                          r"nominum|copiosissimus)\b", title_text, re.I)
                                and numbers >= 10 and numbers * 100 >= words * 7)):
                        locator_list = True
                        break
            if toc or locator_list:
                out.append(f"{key}: printed navigation list in the reader body: exclude the contents or "
                           "page-locator index from the section tree and rebuild; retain substantive text")
            if not texts and key not in parents and w.get("import_mode") != "update_metadata":
                out.append(f"{key}: no text and no subsections: drop the section, or give it what the print has under it")
            for t in texts:
                for i, block in enumerate(alignment.blocks(t["content"])):
                    b = block.strip()
                    if HEADING_BLOCK.fullmatch(b) and STRUCTURE_LABEL.match(b.strip("*")):
                        out.append(f"{key} [{t.get('language')}] block {i + 1} is a heading, not text: "
                                   f"{b[:70]!r}. Make it a section (structure.json) and rebuild")
            title = str(s.get("title") or "")
            found = STRUCTURE_LABEL.findall(title)
            if len(found) > 1:
                out.append(f"{key}: one title holds two headings {found}: the second is a section of its own")
            if found and title.lstrip().upper().startswith(found[0].upper()):
                label = re.sub(r"\W+", " ", found[0]).strip().upper()
                k = (s.get("parent_key"), label)
                if k in labels:
                    out.append(f"{key}: sibling of {labels[k]} with the same label {found[0]!r}: the print groups "
                               "them under different parents (a book, a part): give each its printed parent")
                else:
                    labels[k] = key
    return out


LONG_S_MIN, LONG_S_SHARE = 30, 0.1
MEDIAL_S = re.compile(r"(?<=[a-zæœ])s(?=[a-zæœ])")


BLIND_READ = re.compile(r"blind read:\s*(\S+)", re.I)


def blind_read_is(form: str, reason: str) -> bool:
    """A misreadings waiver holds only when it quotes a blind read (a reader
    shown the line crop, never told either form) that gives the form itself.
    A reader told the form confirms it (Hurtado, p3-007)."""
    m = BLIND_READ.search(reason)
    return bool(m) and reads_as(m.group(1), form)


def site_reading_files(work_dir: Path) -> list[Path]:
    """Every run of exscriptor.gemini_sites under tmp/ (it writes jobs.json beside its readings):
    a run kept outside one fixed path was never reconciled (Hurtado p3-018: spiritalis)."""
    return sorted(p for p in (work_dir / "tmp").glob("**/readings.jsonl") if (p.parent / "jobs.json").is_file())


def site_pages(work_dir: Path) -> dict[str, str]:
    """Each page's diplomatic reading and its edition together: the reader gives the print's
    form (primę, authores), the edition may modernize it."""
    out: dict[str, str] = {}
    for d in ("diplomatic", "edition"):
        for p in (work_dir / d).glob("*.md"):
            out[p.stem] = out.get(p.stem, "") + "\n" + p.read_text(encoding="utf-8")
    return out


def _reading_rows(paths) -> list[dict]:
    paths = [paths] if isinstance(paths, Path) else paths
    return [json.loads(l) for p in paths if p.is_file() for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]


@functools.lru_cache(maxsize=65536)
def _plain(s: str) -> str:
    s = "".join(c for c in unicodedata.normalize("NFD", s.lower()) if not unicodedata.combining(c))
    for a, b in (("ſ", "s"), ("æ", "ae"), ("œ", "oe"), ("v", "u"), ("j", "i")):
        s = s.replace(a, b)
    return re.sub(r"[^\w]", "", s)


def _as_noted(s: str) -> str:
    """What a printer's-error note distinguishes: `_plain`, except that Greek accents and breathings
    are letters of the word (the print's βελτιον is not βέλτιον)."""
    if not re.search("[\u0370-\u03ff\u1f00-\u1fff]", s):
        return _plain(s)
    return re.sub(r"[^\w]", "", unicodedata.normalize("NFC", s.lower()))


def reads_as(word: str, form: str) -> bool:
    """Does a blind reading give this edition form? Case, ſ, ligatures, u/v, i/j, hyphens and
    stops fold; an accented or barred vowel may stand for the vowel plus m/n (the nasal stroke)."""
    def expand_que(s):
        return re.sub(r"q[\u0300-\u036f]*[;3ꝫ]", "que", unicodedata.normalize("NFD", s), flags=re.I)
    word, form = expand_que(word), expand_que(form)
    if _matches(word, form):
        return True
    # the print's own spelling, as the edition's spelling map writes it (diffinirem -> definirem)
    hit = house.respell(word, _map_rows())
    # a critical edition in medieval spelling prints ci for ti before a vowel (senciencia -> sentientia, Leonine 45),
    # and e for ae and oe (salse -> salsae). One way only: a print's ti is never the edition's ci, nor its ae the edition's e
    if _matches(re.sub(r"(?<!s)c(?=i[aeiou])", "t", word, flags=re.I), re.sub(r"[ao]e|[æœ]", "e", form, flags=re.I)):
        return True
    # the edition writes the digraph oe as ae in some words (mœret -> maeret)
    return (hit is not None and _matches(hit[0], form)) or _matches(word.replace("œ", "æ").replace("Œ", "Æ"), form)


def not_found(word: str) -> bool:
    """A reader's « NOTFOUND »: the crop missed the site, which is no reading of it."""
    return re.sub(r"[^a-z]", "", word.lower()) == "notfound"


def line_gives(line: str, word: str) -> bool:
    """Does the printed line a reader copied hold the word they gave? A word the line breaks
    (« sese praesen- », or « de- cente » within it) and a reading of two words count too; a
    line without the word is another spot on the page, and its read settles nothing."""
    toks = re.sub(r"(?<=\w)-\s+(?=\w)", "", line).split()
    n = max(len(word.split()), 1)
    if any(reads_as(" ".join(toks[i:i + n]), word) for i in range(len(toks))):
        return True
    w = _plain(word)
    if not toks:
        return False
    head, tail = toks[-1], _plain(toks[0])      # cut off at the line's end, or carried over to its start
    return (head.endswith("-") and len(_plain(head)) >= 3 and w.startswith(_plain(head))) \
        or (len(tail) >= 4 and w.endswith(tail))


@functools.lru_cache(maxsize=1)
def _map_rows():
    return house.read_map(house.default_map())


def _matches(word: str, form: str) -> bool:
    pat = ""
    for ch in unicodedata.normalize("NFD", word):
        if unicodedata.combining(ch):
            pat += "[mn]?"
        elif ch.isalnum():
            pat += re.escape(_plain(ch))
    return re.fullmatch(pat, _plain(form)) is not None


def site_readings(paths) -> dict[str, list[tuple[str, str]]]:
    """The hard-site readers' (reader, word) pairs, by the edition form each site flagged. A row
    without a ``reader`` is attributed to its run file: one run is one reader."""
    out: dict[str, list[tuple[str, str]]] = {}
    for path in [paths] if isinstance(paths, Path) else paths:
        for r in _reading_rows(path):
            line = r.get("printed_line") or ""
            # ``model`` is the API's own answer field: a readings.jsonl typed into tmp/ is no reader
            # (Correctorium, 2026-12-11); any other reader records through `shared record-reads`.
            # ponytail: a typed file can imitate the field; the hash-bound durable record is the route that cannot be typed blind
            if (r.get("found") and r.get("edition") and r.get("word") and r.get("model")
                    and str(r.get("confidence") or "").lower() != "low"
                    and not not_found(r["word"]) and line_gives(line, r["word"])):
                out.setdefault(_plain(r["edition"]), []).append((r.get("reader") or str(path), r["word"]))
    return out


def durable_blind_readings(work_dir: Path, key=lambda row: _plain(row["edition"])) -> dict:
    """Traceable site reads from any reader, with an immutable retained crop.

    Metadata and hashes make a reading auditable; they cannot prove the reader
    actually interpreted the image or that the prompt was unbiased.
    """
    path = work_dir / "qa-reports" / "blind-readings.jsonl"
    out: dict[str, list[str]] = {}
    for row in _reading_rows(path):
        if not all(row.get(k) for k in ("id", "unit", "edition", "word", "reader", "crop")) or row.get("found") is not True:
            continue
        if (str(row.get("confidence") or "").lower() == "low" or not_found(row["word"])
                or not line_gives(row.get("printed_line") or "", row["word"])):
            continue
        if not all(re.fullmatch(r"[0-9a-f]{64}", str(row.get(k, ""))) for k in
                   ("crop_sha256", "page_sha256", "prompt_sha256")):
            continue
        crop = (work_dir / row["crop"]).resolve()
        if not crop.is_relative_to(work_dir.resolve()) or not crop.is_file():
            continue
        if hashlib.sha256(crop.read_bytes()).hexdigest() != row["crop_sha256"]:
            continue
        out.setdefault(key(row), []).append((row["reader"], row["word"]))
    return out


def _site_position(line: str, word: str, page: str) -> tuple[int, str] | None:
    """(index, word) on the page where a line of print puts ``word``: the line's other words
    anchor it, so a word printed twice on the page is checked at its own spot. None when the
    line does not place it on the page once."""
    def toks(t):
        return [_plain(w) for w in re.findall(r"[^\W\d_]+(?:-[^\W\d_]+)?", t)]
    page = re.sub(r"-[ \t]*\n\s*", "", re.sub(r"<!--.*?-->|\^\[[^\]]*\]", " ", page, flags=re.S))
    lt, pt, w = toks(line), toks(page), _plain(word)
    if w not in lt:
        return None
    i = lt.index(w)
    scores = [sum(1 for k, t in enumerate(lt) if k != i and 0 <= j - i + k < len(pt) and pt[j - i + k] == t)
              for j in range(len(pt))]
    best = max(scores, default=0)
    return (scores.index(best), pt[scores.index(best)]) if best >= 2 and scores.count(best) == 1 else None


def _decided(readings: Path) -> set[str]:
    """Sites of a collation chunk settled on the print: a run in tmp/sites-<chunk>/ answers to
    collation/decisions-<chunk>.tsv, whose every line carries what the adjudicator saw. A
    reading overruled there is not overruled silently (tome V of the Leonine: 958 sites, each
    decided, refused because no note in the text named the reading)."""
    tmp = next((d for d in readings.parents if d.parent.name == "tmp" and d.name.startswith("sites-")), None)
    if tmp is None:
        return set()
    f = tmp.parent.parent / "collation" / f"decisions-{tmp.name[len('sites-'):]}.tsv"
    if not f.is_file():
        return set()
    return {parts[0] for parts in (l.split("\t") for l in f.read_text(encoding="utf-8").splitlines())
            if len(parts) >= 3 and parts[2].strip()}


def _raised(readings: Path) -> set[str] | None:
    """The ids a chunk's sites file still raises. A site withdrawn from the chunk — its voice answered
    by a better witness, e.g. Corpus Thomisticum for St Thomas's own text — is not an unreconciled
    reading: nothing was overruled, because nothing is being asked (tome X of the Leonine: 1015 OCR
    sites, 512 withdrawn in Thomas's blocks, and every reading of them reported as unreconciled)."""
    tmp = next((d for d in readings.parents if d.parent.name == "tmp" and d.name.startswith("sites-")), None)
    if tmp is None:
        return None
    f = tmp.parent.parent / "collation" / f"sites-{tmp.name[len('sites-'):]}.jsonl"
    if not f.is_file():
        return None
    return {json.loads(l)["id"] for l in f.read_text(encoding="utf-8").splitlines() if l.strip()}


def unreconciled_sites(paths, texts: list[str], pages: dict[str, str] | None = None,
                       diplomatic: dict[str, str] | None = None) -> list[str]:
    """Every site the reader read lands in the batch: its word in the text, or named in the
    editor's note that corrects it. Otherwise the reading was overruled silently (Hurtado
    p3-013: the reader gave ſiſti; the page said conſiſti, then conſiſtit 'from the context')."""
    from exscriptor.expand import QUE_MARK
    paths = [paths] if isinstance(paths, Path) else paths
    keep = []
    for p in paths:
        raised = _raised(p)
        decided = _decided(p)
        keep += [r for r in _reading_rows(p) if r.get("id") not in decided
                 and (raised is None or r.get("id") in raised)]
    if not keep:
        return []
    def words(text):
        return {_plain(t) for t in re.findall(r"[^\W\d_]+(?:-[^\W\d_]+)?", text)}
    need_units = {r.get("unit") for r in keep if r.get("unit")}
    page_tokens = {u: words(pages[u]) for u in need_units if pages and u in pages}
    tokens = words(" ".join(texts)) if any(r.get("unit") not in page_tokens for r in keep) else set()
    out = []
    for r in keep:
        word = QUE_MARK.sub("que", r.get("word") or "")
        if not r.get("found") or not word:
            continue
        if re.search(r"[\x00-\x08\x0b-\x1f\x7f]", word):
            continue  # a corrupt row (NUL padding): a failed read, not a reading; resend with --wide
        # On its own page when the page is known: the word elsewhere in the work proves nothing.
        if not any(reads_as(word, t) for t in page_tokens.get(r.get("unit"), tokens)):
            out.append(f"site {r.get('id')} ({r.get('unit')}): the site reader read {r['word']!r} where the page had "
                       f"{r.get('edition')!r}; the batch has neither that word nor a note naming it. Print it, or "
                       "correct a printer's error with a note saying the print reads it")
            continue
        # At its own spot (Hurtado p3-022: ſecũda and ſecunda, both on p. 35, each put on
        # the other's line). A note on the page naming the reading answers it.
        dip = (diplomatic or {}).get(r.get("unit"))
        hit = dip and r.get("printed_line") and _site_position(r["printed_line"], r["word"], dip)
        # The reader's line and the site's own words fall on one spot; otherwise the reader
        # read a look-alike line, and its word settles nothing (Hurtado p3-021, p. 35).
        site = dip and hit and r.get("context") and _site_position(
            r["context"].replace("[…]", f" {r.get('edition') or ''} "), r.get("edition") or "", dip)
        if site and abs(site[0] - hit[0]) > 1:
            out.append(f"site {r.get('id')} ({r.get('unit')}): the reader's line {r['printed_line']!r} is another "
                       "place on the page than the site: it read a look-alike line. Resend it with its page: "
                       f"python3 -m exscriptor.gemini_sites ... --wide {r.get('id')}")
            continue
        at = hit and hit[1]
        if at and at != _plain(r["word"]) and _plain(r["word"]) not in _plain(
                " ".join(re.findall(r"\^\[[^\]]*\]", (pages or {}).get(r.get("unit"), "")))):
            out.append(f"site {r.get('id')} ({r.get('unit')}): the site reader read {r['word']!r} in the line "
                       f"{r['printed_line']!r}; the diplomatic page has {at!r} there. The word is printed elsewhere "
                       "on the page: put it on the reader's line, or name it in a note")
    return out


def unread_sites(run_files, ledger_rows: list[dict]) -> list[str]:
    """Every site sent to the reader has a reading. A site whose reading was not found, or
    whose row was deleted, was settled on nothing (Hurtado p3-019: three verdicts on no
    reading). Re-run gemini_sites, which resends it; or take the unsettled route, an
    escalated ledger row on that page naming the form."""
    escalated = {}
    for r in ledger_rows:
        if r.get("escalate") is True:
            escalated.setdefault(r.get("unit"), []).append(_plain(f"{r.get('quoted', '')} {r.get('proposed', '')}"))
    out = []
    for path in run_files:
        jobs = json.loads((path.parent / "jobs.json").read_text(encoding="utf-8"))
        rows = {r.get("id"): r for r in _reading_rows(path)}
        decided = _decided(path)
        raised = _raised(path)
        for job in jobs:
            for sid in job.get("ids", []) if job.get("harvested") else []:
                sid = sid.split("#")[0]  # a resend of the site (s0029#page) reads into the site's own row
                if sid in decided:  # settled on the print by an adjudicator, its evidence on record
                    continue
                if raised is not None and sid not in raised:  # withdrawn from the chunk: nothing is asked
                    continue
                r = rows.get(sid) or {}
                if r.get("found") and r.get("word"):
                    continue
                form = _plain(r.get("edition") or "")
                if form and any(form in e for e in escalated.get(r.get("unit"), [])):
                    continue
                where = r.get("unit") or "its row deleted"
                out.append(f"site {sid} ({path.parent.parent.name}/{path.parent.name}, {where}): sent to the site "
                           "reader, no reading. "
                           "Re-run gemini_sites (it resends sites without a reading), or take the unsettled route")
    return out


CORPUS_COUNT = re.compile(r"\(\d[\d,]* in the corpus\)")


# The ratchet (live_before) measures a pre-existing finding against the live text itself.
PREEXISTING = re.compile(r"pre-?existing|already (?:in|live)|unchanged live", re.I)


def waiver_key(gate: str, finding: str) -> str:
    """A finding as a waiver matches it: without the numbers the tool regenerates. A corpus count
    moves with every lexicon or text change, so a waiver written against « (12905 in the corpus) »
    stopped applying at the next build (Leonine tome II: an afternoon of waivers invalidating each
    other, schola-thomistica #649); a seam's block number shifts with any change above it. Unicode is
    compared in NFC: a waiver typed with the tonos (έ, U+03AD) matches a finding quoting the oxia (έ,
    U+1F73) that First1K's Greek prints (Prior Analytics I 31, 2026-12-19)."""
    finding = unicodedata.normalize("NFC", CORPUS_COUNT.sub("(N in the corpus)", finding))
    return seams.waiver_key(finding) if gate == "seams" else finding


def adjudicated_forms(work_dir: Path) -> frozenset[str]:
    """Forms a stronger reader settled on the print and the page (``qa-reports/adjudications.jsonl``,
    one row per site: ``form_flagged``, ``print_reading``, ``page_file_correct`` true, ``adjudicator``,
    ``evidence``). The AGENTS.md rule: a doubtful site gets one non-blind adjudication on the crop and
    the page. It answers weak blind readers that disagree; it never answers a print reading that is
    not the flagged form (the diobus case)."""
    path = work_dir / "qa-reports" / "adjudications.jsonl"
    out = set()
    for row in _reading_rows(path):
        form = str(row.get("form_flagged") or "")
        if (form and row.get("page_file_correct") is True and str(row.get("adjudicator") or "").strip()
                and len(str(row.get("evidence") or "").split()) >= 8 and reads_as(str(row.get("print_reading") or ""), form)
                and str(row.get("verdict") or "").startswith("print has")):
            out.add(_plain(form))
    return frozenset(out)


def misreading_waived(form: str, reason: str, readings: dict[str, list[tuple[str, str]]],
                      adjudicated: frozenset[str] = frozenset()) -> bool:
    """Require the claimed form, two distinct readers whose recorded reads give it, and no
    recorded read of the site that gives anything else; or an adjudication on the print
    (``adjudicated_forms``) that gives the form, which outweighs the blind reads.

    A reason alone is not evidence of a scan read (Soto p4-018). One weak reader on a specked
    italic crop reads the page's own error back: Scotus Academicus X pg-447, ``diobus`` waived
    on one blind read where the print has *duobus* (pc-2026-11-08-4).
    """
    # ponytail: readers are told apart by name; two subagents of one weak model still count as two.
    if _plain(form) in adjudicated:
        return blind_read_is(form, reason)
    reads = readings.get(_plain(form)) or []
    agree = {reader for reader, w in reads if reads_as(w, form)}
    return blind_read_is(form, reason) and len(agree) >= 2 and all(reads_as(w, form) for _, w in reads)


CATCHWORD_NOTE = re.compile(r"catchword:\s*([^;\n]+?)\s*(?:;|-->)")


def _fold_word(w: str) -> str:
    return re.sub(r"[^\w]", "", w.lower().replace("ſ", "s")).replace("_", "")


def gate_catchword(work_dir: Path, *, store: cache.Store | None = None) -> list[str]:
    """A page's catchword (the next page's first word, printed alone at the foot) is not text.
    A reader that records it in the notes and also leaves it as the page's last word doubles
    the word at the seam: « actum, actum », or « ProProbatur » from « Pro- » + « Probatur »
    (Billuart 1754 t4/t5: 12 pages)."""
    try:
        work = json.loads((work_dir / "work.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    d = work_dir / ((work.get("page_files") or {}).get("dir") or "diplomatic")
    pages = sorted(d.glob("pg-*.md"))
    if not pages:
        return []
    raws = [(p, p.read_text(encoding="utf-8")) for p in pages]
    shas = [cache.hash_str(s) for _, s in raws] if (store is not None and store.enabled) else []
    out = []
    live: set[str] = set()
    for idx in range(len(raws) - 1):
        p, s = raws[idx]
        q, qs = raws[idx + 1]
        if store is not None and store.enabled:
            ck = f"{p.stem}:{q.stem}:{shas[idx]}:{shas[idx + 1]}"
            live.add(ck)
            hit = store.get("catchword", ck)
            if hit is not None:
                out.extend(hit)
                continue
        res: list[str] = []
        m = CATCHWORD_NOTE.search(s)
        # pages that follow each other, whatever their catchword note says (or does not say)
        if int(q.stem.split("-")[-1]) == int(p.stem.split("-")[-1]) + 1 and (double := page_gate.seam_double(s, qs)):
            res.append(f"{p.stem}: {double}")
        elif m and m.group(1).strip().lower() != "none":
            catch = _fold_word(m.group(1))
            body = re.sub(r"<!--.*?-->", "", s, flags=re.S).split()
            nxt = re.sub(r"<!--.*?-->", "", qs, flags=re.S).split()
            if catch and body and nxt:
                last, first = _fold_word(body[-1]), _fold_word(nxt[0])
                if last == catch and first.startswith(catch) and (body[-1].rstrip("*").endswith("-") or first == catch):
                    res.append(f"{p.stem}: ends with its own catchword {body[-1]!r}, and {q.stem} begins {nxt[0]!r}: "
                               "the catchword is printed at the foot, not text. Drop it from the page's last line")
        if store is not None and store.enabled:
            store.set("catchword", ck, res)
        out.extend(res)
    if store is not None and store.enabled:
        store.prune("catchword", live)
    return out


def gate_long_s(work_dir: Path, *, store: cache.Store | None = None) -> list[str]:
    """An old print's page keeps its long s (diplomatic contract). A page where ſ is under a
    tenth of the medial s, in a work that has ſ, was not read against the print: its draft's
    normalized s went through (Hurtado 1624 pp. 75-105, pilot 3; Alvarez pp. 24, 57, 60, 61)."""
    try:
        work = json.loads((work_dir / "work.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    pf = work.get("page_files") or {}
    if pf.get("print") != "old":
        return []
    span = work.get("pages") or {}
    first, last = span.get("first", 0), span.get("last", 10 ** 6)
    counts = {}
    live: set[str] = set()
    for f in sorted((work_dir / (pf.get("dir") or "diplomatic")).glob("pg-*.md")):
        m = re.match(r"pg-(\d+)", f.stem)
        if not m or not first <= int(m.group(1)) <= last:
            continue
        raw = f.read_text(encoding="utf-8")
        if store is not None and store.enabled:
            ck = f"{f.stem}:{cache.hash_str(raw)}"
            live.add(ck)
            hit = store.get("long_s_counts", ck)
            if hit is not None:
                counts[f.stem] = (hit[0], hit[1])
                continue
        text = re.sub(r"<!--.*?-->", "", raw, flags=re.S)
        pair = (text.count("ſ"), len(MEDIAL_S.findall(text)))
        counts[f.stem] = pair
        if store is not None and store.enabled:
            store.set("long_s_counts", ck, list(pair))
    if store is not None and store.enabled:
        store.prune("long_s_counts", live)
    if not any(ls for ls, _ in counts.values()):
        return []  # the print has no long s
    return [f"{page}: {ls} long s against {ms} medial s: the print sets ſ, so this reading was not made "
            "against the scan. Read the page again against its image (the draft's s is not evidence)"
            for page, (ls, ms) in counts.items() if ms >= LONG_S_MIN and ls / (ls + ms) < LONG_S_SHARE]


def contextual_misreading_waived(finding: str, waiver: dict, manifest: dict, *,
                                 _la_texts: list[str] | None = None,
                                 _la_blob: str | None = None) -> bool:
    """Accept an explained decision anchored to one exact Latin passage, not a generic waiver."""
    if ": once in the batch, one letter from " not in finding:
        return False
    form = finding.split(":", 1)[0]
    context = waiver.get("context") or ""
    reason = str(waiver.get("reason") or "").strip()
    if len(reason) < 40 or len(context) < 15 or form.lower() not in context.lower():
        return False
    if _la_blob is not None and "\x00" not in context:
        pos = _la_blob.find(context)
        return pos >= 0 and _la_blob.find(context, pos + 1) == -1
    texts = _la_texts if _la_texts is not None else [t for label, t in manifest_units(manifest, "la") if label.startswith("text:")]
    return sum(t.count(context) for t in texts) == 1


def contextual_waiver_allowed(gate: str, finding: str) -> bool:
    if gate in ("spot-check", "spot-check-translation"):
        return False  # an accuracy check is passed or a site settled on the image, never asserted away
    if gate == "long-s-swap":
        return False  # a genuine form is kept by a ledger row on its page, never by a waiver
    return not (gate == "long-s" and finding.startswith(("decisions.tsv: wildcard ", "decisions.tsv: scan method ", "old-print long-s screen needs ", "unresolved long-s ")))


def gate_long_s_decisions(work_dir: Path, lex: dict | None, *, store: cache.Store | None = None) -> list[str]:
    """A contextual f/long-s ambiguity cannot be closed for a whole work."""
    from exscriptor.expand import long_s_report, read_decisions
    try:
        work = json.loads((work_dir / "work.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if (work.get("page_files") or {}).get("print") != "old":
        return []
    if lex is None:
        return ["old-print long-s screen needs --lexicon with the work excluded"]
    out = []
    decisions = read_decisions(work_dir / "decisions.tsv")
    pf = work.get("page_files") or {}
    span = work.get("pages") or {}
    pages = []
    for page in sorted((work_dir / (pf.get("dir") or "diplomatic")).glob("pg-*.md")):
        m = re.match(r"pg-(\d+)", page.stem)
        if m and span.get("first", 0) <= int(m.group(1)) <= span.get("last", 10 ** 6):
            pages.append(page)
    for word, count, alternate, _, kind in long_s_report(
            [p.read_text(encoding="utf-8") for p in pages], lex, [p.stem for p in pages], decisions, store=store):
        out.append(f"unresolved long-s {word!r}: {count} occurrence(s), possible {alternate!r} ({kind}); "
                   "inspect each occurrence on the scan and record page-specific decisions")
    for row in decisions:
        token = row.token.lower().replace("ſ", "s")
        if len(token) < 2:
            continue
        broad = row.page == "*"
        if not broad and row.occurrence == "*" and re.fullmatch(r"pg-\d+", row.page):
            page = work_dir / ((work.get("page_files") or {}).get("dir") or "diplomatic") / (row.page + ".md")
            if page.exists():
                text = re.sub(r"<!--.*?-->", "", page.read_text(encoding="utf-8"), flags=re.S)
                broad = len(re.findall(r"(?<!\w)" + re.escape(row.token) + r"(?!\w)", text)) > 1
        for i, char in enumerate(token):
            alt = token[:i] + "s" + token[i + 1:]
            if char == "f" and lex.get(alt, 0):
                if broad:
                    out.append(f"decisions.tsv: wildcard {row.token!r} suppresses context-sensitive "
                               f"{token!r}/{alt!r} readings across multiple occurrences; review them "
                               "and record decisions by page and occurrence with scan evidence")
                elif row.method != "scan":
                    out.append(f"decisions.tsv: scan method required for {row.page} {row.token!r} "
                               f"occurrence {row.occurrence}: {token!r}/{alt!r} requires scan evidence")
                break
    return out


def gate_long_s_witness(work_dir: Path, lex: dict | None) -> list[str]:
    """Find unknown diplomatic f-words contradicted by a same-page OCR long-s witness.

    OCR is only a witness: each flagged occurrence needs a scan decision. Exact
    per-page matching avoids treating an unrelated page's word as evidence.
    """
    try:
        work = json.loads((work_dir / "work.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    pf, wit = work.get("page_files") or {}, work.get("witness")
    if pf.get("print") != "old" or not wit:
        return []
    if lex is None:
        return ["long-s witness screen needs --lexicon for this old-print work"]
    data = json.loads((work_dir / wit["path"]).read_text(encoding="utf-8"))
    span = work.get("pages") or {}
    out = []
    for page in sorted((work_dir / (pf.get("dir") or "diplomatic")).glob("pg-*.md")):
        m = re.match(r"pg-(\d+)", page.stem)
        if not m or not span.get("first", 0) <= int(m.group(1)) <= span.get("last", 10 ** 6):
            continue
        n = int(m.group(1))
        witness = data.get(wit.get("key", "pg-{page03}.jpg").format(page=n, page03=f"{n:03d}"), "")
        if not isinstance(witness, str):
            continue
        raw = page.read_text(encoding="utf-8")
        text = re.sub(r"<!--.*?-->", "", raw, flags=re.S).lower()
        words = set(re.findall(r"[^\W\d_]+", witness.lower(), re.UNICODE))
        for word in sorted(set(re.findall(r"[^\W\d_]+", text, re.UNICODE))):
            if len(word) < 5 or "f" not in word or lex.get(word.replace("ſ", "s"), 0):
                continue
            for i, char in enumerate(word):
                alternate = word[:i] + "ſ" + word[i + 1:]
                if char == "f" and alternate in words:
                    sha = hashlib.sha256(raw.encode("utf-8")).hexdigest()
                    out.append(f"{page.stem} sha256={sha}: unknown {word!r} conflicts with the "
                               f"same-page OCR reading {alternate!r}; inspect every occurrence on the "
                               "scan and correct the diplomatic page, or waive with scan evidence")
    return out


def gate_long_s_swap(work_dir: Path, lex: dict | None, rows: list[dict] = (), *,
                     store: cache.Store | None = None, lex_sha: str = "") -> list[str]:
    """Every f/ſ word that is no word, in EITHER direction, whose f<->ſ swap is one (``exscriptor.longs``).

    ``lex`` is the screen's vocabulary, the forms ``lexicon.SCREEN_SPREAD`` units attest: a misread
    one live work staged (``poftea``) is no word here, as in the misreadings screen.

    The other long-s screens look one way (an f that may be ſ). Soto 1550 shipped `ſiunt`,
    `inſuſionem`, `Reſutatio`, `conſingunt` past all of them (2026-11-06): ſ written for f, which a
    corrector re-deciding every long s of an all-s draft introduces. Such a site is settled by the
    sentence (the swap is the word) or, where the page form is good Latin the lexicon lacks
    (`diſſerebam`), kept with a ledger row: pg, quoted = the token, verdict retained."""
    from exscriptor import longs
    try:
        work = json.loads((work_dir / "work.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    pf = work.get("page_files") or {}
    if pf.get("print") != "old":
        return []
    if lex is None:
        return ["old-print f/long-s swap screen needs --lexicon with the work excluded"]
    kept_by_page: dict[str, set[str]] = defaultdict(set)
    for r in rows:
        if r.get("verdict") in ("retained", "editorial-note"):
            u = r.get("pg") or r.get("unit")
            if u:
                kept_by_page[u].add(unicodedata.normalize("NFC", str(r.get("quoted", ""))))
    folded: Counter | None = None
    span = work.get("pages") or {}
    out = []
    live: set[str] = set()
    use_store = store is not None and store.enabled and bool(lex_sha)
    for page in sorted((work_dir / (pf.get("dir") or "diplomatic")).glob("pg-*.md")):
        m = re.match(r"pg-(\d+)", page.stem)
        if not m or not span.get("first", 0) <= int(m.group(1)) <= span.get("last", 10 ** 6):
            continue
        raw = page.read_text(encoding="utf-8")
        kept_here = kept_by_page.get(page.stem, set())
        if use_store:
            ksha = cache.hash_obj(sorted(kept_here)) if kept_here else "0"
            ck = f"{page.stem}:{lex_sha}:{ksha}:{cache.hash_str(raw)}"
            live.add(ck)
            hit = store.get("long_s_swap", ck)
            if hit is not None:
                out.extend(hit)
                continue
        if folded is None:
            folded = Counter()
            for form, n in lex.items():
                folded[longs.fold(form)] += n
        seen = set()
        res: list[str] = []
        for tok in longs.page_tokens(raw):
            hit_c = longs.classify(tok, folded)
            if not hit_c or hit_c[0] != "oov" or tok in seen or tok in kept_here:
                continue
            seen.add(tok)
            res.append(f"{page.stem}: {tok!r} is no word; {hit_c[1]!r} is ({hit_c[3]} in the corpus): an f/long-s "
                       "misreading in either direction. Fix the page if the sentence wants the swap; keep a "
                       "genuine form with a ledger row (pg, quoted, verdict retained, evidence); only where both "
                       "readings fit does it need the scan")
        if use_store:
            store.set("long_s_swap", ck, res)
        out.extend(res)
    if use_store:
        store.prune("long_s_swap", live)
    return out


def gate_unknown(manifest, vocab, judged: tuple, own: dict, *,
                 store: cache.Store | None = None, lex_sha: str = "", known_sha: str = "",
                 backed=None) -> list[str]:
    """Every Latin word in the batch is vouched for: by the corpus (``SCREEN_SPREAD`` units), by a
    paradigm (the lexicon's ``--known`` list), or by a verdict (the corpus's, or the work's own
    ``lexicon-verdicts.tsv``). A form judged a misread fails wherever it appears.

    The misreadings screen catches a nonword one letter from a frequent word; a nonword with no
    such neighbour passed every gate. Pass 3 of the lexicon audit found 3,974 of them live,
    staged as late as 2026-12-01 (``agrotare``, ``coaretatur``, ``necescessarium``)."""
    accepted, rejected, known = judged
    texts = [t for label, t in manifest_units(manifest, "la") if label.startswith("text:")]
    acc_eff = accepted - set(rejected)
    if store is not None and store.enabled and lex_sha:
        found_set: set[str] = set()
        live: set[str] = set()
        for t in texts:
            ck = f"{lex_sha}:{known_sha}:{cache.hash_str(t)}"
            live.add(ck)
            hit = store.get("unknown_sec", ck)
            if hit is None:
                hit = sorted(lexicon.unknown([t], vocab, acc_eff, known).keys())
                store.set("unknown_sec", ck, hit)
            found_set.update(hit)
        store.prune("unknown_sec", live)
        forms = sorted(found_set)
    else:
        forms = sorted(lexicon.unknown(texts, vocab, acc_eff, known))
    out = []
    for form in forms:
        v = own.get(form)
        if v and v[0] in lexicon.REJECT_VERDICTS:
            out.append(f"{form}: judged {v[0]} in lexicon-verdicts.tsv"
                       + (f" (read {v[1]!r})" if v[1] else "") + ": fix the page")
        elif v and v[0] in lexicon.ACCEPT_VERDICTS:
            why = lexicon.needs_scan(form, v, vocab, rejected)
            if why:
                out.append(f"{form}: judged {v[0]}, but {why}: read the site on the scan and say so "
                           "('scan: …') in the verdict's note, or fix the page")
            # the note alone is the judge's word: 1,573 verdicts once said « scan: » with no read behind them
            elif backed is not None and lexicon.needs_scan(form, (v[0], v[1], ""), vocab, rejected) and not backed(form):
                out.append(f"{form}: judged {v[0]} on a scan note, but no recorded read gives it and the leaf OCR "
                           "does not have it: record a blind read of the site (`exscriptor.shared record-reads`, "
                           "qa-reports/blind-readings.jsonl), or fix the page")
        elif form in rejected:
            out.append(f"{form}: judged a misread in the corpus"
                       + (f" (read {rejected[form]!r})" if rejected[form] else "")
                       + ": fix the page, or record this work's reading in lexicon-verdicts.tsv with 'scan: …' in the note")
        else:
            near = lexicon.confusion(form, vocab)
            out.append(f"{form}: unknown word with no verdict" + (f"; {near!r} is a word (a print confusion?)" if near else "")
                       + ": judge it (`exscriptor.lexicon unknown` lists them) into lexicon-verdicts.tsv")
    return out


# an API host, or the import of a provider's SDK: a script that only names a provider in a comment is not a reader
MODEL_API = re.compile(r"generativelanguage\.googleapis|api\.openai\.com|api\.anthropic\.com|openrouter\.ai|api\.deepinfra|api\.deepseek"
                       r"|^\s*(?:import|from)\s+(?:openai|anthropic|google\.genai|google\.generativeai|google\s+import\s+genai)", re.I | re.M)
WRITES = re.compile(r"write_text|write_bytes|open\([^)\n]*[\"'][wa]")


def misplaced_work_fields(work_dir: Path) -> list[str]:
    """A manifest field written at work.json's top level reaches no manifest: the builder reads
    ``manifest.work``. Knapwell's ``commentary_on`` relation sat there, every gate passed, and the
    work went live related to nothing (2026-12-11)."""
    try:
        cfg = json.loads((work_dir / "work.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [f"work.json has {k!r} at its top level, where no builder reads it: move it into manifest.work.{k} and build again"
            for k in ("relations", "canonical_key", "commented_locus", "canonical_locus") if k in cfg]


def gate_voices(work_dir: Path, pages: dict[str, str]) -> list[str]:
    """A work whose page files hold two voices and that drops one declares what tells them apart, and
    the page files keep to it (``layer_zones.voice_findings``). One dropped zone alone is matter kept
    out of the edition (an errata list), not a second voice: nothing to declare."""
    try:
        cfg = json.loads((work_dir / "work.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    rules = cfg.get("voices")
    if not cfg.get("page_files") or not (rules or cfg.get("drop_layers")):
        return []
    if not rules and len({z for _, z, _ in layer_zones.zoned_lines(pages) if z}) < 2:
        return []
    if not rules or not (rules.get("never") or rules.get("order")):
        return [f"work.json drops a layer ({', '.join(cfg['drop_layers'])}) and declares no voice rules: add "
                "\"voices\": {\"never\": {zone: [regex of words that voice cannot say]}, \"unit\": regex of the "
                "line that opens a unit, \"order\": [zones in the order every unit runs]} (reconnaissance)"]
    return layer_zones.voice_findings(pages, rules)


def gate_scripts(work_dir: Path) -> list[str]:
    """A script in a work dir that work.json does not name is a step the next agent cannot find.

    Billuart IV and V were finished with eleven one-off scripts in their work dirs; tome VI,
    read on the same run, was left unfinished, because nothing said which to run, or when
    (2026-12-04). A work.json work names its scripts: ``structure_builder``, or
    ``"scripts": {"name.py": "what it does and when to run it"}``. A legacy work (no
    work.json) keeps its scripts, frozen."""
    try:
        work = json.loads((work_dir / "work.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    named = {work.get("structure_builder")} | {k for k, v in (work.get("scripts") or {}).items() if str(v).strip()}
    out = [f"{p.name}: a script in the work dir that work.json does not name. A fix the next job also "
           "needs belongs in exscriptor (a command, with a test); a one-off is deleted once its result is "
           "in the page files; a script this work must keep goes under work.json \"scripts\" with what "
           "it does and when to run it"
           for p in sorted(work_dir.glob("*.py")) if p.name not in named]
    # Naming a script is not licence to be the reader: a work-dir read_pages.py with its own prompt
    # replaced gemini_batch_run, so no page gate ever saw a page (Correctorium, 2026-12-10).
    # ponytail: a text match on the source, not an analysis; a call hidden behind a helper module passes.
    for p in sorted(work_dir.glob("*.py")):
        src = p.read_text(encoding="utf-8", errors="replace")
        if MODEL_API.search(src):
            out.append(f"{p.name}: calls a model API from the work dir. Readers and translators run through "
                       "exscriptor (gemini_batch_run, gemini_sites, gemini_batch_translate), whose gates check "
                       "what comes back: use them, and delete the script")
        if any("diplomatic" in ln and WRITES.search(ln) for ln in src.splitlines()):
            out.append(f"{p.name}: writes page files. A page file is written by a reader through page_gate, "
                       "or corrected by hand with a ledger row: delete the script once its result is in the pages")
    return out


OMISSION_RUN = 8


def gate_omission(work_dir: Path, lex: set[str] | None = None) -> list[str]:
    """A page that lost a run of words its OCR witness has. A reader can stop at the foot of the
    first column or skip at a heading (lector ft5 on Hurtado p. 75; the lector-4b card: "it can stop
    at the foot of the first column"), and a corrector who reads its draft against the scan can miss
    it. Runs only where work.json declares ``witness`` ({"path", "key": "pg-{page03}.jpg"}); an old
    print folds the OCR's long s, read as f (Soto 1550)."""
    from exscriptor.omission import _fold, omission_runs
    try:
        work = json.loads((work_dir / "work.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    wit = work.get("witness")
    if not wit:
        return []
    pf = work.get("page_files") or {}
    old = pf.get("print") == "old"
    data = json.loads((work_dir / wit["path"]).read_text(encoding="utf-8"))
    known = {_fold(w, old) for w in lex} if lex else None
    span = work.get("pages") or {}
    first, last = span.get("first", 0), span.get("last", 10 ** 6)
    out = []
    for f in sorted((work_dir / (pf.get("dir") or "diplomatic")).glob("pg-*.md")):
        m = re.match(r"pg-(\d+)", f.stem)
        if not m or not first <= int(m.group(1)) <= last:
            continue
        n = int(m.group(1))
        text = data.get(wit.get("key", "pg-{page03}.jpg").format(page=n, page03=f"{n:03d}"))
        if not text:
            continue
        _, _, runs = omission_runs(f.read_text(encoding="utf-8"), text, min_run=OMISSION_RUN, lexicon=known,
                                   drop_words=set(wit.get("drop_words", ())), old_print=old)
        out += [f"{f.stem}: {len(r)} consecutive words of the OCR witness are not on the page "
                f"({' '.join(r[:10])} …): a skipped passage. Read that place again against the scan and "
                "restore it; if the witness is wrong there (a duplicated line, noise), waive it with what the scan shows"
                for r in runs]
    return out


START_WORDS, START_MIN, START_GAP = 30, 45, 15


def gate_facsimile_start(manifest, ocr: dict[str, str] | None, language: str = "la",
                         pages: Path | None = None, *, store: cache.Store | None = None) -> list[str]:
    """Each section's first filed leaf holds its opening: title and first words.

    The offset audit cannot see a section filed one leaf early or late: every
    offset is then consistent with the wrong leaf. The opening, read against
    the leaf's own OCR, can. A leaf scores the share of the opening's long
    words found, near-spelled, in one stretch of it; an unrelated leaf of the
    same work scores 10-40. Flagged: under ``START_MIN``, or the next leaf
    better by ``START_GAP``. ``ocr`` is ``{filename: text}``, or per column
    (``<leaf>-c1``, ``-c2``…, joined in order); None with facsimile rows
    present and no page files is a finding. A flag is settled on the image: a fix, or a waiver
    saying what the leaf shows. The probe is the ``language`` text (the
    print's), never a translation. With ``pages`` (the work's ``edition/``),
    the leaf's own page file is the evidence where it exists: it holds the
    opening, or the next leaf's does (filed a leaf early: ``facsimile --fix``)."""
    from exscriptor.shared import IMAGE_EXT, _distance, norm
    rows = [r for w in manifest.get("works") or [] for r in w.get("facsimile") or []]
    if not rows:
        return []
    if ocr is None and pages and all((pages / (IMAGE_EXT.sub("", r.get("filename") or "") + ".md")).exists() for r in rows):
        ocr = {}            # the page files are the better witness: no OCR is needed
    if ocr is None:
        return ["facsimile rows but no leaf OCR to check section starts against "
                "(<work>/tmp/facsimile-ocr.json, or --leaf-ocr). Generate it with: "
                "python3 -m exscriptor.shared ocr <work>/pages/*.jpg --engine tesseract "
                "--out <work>/tmp/facsimile-ocr.json (add --columns 2 for two-column prints)"]
    cols: dict[str, list] = defaultdict(list)
    for k, v in ocr.items():
        m = re.match(r"(.*?)(?:-c(\d+))?$", IMAGE_EXT.sub("", k))
        cols[m.group(1)].append((int(m.group(2) or 0), v))
    # Lazy OCR word normalization: only tokenize leaves actually needed by score().
    leaves_cache: dict[str, list[str]] = {}

    def _leaf_words(stem: str) -> list[str]:
        w = leaves_cache.get(stem)
        if w is None:
            cs = cols.get(stem) or []
            if not cs and pages and (page := pages / f"{stem}.md").exists():
                cs = [(0, facsimile.leaf_text(pages.parent, page))]
            w = leaves_cache[stem] = [t for _, v in sorted(cs) for t in map(norm, v.split()) if t]
        return w

    by_path_texts: dict[str, str] = {}
    by_path_titles: dict[str, str] = {}
    slug_counts: dict[str, int] = defaultdict(int)
    slug_texts: dict[str, str] = {}
    slug_titles: dict[str, str] = {}
    for w in manifest.get("works") or []:
        sec_map, _ = facsimile.section_paths(w.get("sections") or [])
        for path, sec in sec_map.items():
            langs = {t.get("language"): t.get("content", "") for t in sec.get("texts") or [] if t.get("language")}
            content = langs.get(language) or next(iter(langs.values()), "")
            title = sec["title"] if isinstance(sec.get("title"), str) else ""
            by_path_texts[path] = content
            by_path_titles[path] = title
            leaf = path.split("/")[-1]
            slug_counts[leaf] += 1
            slug_texts[leaf] = content
            slug_titles[leaf] = title

    def near(a: str, b: str) -> bool:
        return a == b or (abs(len(a) - len(b)) <= 1 and a[0] == b[0]
                          and _distance(a, b) <= (1 if len(a) < 9 else 2))

    def score(probe: list[str], leaf: str | None) -> float:
        words = _leaf_words(IMAGE_EXT.sub("", leaf or ""))
        hits = [[i for i, w in enumerate(words) if near(p, w)] for p in probe]
        span, best = len(probe) * 3, 0
        for s in sorted({i for h in hits for i in h}):
            best = max(best, sum(any(s <= i < s + span for i in h) for h in hits))
        return 100.0 * best / max(len(probe), 1)

    by: dict[str, list] = defaultdict(list)
    for r in rows:
        by[r.get("section_path")].append(r)
    page_cache: dict[Path, tuple[str, str]] = {}

    def _read_page(p: Path | None) -> tuple[str | None, str]:
        if p is None or not p.exists():
            return None, "none"
        hit = page_cache.get(p)
        if hit is None:
            txt = facsimile.leaf_text(p.parent.parent, p)
            hit = page_cache[p] = (txt, cache.hash_str(txt))
        return hit

    out = []
    live: set[str] = set()
    for path, rs in by.items():
        path_str = str(path or "")
        leaf = path_str.split("/")[-1]
        if path_str in by_path_texts:
            content, title = by_path_texts[path_str], by_path_titles.get(path_str, "")
        elif slug_counts.get(leaf) == 1:
            content, title = slug_texts[leaf], slug_titles.get(leaf, "")
        else:
            continue
        if not content:
            continue  # a section whose text is not in this batch
        rs.sort(key=lambda r: r.get("sequence") or 0)
        first = rs[0]["filename"]
        nxt = next((r["filename"] for r in rs[1:] if r["filename"] != first), None)
        p_first = pages / (IMAGE_EXT.sub("", first) + ".md") if pages and first else None
        p_nxt = pages / (IMAGE_EXT.sub("", nxt) + ".md") if pages and nxt else None
        t_first, sha_first = _read_page(p_first)
        t_nxt, sha_nxt = _read_page(p_nxt)
        ck = ""
        if store is not None and store.enabled:
            f_stem = IMAGE_EXT.sub("", first or "")
            n_stem = IMAGE_EXT.sub("", nxt or "")
            ck = cache.hash_obj([
                path_str, title, cache.hash_str(content), first, nxt,
                sha_first, sha_nxt,
                cache.hash_obj(sorted(cols.get(f_stem, ()))),
                cache.hash_obj(sorted(cols.get(n_stem, ()))),
            ])
            live.add(ck)
            hit = store.get("facsimile_start", ck)
            if hit is not None:
                out.extend(hit)
                continue
        res: list[str] = []
        if t_first is not None:
            if facsimile.opens_on(content, t_first):
                if store is not None and store.enabled:
                    store.set("facsimile_start", ck, res)
                continue
            if t_nxt is not None and facsimile.opens_on(content, t_nxt):
                res.append(f"{path}: filed a leaf early: its opening is on {nxt}, not {first}. "
                           f"Run python3 -m exscriptor.facsimile <manifest> --fix, rebuild the manifest")
                if store is not None and store.enabled:
                    store.set("facsimile_start", ck, res)
                out.extend(res)
                continue
        lines = [title] + [ln for ln in strip_notes(alignment.link_display(content)).splitlines()
                           if not ln.startswith("#")]
        probe = [w for w in (norm(x) for ln in lines for x in ln.split()) if len(w) >= 5][:START_WORDS]
        s0, s1 = score(probe, first), score(probe, nxt)
        if s0 < START_MIN or s1 > s0 + START_GAP:
            better = f", {nxt} {s1:.0f}" if nxt else ""
            res.append(f"{path}: opening not found on its first leaf {first} ({s0:.0f}{better})")
        if store is not None and store.enabled:
            store.set("facsimile_start", ck, res)
        out.extend(res)
    if store is not None and store.enabled:
        store.prune("facsimile_start", live)
    return out


def _titles(node):
    if isinstance(node, dict):
        for k, v in node.items():
            if k in ("title", "title_translations") and isinstance(v, str):
                yield v
            elif k != "texts":
                yield from _titles(v)
    elif isinstance(node, list):
        for v in node:
            yield from _titles(v)


def gate_ledger(manifest, paths: list[Path], pages: dict[str, str] | None = None) -> list[str]:
    """Every ledger decision visible in the batch. A ``page_metadata`` row (a
    page comment: joins-next, catchword, running head) is proven in ``pages``,
    the work's page files: a manifest carries no page comments."""
    rows = [r for p in paths if p.exists() for r in ledger.load(p)]
    if not rows:
        return []
    out = ledger.validate(rows)
    sections = sections_by_key(manifest)
    layers: dict[str, dict[str, str]] = defaultdict(dict)
    for key, langs in sections.items():
        for lang, content in langs.items():
            layers[f"manifest@{lang}"][key] = content
    works = {w.get("slug") for w in manifest.get("works", []) if isinstance(w, dict)} \
        if isinstance(manifest, dict) else set()
    # A row may name its section by the live slug (« quaestio-12-articulus-3 »)
    # rather than the manifest key (« q12-a3 »): resolve it within its work.
    slugs = section_slugs(manifest)
    rows = [dict(r, unit=slugs.get((r.get("work"), r["unit"]), slugs.get((None, r["unit"]), r["unit"])))
            for r in rows]
    in_scope = [r for r in rows if (not r.get("work") or r["work"] in works) and
                (r["verdict"] == "open" or any(ledger.unit_matches(r["unit"], k) for k in sections))]
    meta = [r for r in in_scope if r.get("proof_target") == "page_metadata"]
    out += ledger.check([r for r in in_scope if r not in meta], dict(layers))
    out += ledger.check(meta, {"pages": pages or {}})
    # Page-unit rows (pg-097) are out of the section scope above but are still this batch's.
    mine = [r for r in rows if not r.get("work") or r["work"] in works]
    out += escalations_without_note(mine, pages or {}, layers)
    # A page-unit row that settles an unread spot (« ⟦...⟧ ») names the reading that replaced it:
    # proven in the page files (tome V: 24 rows whose final was « see diplomatic/pg-NNN.md »).
    spots = [r for r in mine if "⟦" in str(r.get("quoted") or "") and r["verdict"] in ("corrected", "editorial-note")
             and r.get("proof_target", "text") == "text" and ledger.PAGE_KEY.fullmatch(str(r.get("pg") or r["unit"]))]
    out += ledger.check(spots, {"pages": pages or {}}) if pages else []
    return [p for p in out if "unit not found" not in p]


def _around(text: str, final: str):
    """Around each place ``final`` stands as a word: from just before it (a final that is the
    note itself) to 300 characters past it, or to the end of the footnote that holds it."""
    pat = re.escape(final)
    pat = (r"(?<!\w)" if re.match(r"\w", final) else "") + pat + (r"(?!\w)" if re.search(r"\w$", final) else "")
    notes = []  # (start, end) of each ^[...], whatever brackets it holds
    for m in re.finditer(r"\^\[", text):
        depth, j = 1, m.end()
        while j < len(text) and depth:
            depth += {"[": 1, "]": -1}.get(text[j], 0)
            j += 1
        notes.append((m.start(), j))
    # a final that stands only inside a longer word (an enclitic, a word part) is still looked for
    found = list(re.finditer(pat, text))
    quoting = [(i, j) for i, j in notes if re.match(r"\^\[(?:⟦R-NOTE⟧\s*)?(?:\d+\.\s*)?Editor['’]s note", text[i:])]
    if all(any(i < m.start() < j for i, j in quoting) for m in found):  # or no place at all
        found += re.finditer(re.escape(final), text)
    for m in found:
        end = max([m.end() + 300] + [j for i, j in notes if i < m.start() < j])
        yield text[max(0, m.start() - 16):end]


def escalations_without_note(rows, pages: dict[str, str], layers) -> list[str]:
    """An unsettled reading (escalate=true) stands in the text with an editor's note saying
    what the print has (AGENTS.md); without it the best guess reads as the print
    (Hurtado p3-012: consisti made consistit, silently)."""
    out = []
    for r in rows:
        final = r.get("final")
        if not r.get("escalate") or r.get("verdict") == "open" or not final:
            continue
        texts = [t for name, t in pages.items() if ledger.unit_matches(r["unit"], Path(name).stem)]
        texts += [t for layer in layers.values() for k, t in layer.items() if ledger.unit_matches(r["unit"], k)]
        hits = [w for t in texts for w in _around(t, final)]
        # inside a footnote the note is in plain brackets at its end (check_markers: no nesting)
        # a rubric's note travels as ^[⟦R-NOTE⟧ Editor's note: ...] (expand.EDITOR_NOTE)
        if hits and not any(re.search(r"\[(?:⟦R-NOTE⟧\s*)?(?:\d+\.\s*)?Editor['’]s note", h) for h in hits):
            out.append(f"{r.get('id')}: escalated reading {final!r} has no editor's note saying what the "
                       "print has: add ^[Editor's note: the print reads ...; read ...] at the site, or, "
                       "inside a footnote, [Editor's note: ...] at the footnote's end")
    return out


def read_avoid(path: Path) -> list[tuple[str, str]]:
    if not path.exists():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip() and not line.startswith("#"):
            phrase, _, reason = line.partition("\t")
            out.append((phrase.strip(), reason.strip()))
    return out


PRINT_READS = re.compile(r"Editor['’]s note:\s*the print reads\s+([^;\]]+?)\s*;", re.I)
NOTE_READS = re.compile(r"the print reads\s+([^;\]]+?)\s*;\s*read\s+([^\]]+)", re.I)


def _norm_quote_style(text: str) -> str:
    """Normalize quotation mark styles («» / “” / ") so a translated note whose
    guillemets were converted to target-language quotes still matches the Latin note."""
    text = re.sub(r"[«»“”]", '"', text)
    text = re.sub(r"[‹›‘’]", "'", text)
    text = re.sub(r'"\s+', '"', text)
    text = re.sub(r'\s+"', '"', text)
    return " ".join(text.split())


def gate_print_reads(manifest, sources=(), *, store: cache.Store | None = None) -> list[str]:
    """A translation's note on what the print reads quotes the Latin's own note: a copy
    left stale names a reading the print never had (Hurtado p3-014: the English said
    'testimonnio' after the Latin note was corrected to teſtimomnio)."""
    def _extract_pr(text: str) -> list[str]:
        if "print reads" not in text.lower():
            return []
        return PRINT_READS.findall(text)

    def _extract_same(label: str, text: str) -> list[str]:
        if "print reads" not in text.lower():
            return []
        return [f"{label}: its note says the print reads {a!r} and to read {b!r}, the same word: a note "
                "says what the print has where the text differs from it, or there is no note"
                for a, b in NOTE_READS.findall(text) if _as_noted(a) == _as_noted(b) and
                re.sub(r"[\w\s]", "", a.strip()) == re.sub(r"[\w\s]", "", b.strip().removesuffix("."))]

    # The originals are Latin and whatever else the batch transcribes (a Greek work's Greek).
    originals = {"la"} | {w.get("original_language") for w in manifest.get("works") or []} - {None}
    latin = {_norm_quote_style(m) for doc in (manifest, *sources) for code in originals
             for _, t in manifest_units(doc, code) for m in _extract_pr(t)}
    out = []
    langs = {l for _, ls in sections_by_key(manifest).items() for l in ls}
    for lang in langs - originals:
        for label, t in manifest_units(manifest, lang):
            out += [f"{label}: its note says the print reads {m!r}, which no Latin note says: copy the Latin note's reading"
                    for m in _extract_pr(t) if _norm_quote_style(m) not in latin]
    # A note whose reading is the print's form says nothing (Hurtado p3-021: 'the print
    # reads ſecunda; read ſecunda' covered a site the reader never found).
    for lang in langs:
        for label, t in manifest_units(manifest, lang):
            out += _extract_same(label, t)
    return out


def gate_translation_avoid(manifest, avoid: list[tuple[str, str]], *,
                           store: cache.Store | None = None) -> list[str]:
    """Banned renderings (a calibration's calques) in any translation block.

    A translator's brief that bans « no inconvenience » for *nullum
    inconveniens* is prose a reviser can skip; this list is checked."""
    if not avoid:
        return []
    out = []
    avoid_sha = cache.hash_obj(avoid) if (store is not None and store.enabled) else ""
    live: set[str] = set()
    for sec in _sections(manifest):
        skey = sec.get("section_key")
        for t in sec.get("texts") or []:
            if t.get("role") != "translation":
                continue
            content = t["content"]
            lang = t["language"]
            if store is not None and store.enabled:
                ck = f"{skey}:{lang}:{avoid_sha}:{cache.hash_str(content)}"
                live.add(ck)
                hit = store.get("translation_avoid", ck)
                if hit is not None:
                    out.extend(hit)
                    continue
            res: list[str] = []
            for i, block in enumerate(content.split("\n\n")):
                low = block.lower()
                for phrase, reason in avoid:
                    if phrase.lower() in low:
                        res.append(f"{skey} {lang} block {i}: « {phrase} » ({reason})")
            if store is not None and store.enabled:
                store.set("translation_avoid", ck, res)
            out.extend(res)
    if store is not None and store.enabled:
        store.prune("translation_avoid", live)
    return out


def gate_gloss(manifest, source_language: str = "la", *, store: cache.Store | None = None) -> list[str]:
    """Bracketed Latin glosses the house style removes, per translation text.
    ``exscriptor.gloss.trim`` removes them and leaves the English as it is."""
    out = []
    live: set[str] = set()
    for key, t in text_records(manifest):
        lang = t.get("language")
        content = t.get("content")
        if lang in (None, source_language) or not isinstance(content, str):
            continue
        if store is not None and store.enabled:
            ck = f"{key}:{lang}:{cache.hash_str(content)}"
            live.add(ck)
            hit = store.get("gloss", ck)
            if hit is not None:
                out.extend(hit)
                continue
        found = Counter((why, "[" + g.split("[", 1)[1]) for why, g in gloss.needless(content))
        res = [f"{key} {lang}: {n} × {why} gloss {g}" for (why, g), n in sorted(found.items())]
        if store is not None and store.enabled:
            store.set("gloss", ck, res)
        out.extend(res)
    if store is not None and store.enabled:
        store.prune("gloss", live)
    return out


LATIN_FUNCTION_WORDS = frozenset("et est quod ut sed enim autem vel sicut quia ergo etiam igitur quae qui sunt esse eius "
                       "hoc ab ac atque nam tamen quidem dicitur ad cum non ex quam aut sive seu inquit".split())
LEAD_NUMBER = re.compile(r"^\**(\d{1,4})[°º]?\\?\.(?=[\s^*])")
# A translation may name the number it carries: « *Objection 1.* », « Reply to Objection 2 », « Objeción 1 ».
LABELLED_NUMBER = re.compile(r"^\**(?:[^\W\d]+\.?\s+){1,3}(\d{1,4})\b")
PREFIX_LEAK = re.compile(r"^\**(?:LATIN|ENGLISH|SPANISH|TRANSLATION|SOURCE|TARGET|ORIGINAL|TEXT)\**\s*:", re.I)
ENDS_CLAUSE = re.compile(r"[.?!;:»”’)\]]\W*$")
OPEN_END = re.compile(r"[\w,]$")
# A footnote marker after the closing stop (« foreknowledge.¹ », « God.’" 2 ») closes the sentence.
FOOTNOTE_TAIL = re.compile(r"(?<=[.?!;:»”’\")\]])\s*(?:[⁰¹²³⁴-⁹]+|\d{1,3})$")
ITALIC = re.compile(r"\*[^*\n]+\*")
# A number standing alone between two ordinary words: « five 10 ways ». A citation (« book 1 of »,
# « ch. 3 ») is a translator's rendering of an ordinal and is not flagged.
CITE_WORDS = frozenset("book books chapter chapters ch question questions q article articles a art n no nos p pp col "
                       "verse verses v vol lect lecture lectures d dist distinction disp disputation sect section thesis "
                       "cap c lib part tome tom psalm ps prop proposition objection objections reply ad canon can "
                       "session sess letter epist sermon homily hom tract tr fol line l number numbers pages page and "
                       "to or in year years".split())
STRAY_NUMBER = re.compile(r"\b([a-z]+) (\d+)(?= [a-z])")
# A critical apparatus quotes the source's variants in its own language: it is not a block left untranslated.
APPARATUS = re.compile(r"^\W*(?:critical apparatus|apparatus|printed p\.)", re.I)
TRANSLATION_KIND = re.compile(r"(.*?) block \d+: (still in Latin|a leaked prefix|paragraph number|stray numeral|cut off)")


def latin_share(block: str) -> tuple[int, int]:
    w = re.findall(r"[a-z]+", ITALIC.sub(" ", strip_notes(block)).lower())  # an italic Latin term is quoted
    return sum(x in LATIN_FUNCTION_WORDS for x in w), len(w)


def _translation_unit(key: str, lang: str, src: str, tgt: str) -> list[str]:
    out: list[str] = []
    sb, tb = alignment.blocks(src), alignment.blocks(tgt)
    if len(sb) != len(tb):
        return out
    for i, (s, t) in enumerate(zip(sb, tb), 1):
        at = f"{key} [{lang}] block {i}"
        la, n = latin_share(t)
        if n >= 15 and la >= 6 and not APPARATUS.match(t) and la >= 0.15 * n and latin_share(s)[0] >= la:
            out.append(f"{at}: still in Latin ({la} of {n} words are Latin function words): "
                       f"{t[:70]!r}")
        if PREFIX_LEAK.match(t.strip()):
            out.append(f"{at}: a leaked prefix {t.strip()[:30]!r}")
        ls = LEAD_NUMBER.match(s.strip())
        lt = LEAD_NUMBER.match(t.strip()) or (ls and LABELLED_NUMBER.match(t.strip()))
        if (ls and ls[1]) != (lt and lt[1]):
            out.append(f"{at}: paragraph number {lt and lt[1]!r} where the source has {ls and ls[1]!r}")
        have = alignment.numerals(s)
        stray = [x[2] for x in STRAY_NUMBER.finditer(strip_notes(t))
                 if x[1] not in CITE_WORDS and not have.get(int(x[2]))]
        if stray:
            out.append(f"{at}: stray numeral(s) {stray} the source does not have")
        if ENDS_CLAUSE.search(strip_notes(s).strip()) and OPEN_END.search(FOOTNOTE_TAIL.sub("", strip_notes(t).strip())):
            out.append(f"{at}: cut off: ends {strip_notes(t).strip()[-40:]!r} where the source ends a sentence")
    return out


def gate_translation(manifest, source_language: str = "la", *, store: cache.Store | None = None) -> list[str]:
    """Per-pair defects of a translation that need no reader: Latin left untranslated, a leaked
    prompt prefix, a paragraph number that differs from the source's, a numeral the source does
    not have, a block cut off where its source's sentence ends. Pairs are compared only when the
    block counts agree (parity answers when they do not)."""
    out = []
    langs = {t.get("language") for _, t in text_records(manifest)} - {source_language, None}
    # A work's original is not a translation of its Latin (Dionysius: Greek original, Latin version).
    # ponytail: manifest-wide; a batch mixing a Greek-original and a Latin-original work would skip both.
    langs -= {w.get("original_language") for w in manifest.get("works") or []}
    live: set[str] = set()
    for lang in sorted(langs):
        for key, (src, tgt) in alignment.pairs_by_section(manifest, source_language, lang).items():
            if not src:
                continue
            if store is not None and store.enabled:
                ck = f"{key}:{lang}:{cache.hash_str(src)}:{cache.hash_str(tgt)}"
                live.add(ck)
                hit = store.get("translation", ck)
                if hit is not None:
                    out.extend(hit)
                    continue
                res = _translation_unit(key, lang, src, tgt)
                store.set("translation", ck, res)
                out.extend(res)
            else:
                out.extend(_translation_unit(key, lang, src, tgt))
    if store is not None and store.enabled:
        store.prune("translation", live)
    return out


def gate_build(manifest_path: Path, work_dir: Path) -> list[str]:
    """A batch of Latin from a work built on page files stages what ``exscriptor.manifest`` wrote,
    from inputs that have not changed since, out of assembled sections ``assemble`` wrote. A manifest
    patched by hand, or a section assembled by a scratch script, passes every other gate and no
    rebuild reproduces it (Poinsot De anima, 2026-12-05: joinrun.py). Legacy works, translation
    and edit batches are not asked.
    ponytail: compares against the records, not a fresh rebuild; the weekly audit rebuilds."""
    try:
        cfg = json.loads((work_dir / "work.json").read_text(encoding="utf-8"))
        m = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    works = m.get("works") or []
    if not cfg.get("page_files") or all(w.get("import_mode") in ("edit", "append_texts") for w in works) \
            or not any(label.startswith("text:") for label, _ in manifest_units(m, "la")):
        return []
    fix = f"fix the page files (or a build input), never the manifest, and run python3 -m exscriptor.build {work_dir}"
    rec = work_dir / "BUILD.json"
    made = (json.loads(rec.read_text(encoding="utf-8")) if rec.exists() else {}).get(manifest_path.name) or {}
    if made.get("sha256") != hashlib.sha256(manifest_path.read_bytes()).hexdigest():
        return [f"{manifest_path.name} is not one exscriptor.manifest wrote (BUILD.json): {fix}"]
    out = []
    asm = work_dir / "assembled" / "ASSEMBLY.json"
    for key, sec in (json.loads(asm.read_text(encoding="utf-8")).get("sections") or {}).items() if asm.exists() else []:
        f = work_dir / "assembled" / f"{key}.md"
        if f.exists() and hashlib.sha256(f.read_text(encoding="utf-8").strip().encode()).hexdigest() != sec.get("sha256"):
            out.append(f"assembled/{key}.md is not what exscriptor.assemble wrote (ASSEMBLY.json): {fix}")
    if made.get("inputs") != build.inputs_sha(work_dir):
        out.append(f"the page files or build inputs changed since {manifest_path.name} was written: {fix}")
    return out

def gate_revision(manifest_path: Path, raw: bytes, work_dir: Path) -> list[str]:
    """A staged manifest is never revised in place: its batch slug is spent (HTTP 409, Hurtado
    p3-023). The revision is <stem>-v2.json, which build_manifest gives its own slug."""
    staged = work_dir / "staged.jsonl"
    rows = [json.loads(l) for l in staged.read_text(encoding="utf-8").splitlines() if l.strip()] if staged.is_file() else []
    sha = hashlib.sha256(raw).hexdigest()
    return [f"{manifest_path.name} was staged as batch {r.get('batch_id')} and has changed since: build the "
            f"revision as manifests/{re.sub(r'-v[0-9]+$', '', manifest_path.stem)}-v<n+1>.json (its own batch "
            "slug), then preflight it and pass --supersedes-batch-id"
            for r in rows if r.get("manifest") == manifest_path.name and r.get("sha256") != sha]


def _leaf_ocr(path: Path) -> dict[str, str] | None:
    if not path.exists():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    return {k: v if isinstance(v, str) else "\n".join(l[0] for l in v) for k, v in data.items()}


def _work_spot_check_config(work_dir: Path) -> tuple[bool, float]:
    """Read optional ``spot_check`` policy from ``work.json``."""
    cfg_path = work_dir / "work.json"
    if not cfg_path.is_file():
        return False, spotcheck.DEFAULT_MAX_WER
    try:
        sc = json.loads(cfg_path.read_text(encoding="utf-8")).get("spot_check")
    except (OSError, ValueError):
        return False, spotcheck.DEFAULT_MAX_WER
    if isinstance(sc, bool):
        return sc, spotcheck.DEFAULT_MAX_WER
    if isinstance(sc, dict):
        return bool(sc.get("required", False)), float(sc.get("max_wer", spotcheck.DEFAULT_MAX_WER))
    return False, spotcheck.DEFAULT_MAX_WER


# The ratchet. An edit batch answers for the defects it adds, never for those it finds
# (the review page's own rule, screen_batch). Each put_text names the live text it
# replaces (expected_text_id); preflight reads that very version, runs the same text
# gates over it, and a finding the live text already had is pre-existing: reported,
# counted in the live debt, but not the batch's to carry. Without the live text
# (offline, a text since replaced) the whole section answers, as before.
RATCHET = ("residue", "orthography", "breathing", "spelling", "quotes", "seams", "parity", "scripture", "library", "link-targets", "duplicates", "translation")


def live_before(manifest: dict, api: str | None = None) -> dict[tuple[int, str], str]:
    """{(section_id, language): content} of each live text a put_text replaces or a delete_section
    removes, while it is still current, with its reference milestones."""
    import urllib.parse
    from exscriptor import snapshot
    api = api or snapshot.credential("SCHOLA_API_URL", required=False) or snapshot.API
    out = {}
    for w in manifest.get("works") or []:
        ops = [o for o in w.get("operations") or [] if o.get("op") == "put_text" and o.get("expected_text_id")]
        gone = [o for o in w.get("operations") or [] if o.get("op") == "delete_section"]
        ids, current = sorted({o["section_id"] for o in ops + gone}), {}
        for i in range(0, len(ids), snapshot.PER_REQUEST):
            q = urllib.parse.urlencode([("section_ids", x) for x in ids[i:i + snapshot.PER_REQUEST]])
            path = f"/api/works/{urllib.parse.quote(str(w.get('slug')))}/sections/texts?{q}"
            current.update({s["id"]: s.get("texts") or {} for s in snapshot.get(api, path)["sections"]})
        for o in ops:
            t = (current.get(o["section_id"]) or {}).get(o["language"]) or {}
            if t.get("id") == o["expected_text_id"]:
                out[(o["section_id"], o["language"])] = t["content"]
        for o in gone:
            for lang, t in (current.get(o["section_id"]) or {}).items():
                if t.get("id") in (o.get("expected_text_ids") or []):
                    out[(o["section_id"], lang)] = t["content"]
    return out


def live_leaves(slug: str, api: str | None = None) -> set[str]:
    """The file names of a live work's page list (every section's scans)."""
    import urllib.parse
    from exscriptor import snapshot
    api = api or snapshot.credential("SCHOLA_API_URL", required=False) or snapshot.API
    outline = snapshot.get(api, f"/api/works/{urllib.parse.quote(slug)}/outline")
    return {str(r.get("image_path") or "").rsplit("/", 1)[-1]
            for n in snapshot.nodes(outline.get("sections") or [])
            for r in snapshot.get(api, f"/api/sections/{n['id']}/scans") or []}


def refreshed_coverage(manifest: dict, blank: set[str], leaves=live_leaves) -> list[str]:
    """Coverage gaps an edit batch only carries over: its ``set_facsimile`` files exactly the
    live work's leaves (offsets shifted by its text fixes), so a gap there is the live page
    list's (Salmanticenses I: pp. 6, 311, 312, 314 never filed), not the batch's."""
    out = []
    for w in manifest.get("works") or []:
        if w.get("import_mode") != "edit":
            continue
        names = {p.get("filename") for op in w.get("operations") or [] if op.get("op") == "set_facsimile"
                 for p in op.get("pages") or []}
        if names and names == leaves(w.get("slug")):
            out += facsimile.coverage_errors(w, blank=blank)
    return out


def before_manifest(manifest: dict, before: dict[tuple[int, str], str]) -> dict:
    """The manifest as the live texts stand: only the put_texts whose live text was read,
    holding that text (titles and other operations stay out, so none is excused)."""
    m = {k: v for k, v in manifest.items() if k != "works"}
    m["works"] = [{k: v for k, v in w.items() if k != "operations"} | {"operations": [
        o | {"content": before[(o["section_id"], o["language"])]}
        for o in w.get("operations") or []
        if o.get("op") == "put_text" and (o.get("section_id"), o.get("language")) in before]}
        for w in manifest.get("works") or []]
    return m


def _new_sections(node):
    """Each section an add_sections operation creates, at any depth."""
    if isinstance(node, dict):
        if "texts" in node:
            yield node
        for v in node.values():
            yield from _new_sections(v)
    elif isinstance(node, list):
        for v in node:
            yield from _new_sections(v)


def moved_manifest(manifest: dict, before: dict[tuple[int, str], str]) -> dict:
    """The paragraphs the batch moves, word for word, from one live text into another section,
    under the key they arrive at: what a text screen finds in them the library already had.
    A paragraph counts once, and only when it left its old place (a copy excuses nothing)."""
    new = {(o.get("section_id"), o.get("language")): o.get("content") or ""
           for w in manifest.get("works") or [] for o in w.get("operations") or [] if o.get("op") == "put_text"}
    gone = {o.get("section_id") for w in manifest.get("works") or []
            for o in w.get("operations") or [] if o.get("op") == "delete_section"}
    pool: dict[str, Counter] = defaultdict(Counter)
    for (sid, lang), old in before.items():
        if (sid, lang) in new or sid in gone:
            pool[lang] += Counter(alignment.blocks(old)) - Counter(alignment.blocks(new.get((sid, lang), "")))

    def arrived(content: str, lang: str, old: str = "") -> str:
        came = Counter(alignment.blocks(content)) - Counter(alignment.blocks(old))
        out = []
        for b in alignment.blocks(content):
            if came[b] > 0 and pool[lang][b] > 0:
                came[b] -= 1
                pool[lang][b] -= 1
                out.append(b)
        return "\n\n".join(out)

    works = []
    for w in manifest.get("works") or []:
        ops, sections = [], []
        for o in w.get("operations") or []:
            if o.get("op") == "put_text":
                key = (o.get("section_id"), o.get("language"))
                if text := arrived(o.get("content") or "", o.get("language"), before.get(key, "")):
                    ops.append(o | {"content": text})
            elif o.get("op") == "add_sections":
                for sec in _new_sections(o.get("sections")):
                    texts = [t | {"content": text} for t in sec.get("texts") or []
                             if (text := arrived(t.get("content") or "", t.get("language")))]
                    if texts:
                        sections.append({"section_key": sec.get("section_key") or sec.get("slug"), "texts": texts})
        works.append({"slug": w.get("slug"), "operations": ops, "sections": sections})
    return {"works": works}


def _ratchet_key(gate: str, finding: str) -> tuple[str, int]:
    """(key, count): a finding as the live text's matches it, without the context it
    quotes (an edit beside it changes that). « 7 × uncertainty mark » is that kind 7
    times: the batch may lower the count, never raise it."""
    if gate == "seams":
        # by section and kind: the 80 characters it quotes change when a fix lands in them
        # ("intentionalalis" corrected inside a seam's first words, Salmanticenses I, 2026-12-06)
        if m := re.match(r"(.*?) block \d+: ([A-Z][A-Z-]+):", finding):
            return f"{m[1]}: {m[2]}", 1
        return seams.waiver_key(finding), 1
    if gate == "translation" and (m := TRANSLATION_KIND.match(finding)):
        return f"{m[1]}: {m[2]}", 1  # an edit shifts block numbers and the quoted words
    # « Joan. v, 39 » and « Ioan. V, 39 »: the house spelling and numerals of a quoted example are no new defect
    finding = finding.lower().translate(alignment.I_AND_U)
    f = re.sub(r" near (['\"]).*\1$", "", finding, flags=re.S)  # repr quotes with " when the words hold an apostrophe
    # « 3 × lower-case roman numeral in a citation ('q. xlii'; house style… »: the example is the first match, so
    # capitalizing one numeral changes which is quoted (Ferrariensis, notes restored, 2026-12-14)
    f = re.sub(r"\((['\"]).*?\1; ", "(", f, count=1, flags=re.S)
    m = re.match(r"(.*?: )(\d+) × (.*)$", f, flags=re.S)
    return (m[1] + m[3], int(m[2])) if m else (f, 1)


def run(manifest_path: Path, *, work_dir: Path, alignment_report=None,
        sources: list[Path] = (), ledgers: list[Path] = (), lexicon_path: Path | None = None,
        source_flow: list[Path] = (), source_language: str = "la",
        companions: list[Path] = (), leaf_ocr: Path | None = None,
        require_spot_check: bool = False,
        spot_check_max_wer: float | None = None,
        offline: bool = False,
        use_cache: bool = True) -> dict:
    raw = manifest_path.read_bytes()
    # The platform validates the batch as sent; every local gate reads the text as read.
    sent = json.loads(raw.decode("utf-8"))
    manifest = alignment.without_milestones(sent)
    others = [alignment.without_milestones(json.loads(Path(p).read_text(encoding="utf-8")))
              for p in companions]
    allow_path = work_dir / "orthography-allow.txt"
    allow = read_allow_file(allow_path) if allow_path.exists() else set()
    src_docs = ledger.for_batch(manifest, [
        alignment.without_milestones(json.loads(Path(p).read_text(encoding="utf-8"))) for p in sources])
    if not alignment_report:
        adir = work_dir / "alignment"
        alignment_report = [adir / f"{manifest_path.stem}.json",
                            *sorted(adir.glob(f"{manifest_path.stem}.*.json"))]
    ledgers = list(ledgers) or [work_dir / "ledger.jsonl"]
    rel_id = release.identity()
    store = cache.Store(work_dir / "tmp" / "preflight-cache.json", enabled=use_cache, identity=rel_id)
    fac_store = cache.Store(work_dir / "tmp" / "facsimile-cache.json", enabled=use_cache, identity=rel_id)
    la_units = list(manifest_units(manifest, "la"))
    la_texts = [t for label, t in la_units if label.startswith("text:")]
    map_path = house.default_map()
    spelling = house.work_rows_cached(map_path, [t for _, t in la_units], store)[0]
    misreadings, lex, vocab = [], None, None
    lex_sha = ""
    lex_sha256 = ""
    why = None
    judged = None
    known_sha = ""
    if lexicon_path:
        lex_raw = lexicon_path.read_bytes()
        lex_data = json.loads(lex_raw.decode("utf-8"))
        # Contamination check on already-parsed lexicon data (matches lexicon.contamination).
        if "files" not in lex_data:
            why = f"{lexicon_path} does not record its sources (built by an older exscriptor): rebuild it"
        else:
            root = work_dir.resolve()
            inside = [f for f in lex_data["files"] if Path(f).is_relative_to(root)]
            if inside:
                why = (f"{lexicon_path} was built from {len(inside)} file(s) of {work_dir} (e.g. {inside[0]}): "
                       f"rebuild it with --exclude '{work_dir}/*'")
        if not why:
            lex_sha = cache.hash_bytes(lex_raw)
            lex_sha256 = hashlib.sha256(lex_raw).hexdigest()
            lex = Counter(lex_data["forms"])
            if "spread" not in lex_data:
                why = (f"{lexicon_path} does not record how many sources attest each form: rebuild it "
                       "(an older exscriptor built it, so one work's misread counts as Latin)")
            else:
                sp = lex_data["spread"]
                vocab = Counter({f: n for f, n in lex.items() if sp.get(f, 0) >= lexicon.SCREEN_SPREAD})
                v = lex_data.get("verdicts") or {}
                known: set[str] = set()
                k = lex_data.get("known") or {}
                kfile = k.get("file")
                if kfile and Path(kfile).exists():
                    kbytes = Path(kfile).read_bytes()
                    known_sha = cache.hash_bytes(kbytes)
                    known = {line.strip() for line in kbytes.decode("utf-8").splitlines() if line.strip()}
                else:
                    known_sha = "0"
                judged = (set(v.get("accepted") or ()), dict(v.get("rejected") or {}), known)
    oov_info = {"refused": why} if why else {}
    vpath = work_dir / "lexicon-verdicts.tsv"
    own_verdicts = lexicon.read_verdicts([vpath]) if vpath.exists() else {}
    if lexicon_path and vocab is not None:
        # A documented print error is evidence, not text awaiting correction.
        if store.enabled and lex_sha:
            found: Counter = Counter()
            live_oov: set[str] = set()
            for t in la_texts:
                ck = f"{lex_sha}:{cache.hash_str(t)}"
                live_oov.add(ck)
                hit = store.get("oov_sec", ck)
                if hit is None:
                    screened_one = re.sub(r"(?i)(editor's note:\s*the print reads\s+)[^;\]]+(?=;\s*read\b|\])", r"\1", t)
                    hit = dict(lexicon.oov([screened_one], vocab))
                    store.set("oov_sec", ck, hit)
                found.update(hit)
            store.prune("oov_sec", live_oov)
        else:
            screened = [re.sub(r"(?i)(editor's note:\s*the print reads\s+)[^;\]]+(?=;\s*read\b|\])", r"\1", t) for t in la_texts]
            found = lexicon.oov(screened, vocab)
        oov_info = {"forms": len(found), "tokens": sum(found.values()), "top": found.most_common(40),
                    "lexicon": str(lexicon_path), "lexicon_sha256": lex_sha256}
        misreadings = [f"{w}: once in the batch, one letter from {near!r} ({lex[near]} in the corpus): a likely "
                       "misreading. Have a blind reader (the line crop only, no form named) read it: fix the page, or "
                       "correct a printer's error with an editor's note, or waive a genuine form in "
                       "preflight-waivers.json with 'blind read: <its reading>' in the reason (requires two "
                       "distinct recorded blind reads in tmp/**/readings.jsonl or qa-reports/blind-readings.jsonl)"
                       for w, near in lexicon.near_misses(found, vocab)]
    works_list = manifest.get("works") if isinstance(manifest, dict) else []
    edit_only = bool(works_list) and all(w.get("import_mode") == "edit" for w in works_list)
    sc_req_cfg, sc_wer_cfg = _work_spot_check_config(work_dir)
    sc_require = require_spot_check or sc_req_cfg
    sc_max_wer = spot_check_max_wer if spot_check_max_wer is not None else sc_wer_cfg
    if edit_only:
        spot_check_findings, spot_check_info = [], ""
        spot_check_tr_findings, spot_check_tr_info = [], {}
        scan_checked = False
    else:
        scan_checked = sc_require or spotcheck.needs_scan_check(manifest, source_language)
        spot_check_findings, spot_check_info = spotcheck.findings_for_preflight(
            work_dir, require=True, max_wer=sc_max_wer) if scan_checked else ([], "")
        scan_checked = scan_checked and not spot_check_findings
        command = " ".join(["python3 -m exscriptor.spotcheck sample-translation", str(manifest_path),
                            *(f"--source {p}" for p in sources)])
        spot_check_tr_findings, spot_check_tr_info = spotcheck.translation_findings_for_preflight(
            manifest, work_dir, src_docs, source_language=source_language, command=command)
    sv_findings, sv_info = validate.gate_server_validate(sent, offline=offline)
    # Read shared work-dir artifacts once across gates.
    dip_dir = work_dir / "diplomatic"
    dip_pages = {p.stem: p.read_text(encoding="utf-8") for p in sorted(dip_dir.glob("*.md"))} if dip_dir.is_dir() else {}
    all_ledger_rows = [r for p in ledgers if Path(p).exists() for r in ledger.load(Path(p))]
    reading_files = site_reading_files(work_dir)
    blank = blank_leaves(work_dir)
    readings = site_readings(reading_files)
    for form, words in durable_blind_readings(work_dir).items():
        readings.setdefault(form, []).extend(words)
    adjudicated = adjudicated_forms(work_dir)
    leaf_ocr_data = _leaf_ocr(leaf_ocr or work_dir / "tmp" / "facsimile-ocr.json")
    ocr_forms: set[str] = set()

    def backed(form: str) -> bool:
        """A recorded read gives the form, or the leaf OCR (a second, mechanical witness) has it."""
        if any(reads_as(w, form) for _, w in readings.get(_plain(form), ())):
            return True
        if leaf_ocr_data and not ocr_forms:
            ocr_forms.update(_plain(t) for v in leaf_ocr_data.values() for t in re.sub(r"-\s*\n\s*", "", v).split())
        return _plain(form) in ocr_forms

    if store.enabled:
        ledger_ck = cache.hash_obj([
            cache.hash_bytes(raw),
            [[str(Path(p)), cache.hash_bytes(Path(p).read_bytes())] for p in ledgers if Path(p).exists()],
            [[k, cache.hash_str(v)] for k, v in sorted(dip_pages.items())],
        ])
        ledger_findings = store.get("ledger_gate", ledger_ck)
        if ledger_findings is None:
            ledger_findings = gate_ledger(manifest, ledgers, dip_pages)
            store.set("ledger_gate", ledger_ck, ledger_findings)
            store.prune("ledger_gate", {ledger_ck})
    else:
        ledger_findings = gate_ledger(manifest, ledgers, dip_pages)
    findings = {
        "residue": gate_residue(manifest, store=store),
        "text-screen": gate_text_screen(manifest, store=store),
        "metadata": gate_metadata(manifest) + ([] if edit_only else misplaced_work_fields(work_dir)),
        "prose": gate_prose(manifest),
        "orthography": gate_orthography(manifest, allow, store=store),
        "breathing": gate_breathing(manifest, store=store),
        "spelling": gate_spelling(manifest, spelling, allow, store=store),
        "quotes": gate_quotes(manifest, store=store),
        "seams": gate_seams(manifest, src_docs, store=store),
        "parity": gate_parity(manifest, src_docs, store=store),
        "continuity": gate_continuity(sent),  # the milestones are what it reads
        "scripture": (links := gate_links(manifest, src_docs, store=store))[0],
        "library": links[1],
        "link-targets": gate_link_targets(manifest, store=store),
        "alignment": gate_alignment(manifest, alignment_report, src_docs, source_language),
        "duplicates": gate_duplicates(manifest, store=store),
        "duplicate-pages": [] if edit_only else duplicate_pages(work_dir, store=store),
        "source-order": gate_source_order(
            with_companions(manifest, others), read_source_flow(list(source_flow) or
                                       [p for p in [work_dir / "source-flow"] if p.is_dir()]),
            source_language),
        "title-page": gate_title_page(manifest),
        "section-label": gate_section_label(manifest),
        "work-title": gate_work_title(manifest),
        "work-series": (ws_pair := work_series.check_manifest_work_series(manifest))[0],
        "title-form": gate_title_form(manifest),
        "guillemets": gate_guillemets(manifest, store=store),
        "structure": gate_structure(manifest),
        "revision": gate_revision(manifest_path, raw, work_dir),
        "build": gate_build(manifest_path, work_dir),
        # An edit-only batch patches live sections directly and must not be blocked on
        # untouched work-wide diplomatic/decisions debt (#39).
        "long-s": [] if edit_only else gate_long_s(work_dir, store=store) + gate_long_s_decisions(work_dir, lex, store=store),
        "long-s-witness": [] if edit_only else gate_long_s_witness(work_dir, lex),
        "catchword": [] if edit_only else gate_catchword(work_dir, store=store),
        "long-s-swap": [] if edit_only else gate_long_s_swap(work_dir, vocab if vocab is not None else lex, all_ledger_rows, store=store, lex_sha=lex_sha),
        "omission": [] if edit_only else gate_omission(work_dir, lex),
        "unknown": gate_unknown(manifest, vocab, judged, own_verdicts, store=store, lex_sha=lex_sha, known_sha=known_sha,
                                backed=backed) if judged else [],
        "scripts": [] if edit_only else gate_scripts(work_dir),
        "voices": [] if edit_only else gate_voices(work_dir, dip_pages),
        "misreadings": misreadings + unreconciled_sites(
            reading_files, la_texts,
            site_pages(work_dir) if reading_files else {}, dip_pages,
        ) + unread_sites(reading_files, all_ledger_rows),
        "facsimile": gate_facsimile(manifest, blank, require_sha256=True),
        "facsimile-coverage": [e for w in manifest.get("works") or []
                               for e in facsimile.coverage_errors(w, blank=blank)],
        "facsimile-offsets": facsimile.gate(manifest, work_dir, source_language, store=fac_store, use_cache=use_cache),
        "facsimile-start": gate_facsimile_start(manifest, leaf_ocr_data,
                                                source_language, work_dir / "edition", store=store),
        "print-reads": gate_print_reads(manifest, src_docs),
        "gloss": gate_gloss(manifest, source_language, store=store),
        "translation": gate_translation(manifest, source_language, store=store),
        "translation-avoid": gate_translation_avoid(manifest, read_avoid(work_dir / "translation-avoid.tsv"), store=store),
        "spot-check": spot_check_findings,
        "spot-check-translation": spot_check_tr_findings,
        "server-validate": sv_findings,
        "ledger": ledger_findings,
    }
    fac_store.save()
    before, prior, ratchet_info = {}, {}, {}
    if not offline and any(o.get("op") in ("put_text", "delete_section")
                           for w in works_list or [] for o in w.get("operations") or []):
        try:
            standing = live_before(manifest)
            before = {k: alignment.MILESTONE.sub("", t) for k, t in standing.items()}
        except SystemExit as e:  # the platform unreadable: the whole section answers
            ratchet_info = {"skipped": str(e)}
    findings["witness"] = second_witness.check(
        manifest, second_witness.reports_for(work_dir, manifest_path.stem),
        {f"{section}:{lang}": content for (section, lang), content in before.items()})
    if before:
        bm = before_manifest(manifest, before)
        prior = {"continuity": gate_continuity(before_manifest(sent, standing)), "residue": gate_residue(bm), "text-screen": gate_text_screen(bm),
                 "orthography": gate_orthography(bm, allow),
                 "breathing": gate_breathing(bm),
                 "spelling": gate_spelling(bm, spelling, allow), "quotes": gate_quotes(bm),
                 "seams": gate_seams(bm, src_docs), "parity": gate_parity(bm, src_docs),
                 "scripture": (links_before := gate_links(bm, src_docs))[0], "library": links_before[1],
                 "link-targets": gate_link_targets(bm),
                 "duplicates": gate_duplicates(bm), "gloss": gate_gloss(bm, source_language),
                 "translation": gate_translation(bm, source_language),
                 **({"unknown": gate_unknown(bm, vocab, judged, own_verdicts, backed=backed)} if judged else {})}
        # a moved paragraph answers to the gates that read it alone; seams, parity and duplicates
        # depend on its neighbours, so a move earns nothing there
        mm = moved_manifest(manifest, before)
        links_moved = gate_links(mm, src_docs)
        for gate, found in (("residue", gate_residue(mm)), ("text-screen", gate_text_screen(mm)),
                            ("orthography", gate_orthography(mm, allow)), ("breathing", gate_breathing(mm)),
                            ("spelling", gate_spelling(mm, spelling, allow)), ("quotes", gate_quotes(mm)),
                            ("scripture", links_moved[0]), ("library", links_moved[1]),
                            ("link-targets", gate_link_targets(mm)),
                            *([("unknown", gate_unknown(mm, vocab, judged, own_verdicts, backed=backed))]
                              if judged else [])):
            prior[gate] = prior[gate] + found
        try:
            prior["facsimile-coverage"] = refreshed_coverage(manifest, blank)
        except SystemExit as e:
            ratchet_info = {"coverage-skipped": str(e)}
    waivers_path = work_dir / "preflight-waivers.json"
    waivers = json.loads(waivers_path.read_text(encoding="utf-8")) if waivers_path.exists() else []
    waivers_by_key: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for w in waivers:
        wg = w.get("gate")
        if isinstance(wg, str):
            waivers_by_key[(wg, waiver_key(wg, str(w.get("finding"))))].append(w)
    la_blob = "\x00".join(la_texts) if waivers else ""
    la_blob_sha = cache.hash_str(la_blob) if (waivers and store.enabled) else ""
    live_ctx_w: set[str] = set()

    def _ctx_waived(item: str, w: dict) -> bool:
        if not store.enabled or not la_blob_sha:
            return contextual_misreading_waived(item, w, manifest, _la_texts=la_texts, _la_blob=la_blob)
        ck = cache.hash_obj([la_blob_sha, item, w.get("context") or "", str(w.get("reason") or "").strip()])
        live_ctx_w.add(ck)
        hit = store.get("ctx_waiver", ck)
        if hit is not None:
            return bool(hit)
        val = contextual_misreading_waived(item, w, manifest, _la_texts=la_texts, _la_blob=la_blob)
        store.set("ctx_waiver", ck, val)
        return val

    gates = {}
    for gate, items in findings.items():
        waived = []
        open_items = []
        preexisting = []
        claimed = {}
        left = Counter()
        for f in prior.get(gate, []):
            k, n = _ratchet_key(gate, f)
            left[k] += n
        for item in items:
            k, n = _ratchet_key(gate, item)
            if n <= left[k]:
                left[k] -= n
                preexisting.append(item)
                continue
            cands = waivers_by_key.get((gate, waiver_key(gate, item)), ())
            if any(PREEXISTING.search(str(w.get("reason") or "")) for w in cands):
                claimed[item] = ("a pre-existing finding is the ratchet's to measure against the live text, "
                                 "not a waiver's")
            w = next((w for w in cands
                      if str(w.get("reason") or "").strip() and not PREEXISTING.search(str(w.get("reason")))
                      and contextual_waiver_allowed(gate, item)
                      # a digital source's collation is waived only when a scan check stands in for it
                      and (gate != "witness" or scan_checked or "no current second-witness" not in item)
                      and (gate != "misreadings" or misreading_waived(item.split(":")[0], w["reason"], readings, adjudicated)
                           or _ctx_waived(item, w))), None)
            (waived.append({"finding": item, "reason": w["reason"]}) if w else open_items.append(item))
        gates[gate] = {"passed": not open_items, "findings": open_items, "waived": waived,
                       **({"preexisting": preexisting} if preexisting else {}),
                       **({"waiver_refused": claimed} if claimed else {})}
        if gate == "misreadings":
            refused = {f.split(":")[0]: readings[_plain(f.split(":")[0])] for f in open_items
                       if readings.get(_plain(f.split(":")[0]))}
            if refused:
                gates[gate]["site_reader_read"] = refused
            why_refused = {}
            for item in open_items:
                matched = waivers_by_key.get((gate, waiver_key(gate, item)), [])
                if not matched:
                    continue
                form = item.split(":")[0]
                reason = str(matched[0].get("reason") or "")
                reads = readings.get(_plain(form)) or []
                agree = {r for r, w in reads if reads_as(w, form)}
                disagree = [(r, w) for r, w in reads if not reads_as(w, form)] if _plain(form) not in adjudicated else []
                if not blind_read_is(form, reason):
                    why_refused[form] = f"waiver reason must quote 'blind read: {form}'"
                elif disagree:
                    why_refused[form] = f"recorded blind read disagrees: {disagree}"
                elif len(agree) < 2:
                    why_refused[form] = (f"only {len(agree)} distinct recorded blind read(s) agreeing on {form!r}; "
                                         "need 2 in tmp/**/readings.jsonl or qa-reports/blind-readings.jsonl")
            if why_refused:
                gates[gate].setdefault("waiver_refused", {}).update(why_refused)
    for gate in ("scripture", "library"):
        if gates[gate]["findings"]:
            gates[gate]["fix"] = scripture_fix(manifest_path, work_dir, manifest, sources)
    if store.enabled:
        store.prune("ctx_waiver", live_ctx_w)
        store.save()
    info = {"spelling-map": {"path": str(map_path), "sha": house.map_hash(map_path)}}
    if before:
        ratchet_info = {**ratchet_info, "live_texts": len(before),
                        "preexisting": {g: len(v["preexisting"]) for g, v in gates.items() if v.get("preexisting")}}
    if ratchet_info:
        info["ratchet"] = ratchet_info
    if oov_info:
        info["oov"] = oov_info
    if spot_check_info:
        info["spot-check"] = spot_check_info
    if spot_check_tr_info:
        info["spot-check-translation"] = spot_check_tr_info
    if ws_pair[1]:
        info["work-series-offline"] = ws_pair[1]
    if sv_info:
        info["server-validate"] = sv_info
    return {
        "manifest": manifest_path.name,
        "sha256": hashlib.sha256(raw).hexdigest(),
        **({"companions": {Path(p).name: hashlib.sha256(Path(p).read_bytes()).hexdigest()
                           for p in companions}} if companions else {}),
        "passed": all(g["passed"] for g in gates.values()),
        "exscriptor": rel_id,
        "created": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "gates": gates,
        "advisories": {k: v for k, v in (("title-in-body", advise_title_in_body(manifest)),
                                        ("incomplete", advise_incomplete(manifest))) if v},
        "info": info,
    }


def advise_title_in_body(manifest) -> list[str]:
    """Soft: a block of a section's text that is only the section's own title. The reader shows the
    title above the text, so the line usually duplicates it (Lennerz 2026-11-09). An author may
    really say it ('In this section we treat of X'), so this warns and never fails the batch."""
    out = []
    for w in manifest.get("works") or []:
        for s in w.get("sections") or []:
            # ae/oe fold: the edition spells « caeli » where structure.json kept the print's « coeli »
            def fold(x):
                return re.sub(r"[ao]e|[æœ]", "e", _plain_title(x))
            want = fold(str(s.get("title") or ""))
            if not want:
                continue
            key = s.get("section_key") or s.get("slug") or ""
            for t in s.get("texts") or []:
                content = (t.get("content") or "").strip()
                if not content:
                    continue
                head_blocks = [b.strip() for b in re.split(r"\n[ \t]*\n+", content, maxsplit=4) if b.strip()][:3]
                for i, block in enumerate(head_blocks):
                    if fold(block) == want:
                        out.append(f"{key} [{t.get('language')}] block {i + 1} is only the section's own title "
                                   f"{str(s.get('title'))[:60]!r}: the reader already shows it above the text. Review: "
                                   "if the print's heading line, drop it (structure.json \"title_line\": true) and rebuild; "
                                   "if it is the author's own sentence, keep it")
                        break
    return out


def advise_incomplete(manifest) -> list[str]:
    """Soft: a create batch that marks its work incomplete. A work digitized to the end of the print
    is complete; one left 'in progress' reads as unfinished (Lennerz 2026-11-09)."""
    return [f"{w.get('slug')}: is_complete is false on a create batch. If the batch holds every section of the "
            "print (front matter and index aside), set is_complete true in work.json's manifest work; "
            "keep false only for a deliberately partial range, and say which range in the README"
            for w in manifest.get("works") or []
            if w.get("import_mode") == "create" and not w.get("is_complete")]


def report_path(manifest_path: Path) -> Path:
    return manifest_path.with_name(f"{manifest_path.stem}.preflight.json")


def _imported(src: Path, name: str = "preflight") -> set[str]:
    """The files of ``src``'s modules that ``name`` imports, itself included, read from the source."""
    seen: set[str] = set()
    todo = ["__init__", name]
    while todo:
        path = src / f"{todo.pop()}.py"
        if path.name in seen or not path.exists():
            continue
        seen.add(path.name)
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.ImportFrom):
                base = node.module or ""
                if node.level:  # from . import x / from .x import y
                    base = f"exscriptor.{base}".rstrip(".")
                names = [f"{base}.{a.name}" for a in node.names] + [base]
            elif isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            else:
                continue
            todo += [n.split(".")[1] for n in names if n.startswith("exscriptor.")]
    return seen


def other_code(ran: str | None, now: str | None, root: Path = release.ROOT) -> str | None:
    """None when a report written by commit ``ran`` still stands under ``now``: nothing preflight
    runs differs between them. A module it does not import may change; one it imports, or a data
    file or dependency, means run it again, as does any commit that cannot be compared."""
    if ran == now:
        return None
    refusal = f"preflight ran on other exscriptor code ({ran}), this is {now}"
    if not ran or not now or "+dirty" in ran + now:
        return f"{refusal}; run preflight again"
    try:
        changed = release._git(root, "diff", "--name-only", "--no-renames", ran, now,
                               "--", "src", "pyproject.toml").splitlines()
    except (subprocess.SubprocessError, OSError):
        return f"{refusal}; run preflight again"
    needed = {f"src/exscriptor/{f}" for f in _imported(root / "src" / "exscriptor")}
    if forced := [f for f in changed if f in needed or not f.endswith(".py")]:
        return f"{refusal}, and {', '.join(forced)} changed; run preflight again"
    return None


def verify(manifest_path: Path) -> str | None:
    """None if a passing report matches the manifest bytes, else the reason."""
    rp = report_path(manifest_path)
    if not rp.exists():
        return f"no preflight report ({rp.name}); run: python3 -m exscriptor.preflight {manifest_path}"
    rep = json.loads(rp.read_text(encoding="utf-8"))
    if rep.get("sha256") != hashlib.sha256(manifest_path.read_bytes()).hexdigest():
        return "the manifest changed after preflight; run preflight again"
    if refusal := other_code(rep.get("exscriptor"), release.identity()):
        return refusal
    if not rep.get("passed"):
        failed = [g for g, v in rep.get("gates", {}).items() if not v.get("passed")]
        return f"preflight failed: {', '.join(failed)}"
    if unscreened := misreadings_unscreened(json.loads(manifest_path.read_text(encoding="utf-8")), rep):
        return unscreened
    sv = (rep.get("info") or {}).get("server-validate") or {"skipped": "the report is older than the gate"}
    if "skipped" in sv:  # the review page's warnings were never seen: they would reach the editor
        return (f"preflight did not reach the platform's /validate ({sv['skipped']}); run it online with "
                "SCHOLA_IMPORT_TOKEN set (or DIGITIZATION_ENV naming the file that holds it)")
    return None


def misreadings_unscreened(manifest: dict, rep: dict) -> str | None:
    """A batch that creates Latin text stages only after the misreadings screen ran on it.

    Without ``--lexicon`` (or with one refused) preflight still passes, so the screen was
    optional, and a weak run could stage by leaving it out."""
    works = manifest.get("works") or []
    creates_latin = any(w.get("import_mode") != "edit" for w in works) and \
        any(label.startswith("text:") for label, _ in manifest_units(manifest, "la"))
    if not creates_latin:
        return None
    oov = (rep.get("info") or {}).get("oov") or {}
    if "forms" in oov:
        return None
    why = oov.get("refused") or "no --lexicon given"
    return (f"the misreadings screen did not run ({why}); run preflight with "
            "--lexicon <corpus lexicon built without this work>")


def default_work_dir(manifest_path: Path) -> Path:
    p = manifest_path.resolve().parent
    while p.name in ("manifests", "superseded") or p.parent.name == "manifests":
        p = p.parent
    return p


def scan(work_dir: Path, *, source_language: str = "la", lexicon_path: Path | None = None) -> dict:
    """Check a workspace's assembled sections and page files without staging or requiring a manifest (#3).

    Manifest-only gates (metadata, facsimile, alignment, work-series, revision) are
    reported as skipped rather than failed.
    """
    assembled = work_dir / "assembled"
    parent_by_key: dict[str, str | None] = {}
    struct_path = work_dir / "structure.json"
    if struct_path.is_file():
        try:
            struct = json.loads(struct_path.read_text(encoding="utf-8"))
            for s in struct.get("sections") or []:
                if s.get("key"):
                    parent_by_key[s["key"]] = s.get("parent")
        except (OSError, ValueError):
            pass

    sections: list[dict] = []
    if assembled.is_dir():
        trans_dirs = sorted(
            (p.name.removeprefix("translation-"), p)
            for p in work_dir.iterdir()
            if p.is_dir() and p.name.startswith("translation-")
        )
        for p in sorted(assembled.glob("*.md")):
            key = p.stem
            texts = [{"language": source_language, "role": "transcription", "content": p.read_text(encoding="utf-8")}]
            for lang, tdir in trans_dirs:
                tf = tdir / f"{key}.md"
                if tf.is_file():
                    texts.append({"language": lang, "role": "translation", "content": tf.read_text(encoding="utf-8")})
            sections.append({
                "section_key": key,
                "parent_key": parent_by_key.get(key),
                "slug": key,
                "texts": texts,
            })

    synthetic = {"works": [{"slug": work_dir.name, "original_language": source_language, "sections": sections}]}
    allow = read_allow_file(work_dir / "orthography-allow.txt") if (work_dir / "orthography-allow.txt").exists() else set()
    spelling = house.work_rows(house.default_map(), [t for _, t in manifest_units(synthetic, source_language)])[0]
    ledgers = [work_dir / "ledger.jsonl"] if (work_dir / "ledger.jsonl").is_file() else []
    sc_req_cfg, sc_wer_cfg = _work_spot_check_config(work_dir)
    sc_findings, _ = spotcheck.findings_for_preflight(work_dir, require=sc_req_cfg, max_wer=sc_wer_cfg)
    checked = {
        "residue": gate_residue(synthetic),
        "text-screen": gate_text_screen(synthetic),
        "orthography": gate_orthography(synthetic, allow, source_language),
        "breathing": gate_breathing(synthetic),
        "spelling": gate_spelling(synthetic, spelling, allow, source_language),
        "quotes": gate_quotes(synthetic),
        "seams": gate_seams(synthetic),
        "parity": gate_parity(synthetic),
        "duplicates": gate_duplicates(synthetic),
        "duplicate-pages": duplicate_pages(work_dir),
        "spot-check": sc_findings,
        "guillemets": gate_guillemets(synthetic),
        "ledger": gate_ledger(synthetic, ledgers, ledger.read_layer(str(work_dir / "diplomatic" / "*.md"))),
    }
    gates: dict[str, dict] = {
        g: {"passed": not items, "findings": items, "waived": []}
        for g, items in checked.items()
    }
    for skipped_gate in ("metadata", "alignment", "facsimile", "facsimile-offsets", "facsimile-start", "work-series", "server-validate", "revision"):
        gates[skipped_gate] = {"passed": True, "skipped": "scan mode (no manifest)", "findings": [], "waived": []}
    return {
        "work": work_dir.name,
        "scan": True,
        "sections_scanned": len(sections),
        "exscriptor": release.identity(),
        "passed": all(g["passed"] for g in gates.values()),
        "gates": gates,
    }


def main(
    manifest: Annotated[Path, typer.Argument(help="The manifest that will be submitted (or work dir with --scan)")],
    work_dir: Annotated[Path | None, typer.Option(help="Work dir (default: the manifests dir's parent)")] = None,
    alignment_report: Annotated[list[Path], typer.Option("--alignment", help="Alignment report JSON, one per target language (repeatable)")] = None,
    source: Annotated[list[Path], typer.Option(help="Live snapshot with the source text (translate-only)")] = None,
    ledger_path: Annotated[list[Path], typer.Option("--ledger", help="Ledger JSONL (repeatable)")] = None,
    lexicon_path: Annotated[Path | None, typer.Option("--lexicon", help="Corpus lexicon (OOV info)")] = None,
    source_flow: Annotated[list[Path], typer.Option("--source-flow", help="Supplied source, one paragraph per line (file or dir; default <work>/source-flow/)")] = None,
    source_language: Annotated[str, typer.Option(help="Language of the transcription the source flow checks")] = "la",
    companion: Annotated[list[Path], typer.Option("--with", help="A companion batch staged with this one; source order is checked over both (repeatable)")] = None,
    leaf_ocr: Annotated[Path | None, typer.Option(help="OCR of the facsimile leaves, {filename: text} (default <work>/tmp/facsimile-ocr.json)")] = None,
    scan_mode: Annotated[bool, typer.Option("--scan", help="Read-only scan of a workspace dir without building or staging a manifest")] = False,
    as_json: Annotated[bool, typer.Option("--json", help="Print JSON report (used with --scan)")] = False,
    require_spot_check: Annotated[bool, typer.Option("--require-spot-check", help="Require the scan spotcheck even where the batch does not by itself")] = False,
    spot_check_max_wer: Annotated[float | None, typer.Option("--spot-check-max-wer", help="Stricter blind spotcheck WER than the default 0.005")] = None,
    offline: Annotated[bool, typer.Option("--offline", help="Skip live POST /api/corpus-imports/validate check")] = False,
    no_cache: Annotated[bool, typer.Option("--no-cache", help="Ignore and do not write <work>/tmp/preflight-cache.json")] = False,
):
    """Run every pre-staging gate; write the hash-bound report."""
    if scan_mode:
        wd = work_dir or manifest
        if not wd.is_dir():
            raise SystemExit(f"REFUSED: --scan expects a work directory: {wd}")
        rep = scan(wd, source_language=source_language, lexicon_path=lexicon_path)
        if as_json:
            print(json.dumps(rep, ensure_ascii=False, indent=1))
        else:
            for gate, g in rep["gates"].items():
                if g.get("skipped"):
                    print(f"  skip {gate:15s} {g['skipped']}")
                    continue
                mark = "pass" if g["passed"] else "FAIL"
                print(f"  {mark} {gate:15s} {len(g['findings'])} finding(s)")
                for f in g["findings"][:12]:
                    print(f"       {f[:150]}")
            print(("PASSED" if rep["passed"] else "FAILED") + f" (scan: {rep['sections_scanned']} section(s))")
        if not rep["passed"]:
            raise typer.Exit(1)
        return
    if not manifest.is_file():
        raise SystemExit(f"REFUSED: no such manifest: {manifest}")
    wd = work_dir or default_work_dir(manifest)
    rep = run(manifest, work_dir=wd, alignment_report=alignment_report, sources=source or [],
              ledgers=ledger_path or [], lexicon_path=lexicon_path,
              source_flow=source_flow or [], source_language=source_language,
              companions=companion or [], leaf_ocr=leaf_ocr,
              require_spot_check=require_spot_check, spot_check_max_wer=spot_check_max_wer,
              offline=offline, use_cache=not no_cache)
    out = report_path(manifest)
    out.write_text(json.dumps(rep, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for gate, g in rep["gates"].items():
        mark = "pass" if g["passed"] else "FAIL"
        extra = f" ({len(g['waived'])} waived)" if g["waived"] else ""
        print(f"  {mark} {gate:12s} {len(g['findings'])} finding(s){extra}")
        for f in g["findings"][:12]:
            print(f"       {f[:150]}")
        for form, words in g.get("site_reader_read", {}).items():
            rendered = ", ".join(
                str(entry[1] if isinstance(entry, (list, tuple)) and len(entry) >= 2 else entry)
                for entry in words
            )
            print(f"       site reader read {form!r} as {rendered}: fix the page or note a printer's error")
        if len(g["findings"]) > 12:
            print(f"       … {len(g['findings']) - 12} more in {out.name}")
        if g.get("fix"):
            print(f"       fix: {g['fix']}")
        for f, why in g.get("waiver_refused", {}).items():
            print(f"       waiver refused ({why}): {str(f)[:100]}")
    waived = sum(len(g["waived"]) for g in rep["gates"].values())
    print(f"  info waivers      {waived} finding(s) passed by waiver: state the count in the closing report")
    if "oov" in rep["info"]:
        o = rep["info"]["oov"]
        print(f"  info oov          refused: {o['refused']}" if "refused" in o else
              f"  info oov          {o['forms']} forms / {o['tokens']} tokens unknown to the lexicon")
    if "spot-check" in rep["info"]:
        print(f"  info spot-check   {rep['info']['spot-check']}")
    if "spot-check-translation" in rep["info"]:
        for lang, summary in rep["info"]["spot-check-translation"].items():
            print(f"  info spot-check[{lang}] {summary}")
    if "server-validate" in rep["info"]:
        sv = rep["info"]["server-validate"]
        if "skipped" in sv:
            print(f"  info server-val   skipped ({sv['skipped']})")
        else:
            print(f"  info server-val   valid={sv['valid']} errors={sv['errors']} warnings={sv['warnings']} screen={sv['screen_findings']}")
    for name, items in (rep.get("advisories") or {}).items():
        print(f"  warn {name:12s} {len(items)} to review (not a failure)")
        for f in items[:12]:
            print(f"       {f[:230]}")
    print(("PASSED" if rep["passed"] else "FAILED") + f" -> {out}")
    if not rep["passed"]:
        raise typer.Exit(1)


app = typer.Typer(add_completion=False)
app.command()(main)


if __name__ == "__main__":
    app()
