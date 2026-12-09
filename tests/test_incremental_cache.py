"""Tests proving exact equivalence of content-addressed incremental caching
and algorithmic optimizations across preflight, expand, facsimile, and lexicon.
"""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

import pytest
from typer.testing import CliRunner

from exscriptor import cache, check_markers, expand, facsimile, house, lexicon, preflight


def _strip_created(rep: dict) -> dict:
    out = dict(rep)
    out.pop("created", None)
    return out


def _make_work(tmp_path: Path) -> tuple[Path, Path, Path]:
    """Create a realistic self-contained work dir with diplomatic pages, edition,
    assembled sections, translations, facsimile, lexicon, ledger, and manifest."""
    wd = tmp_path / "work"
    for sub in ("diplomatic", "edition", "assembled", "manifests", "alignment", "translation-en", "tmp"):
        (wd / sub).mkdir(parents=True, exist_ok=True)

    (wd / "diplomatic" / "pg-001.md").write_text(
        "**Caput I.**\n\n"
        "Primus articulus eſt de doctrina fidei, et de gratia divina quae homines ſalvat.\n\n"
        "Secundus paragraphus oſtendit quomodo ratio humana concordat cum fide vera.\n"
        "<!-- notes: joins-next=paragraph -->\n",
        encoding="utf-8",
    )
    (wd / "diplomatic" / "pg-002.md").write_text(
        "**Caput II.**\n\n"
        "In hoc ſecundo capite agimus de virtute caritatis et de legibus iustitiae.\n\n"
        "Ex quo ſequitur quod omnis homo tenetur ad veritatem quaerendam.\n"
        "<!-- notes: joins-next=paragraph -->\n",
        encoding="utf-8",
    )
    (wd / "edition" / "pg-001.md").write_text(
        "**Caput I.**\n\n"
        "Primus articulus est de doctrina fidei, et de gratia divina quae homines salvat.\n\n"
        "Secundus paragraphus ostendit quomodo ratio humana concordat cum fide vera.\n",
        encoding="utf-8",
    )
    (wd / "edition" / "pg-002.md").write_text(
        "**Caput II.**\n\n"
        "In hoc secundo capite agimus de virtute caritatis et de legibus iustitiae.\n\n"
        "Ex quo sequitur quod omnis homo tenetur ad veritatem quaerendam.\n",
        encoding="utf-8",
    )
    (wd / "work.json").write_text(json.dumps({
        "slug": "test-work",
        "mode": "create",
        "page_files": {"dir": "diplomatic", "print": "old"},
        "pages": {"first": 1, "last": 2},
        "manifest": {"batch_slug": "test-work-v1"},
    }), encoding="utf-8")

    # Corpus lexicon built outside wd (zero contamination)
    lex_path = tmp_path / "lexicon.json"
    words = [
        "primus", "articulus", "est", "doctrina", "fidei", "gratia", "divina", "quae",
        "homines", "salvat", "secundus", "paragraphus", "ostendit", "quomodo", "ratio",
        "humana", "concordat", "fide", "vera", "secundo", "capite", "agimus", "virtute",
        "caritatis", "legibus", "iustitiae", "sequitur", "quod", "omnis", "homo",
        "tenetur", "veritatem", "quaerendam", "caput", "sed", "non", "tamen", "tamquam",
        "tanquam", "praevia", "praeviam",
    ]
    lex_data = {
        "sources": 5,
        "tokens": len(words) * 300,
        "files": [str(tmp_path / "other" / "a.json")],
        "exclude": [],
        "forms": {w: 300 for w in words},
        "spread": {w: 5 for w in words},
    }
    lex_path.write_text(json.dumps(lex_data), encoding="utf-8")

    (wd / "tmp" / "facsimile-ocr.json").write_text(json.dumps({
        "pg-001.jpg": "Caput I Primus articulus est de doctrina fidei et de gratia divina quae homines salvat",
        "pg-002.jpg": "Caput II In hoc secundo capite agimus de virtute caritatis et de legibus iustitiae",
    }), encoding="utf-8")

    sec1_la = (
        "Primus articulus est de doctrina fidei, et de gratia divina quae homines salvat.\n\n"
        "Secundus paragraphus ostendit quomodo ratio humana concordat cum fide vera."
    )
    sec1_en = (
        "The first article is about the doctrine of faith, and about divine grace which saves men.\n\n"
        "The second paragraph shows how human reason agrees with true faith."
    )
    sec2_la = (
        "In hoc secundo capite agimus de virtute caritatis et de legibus iustitiae.\n\n"
        "Ex quo sequitur quod omnis homo tenetur ad veritatem quaerendam."
    )
    sec2_en = (
        "In this second chapter we treat of the virtue of charity and of the laws of justice.\n\n"
        "From which it follows that every man is bound to seek the truth."
    )

    manifest = {
        "batch_slug": "test-work-v1",
        "title": "Test Work",
        "summary": "A theological treatise.",
        "authors": [{"author_key": "auctor", "name": "Auctor Test", "bio": "A scholastic theologian."}],
        "sources": [
            {
                "source_key": "src-la",
                "title": "Test Print",
                "rights_basis": "public_domain_edition",
                "publication_year": 1687,
                "license_code": "public_domain",
            },
            {
                "source_key": "src-en",
                "title": "English Translation",
                "rights_basis": "own_contribution",
                "license_code": "cc_by_4_0",
            },
        ],
        "works": [{
            "slug": "test-work",
            "title": "De doctrina fidei",
            "original_language": "la",
            "import_mode": "create",
            "author_key": "auctor",
            "standalone": True,
            "is_complete": True,
            "description": "A treatise on faith and charity.",
            "sections": [
                {
                    "section_key": "cap-1",
                    "slug": "cap-1",
                    "title": "De doctrina fidei",
                    "section_type": "caput",
                    "sequence": 1,
                    "texts": [
                        {"language": "la", "role": "transcription", "source_key": "src-la",
                         "source_locator": "p. 1", "license_code": "public_domain",
                         "rights_basis": "public_domain_edition", "content": sec1_la},
                        {"language": "en", "role": "translation", "source_key": "src-en",
                         "license_code": "cc_by_4_0", "rights_basis": "own_contribution",
                         "content": sec1_en},
                    ],
                },
                {
                    "section_key": "cap-2",
                    "slug": "cap-2",
                    "title": "De virtute caritatis",
                    "section_type": "caput",
                    "sequence": 2,
                    "texts": [
                        {"language": "la", "role": "transcription", "source_key": "src-la",
                         "source_locator": "p. 2", "license_code": "public_domain",
                         "rights_basis": "public_domain_edition", "content": sec2_la},
                        {"language": "en", "role": "translation", "source_key": "src-en",
                         "license_code": "cc_by_4_0", "rights_basis": "own_contribution",
                         "content": sec2_en},
                    ],
                },
            ],
            "facsimile": [
                {"section_path": "cap-1", "filename": "pg-001.jpg", "sequence": 0,
                 "page_label": "p. 1", "text_offset": 0, "sha256": "a" * 64},
                {"section_path": "cap-2", "filename": "pg-002.jpg", "sequence": 0,
                 "page_label": "p. 2", "text_offset": 0, "sha256": "b" * 64},
            ],
        }],
    }
    mp = wd / "manifests" / "test-work-v1.json"
    mp.write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    return wd, mp, lex_path


def test_cache_store_version_and_identity_invalidation(tmp_path: Path):
    p = tmp_path / "tmp" / "c.json"
    s1 = cache.Store(p, identity="abc123")
    s1.set("b", "k1", ["v1"])
    s1.set("b", "k2", ["v2"])
    s1.save()
    assert p.is_file()

    # Same identity reads back cleanly
    s2 = cache.Store(p, identity="abc123")
    assert s2.get("b", "k1") == ["v1"]
    s2.prune("b", {"k1"})
    s2.save()

    s3 = cache.Store(p, identity="abc123")
    assert s3.get("b", "k1") == ["v1"]
    assert s3.get("b", "k2") is None

    # Different release identity invalidates everything automatically
    s4 = cache.Store(p, identity="def456")
    assert s4.get("b", "k1") is None


def test_preflight_incremental_exact_equivalence(tmp_path: Path):
    wd, mp, lex_path = _make_work(tmp_path)

    # 1. Cold uncached vs cold cached vs warm cached must be 100% identical
    rep_uncached = preflight.run(mp, work_dir=wd, lexicon_path=lex_path, offline=True, use_cache=False)
    assert not (wd / "tmp" / "preflight-cache.json").exists()

    rep_cold = preflight.run(mp, work_dir=wd, lexicon_path=lex_path, offline=True, use_cache=True)
    assert (wd / "tmp" / "preflight-cache.json").is_file()
    assert _strip_created(rep_cold) == _strip_created(rep_uncached)

    rep_warm = preflight.run(mp, work_dir=wd, lexicon_path=lex_path, offline=True, use_cache=True)
    assert _strip_created(rep_warm) == _strip_created(rep_uncached)

    # 2. Local edit to 1 English section (inject stray star + unpaired quote + cutoff)
    m = json.loads(mp.read_text(encoding="utf-8"))
    m["works"][0]["sections"][1]["texts"][1]["content"] += "\n\nExtra *bad*glued and “unclosed"
    mp.write_text(json.dumps(m, ensure_ascii=False, indent=1), encoding="utf-8")

    rep_edit_cached = preflight.run(mp, work_dir=wd, lexicon_path=lex_path, offline=True, use_cache=True)
    rep_edit_uncached = preflight.run(mp, work_dir=wd, lexicon_path=lex_path, offline=True, use_cache=False)
    assert _strip_created(rep_edit_cached) == _strip_created(rep_edit_uncached)
    assert not rep_edit_cached["gates"]["text-screen"]["passed"]
    assert not rep_edit_cached["gates"]["parity"]["passed"]

    # 3. Local edit to 1 Latin section (inject misreading + duplicate block)
    m["works"][0]["sections"][0]["texts"][0]["content"] += "\n\nDoctrina fidei cum gratioa et veritate."
    mp.write_text(json.dumps(m, ensure_ascii=False, indent=1), encoding="utf-8")

    rep_la_cached = preflight.run(mp, work_dir=wd, lexicon_path=lex_path, offline=True, use_cache=True)
    rep_la_uncached = preflight.run(mp, work_dir=wd, lexicon_path=lex_path, offline=True, use_cache=False)
    assert _strip_created(rep_la_cached) == _strip_created(rep_la_uncached)
    assert any("gratioa" in f for f in rep_la_cached["gates"]["misreadings"]["findings"])

    # 4. Updating orthography-allow.txt invalidates orthography/spelling cleanly
    (wd / "orthography-allow.txt").write_text("specialis\n", encoding="utf-8")
    rep_allow_cached = preflight.run(mp, work_dir=wd, lexicon_path=lex_path, offline=True, use_cache=True)
    rep_allow_uncached = preflight.run(mp, work_dir=wd, lexicon_path=lex_path, offline=True, use_cache=False)
    assert _strip_created(rep_allow_cached) == _strip_created(rep_allow_uncached)


def test_expand_incremental_exact_equivalence_and_prefer_invalidation(tmp_path: Path):
    """Incremental expand must match --no-cache byte-for-byte on cold, warm, 1-page
    edit, AND when a prefer tie-break count shifts on another page."""
    wd = tmp_path / "exp"
    dip = wd / "diplomatic"
    dip.mkdir(parents=True)
    # Construct a lexicon where `praevia` (10) vs `praeuia` (10) is a tie (prefer decides!)
    lex_path = tmp_path / "lex.json"
    lex_data = {
        "sources": 3,
        "tokens": 500,
        "files": [str(tmp_path / "ext.json")],
        "forms": {"praevia": 10, "praeuia": 10, "veritas": 200, "sed": 200, "quod": 200, "et": 200},
        "spread": {"praevia": 3, "praeuia": 3, "veritas": 3, "sed": 3, "quod": 3, "et": 3},
    }
    lex_path.write_text(json.dumps(lex_data), encoding="utf-8")

    # Page 1 has ambiguous `praeuia` (prefers whichever spelling dominates raw pages)
    (dip / "pg-001.md").write_text("Doctrina praeuia et ueritas.\n", encoding="utf-8")
    # Page 2 tips `prefer` toward `praevia` (2 occurrences)
    (dip / "pg-002.md").write_text("Praevia praevia ſed quod.\n", encoding="utf-8")

    runner = CliRunner()

    def run_expand(out_name: str, extra: list[str] = ()) -> tuple[dict[str, str], str]:
        out_dir = wd / out_name
        rec = wd / f"{out_name}.tsv"
        res = runner.invoke(
            expand.app,
            ["run", "--pages", str(dip / "pg-*.md"), "--out-dir", str(out_dir),
             "--record", str(rec), "--lexicon", str(lex_path), "--allow-pending", *extra],
        )
        assert res.exit_code == 0, res.output
        files = {p.name: p.read_text(encoding="utf-8") for p in sorted(out_dir.glob("pg-*.md"))}
        return files, rec.read_text(encoding="utf-8")

    # Cold cached vs cold --no-cache
    files_c1, rec_c1 = run_expand("edition")
    files_u1, rec_u1 = run_expand("edition_ref", ["--no-cache"])
    assert files_c1 == files_u1
    assert rec_c1 == rec_u1
    assert "praevia" in files_c1["pg-001.md"]
    assert (wd / "tmp" / "expand-cache.json").is_file()

    # Now mutate ONLY pg-002 to tip `prefer` in the OPPOSITE direction (praeuia > praevia)!
    # Even though pg-001's own bytes did NOT change, prefer_deps MUST invalidate pg-001!
    (dip / "pg-002.md").write_text("praeuia praeuia praeuia ſed quod.\n", encoding="utf-8")
    files_c2, rec_c2 = run_expand("edition")
    files_u2, rec_u2 = run_expand("edition_ref", ["--no-cache"])
    assert files_c2 == files_u2
    assert rec_c2 == rec_u2
    assert "praeuia" in files_c2["pg-001.md"]


def test_symspell_near_misses_matches_bruteforce():
    """Verify optimized SymSpell near_misses matches brute-force 1-edit search identically."""
    lex = Counter({
        "doctrina": 500, "veritas": 400, "veritatis": 350, "gratia": 600,
        "fides": 250, "fidei": 250, "caritas": 220, "homo": 900, "rareword": 50,
    })
    found = Counter({
        "doctrin": 1,     # insertion -> doctrina
        "doctrinaa": 1,   # deletion -> doctrina
        "doctirna": 1,    # transposition -> doctrina
        "doetrina": 1,    # substitution -> doctrina
        "veritxs": 1,     # substitution -> veritas
        "fidee": 1,       # tie-break between fides (250) and fidei (250) -> fides > fidei lexicographically
        "rarewor": 1,     # below NEAR_NEIGHBOR -> excluded
        "veritxs2": 2,    # count > 1 -> excluded
        "zzzzzzzz": 1,    # no neighbor
    })

    # Reference brute-force implementation
    ref = []
    for w, n in sorted(found.items()):
        if n > 1 or len(w) < lexicon.NEAR_MIN_LEN:
            continue
        splits = [(w[:i], w[i:]) for i in range(len(w) + 1)]
        edits = (
            {a + b[1:] for a, b in splits if b}
            | {a + b[1] + b[0] + b[2:] for a, b in splits if len(b) > 1}
            | {a + c + b[1:] for a, b in splits if b for c in lexicon.LETTERS}
            | {a + c + b for a, b in splits for c in lexicon.LETTERS}
        )
        near = max(((lex.get(e, 0), e) for e in edits), default=(0, ""))
        if near[0] >= lexicon.NEAR_NEIGHBOR:
            ref.append((w, near[1]))

    assert lexicon.near_misses(found, lex) == ref


def test_note_defects_regex_scan_edge_cases():
    """Verify C-speed regex note_defects catches unclosed, doubled, nested, spaced, and escaped."""
    assert check_markers.note_defects("Plain text with no notes.") == []
    assert check_markers.note_defects("Valid ^[note [with brackets]].") == []
    assert check_markers.note_defects(r"Escaped \^[not a note].") == []
    assert check_markers.note_defects("Spaced ^ [note].") == [("spaced ('^ [' must be '^[')", 7)]
    assert check_markers.note_defects("Doubled ^[^[inner]].") == [("doubled", 10)]
    assert check_markers.note_defects("Nested ^[outer ^[inner]].") == [("nested", 15)]
    assert check_markers.note_defects("Unclosed ^[missing end") == [("unclosed", 9)]


def test_facsimile_audit_cache_equivalence(tmp_path: Path):
    wd, mp, _ = _make_work(tmp_path)
    m = json.loads(mp.read_text(encoding="utf-8"))
    ref = facsimile.audit(m, wd, "la", use_cache=False)
    assert not (wd / "tmp" / "facsimile-cache.json").exists()
    cold = facsimile.audit(m, wd, "la", use_cache=True)
    warm = facsimile.audit(m, wd, "la", use_cache=True)
    assert cold == ref
    assert warm == ref
    assert (wd / "tmp" / "facsimile-cache.json").is_file()

    # Mutate offset and verify cache reflects exact mismatch immediately
    m["works"][0]["facsimile"][0]["text_offset"] = 10
    assert facsimile.audit(m, wd, "la", use_cache=True) == facsimile.audit(m, wd, "la", use_cache=False)
