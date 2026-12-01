"""Multi-volume work_series detection, live lookup, and preflight gate."""
from __future__ import annotations

import json
import urllib.error
from pathlib import Path

import pytest

from exscriptor import manifest as bm
from exscriptor import preflight, work_series


@pytest.mark.parametrize(
    ("title", "slug"),
    [
        ("Celebriores Controversiae in Primum Sententiarum — Tomus Alter", "brizeno-tomus-alter"),
        ("Palladium theologicum, Tomus quintus: De virtutibus", "bontempi-palladium-theologicum-t5"),
        ("Cursus Theologicus, Tomus I: In Primam Partem", "cursus-theologicus-salmanticensis-tomus-i"),
        ("History of the Councils of the Church, volume 5", "history-councils-volume-5"),
        ("Institutiones iuris naturalis, Pars I: Ius naturae generale", "meyer-institutiones-iuris-naturalis"),
        ("Summa Theologiae Moralis, vol. I: De Principiis", "merkelbach-summa-theologiae-moralis-i"),
        ("Summa Theologiae Scotisticae Vol. I", "summa-theologiae-scotisticae"),
        ("Commentaria ac Disputationes in Primam Partem: De Deo Uno", "commentaria-prima-partem-summae"),
        ("Sentences, Books I–II", "sententiae-books-i-ii"),
        ("Supplementum Tertiae Partis", "supplementum-tertiae-partis"),
        ("Summa contra Gentiles, Liber IV", "summa-contra-gentiles-liber-quartus"),
        ("Scotus Academicus", "scotus-academicus-x"),
        ("Commentaria in I Sententiarum", "durandus-in-sententias"),
    ],
)
def test_detect_multi_volume_markers_hits_real_volumes(title: str, slug: str) -> None:
    assert work_series.detect_multi_volume_markers(title, slug)


@pytest.mark.parametrize(
    ("title", "slug"),
    [
        ("De natura et gratia libri III, cum Apologia contra Catharinum", "soto-de-natura-et-gratia"),
        ("Liber contra Collatorem", "liber-contra-collatorem"),
        ("Liber parabolarum", "liber-parabolarum"),
        ("Compendiosum principium in libros Sententiarum", "compendiosum-principium-in-libros-sententiarum"),
        ("De ente et essentia", "de-ente-et-essentia"),
        ("Alcibiades 1", "plato-alcibiades-1"),
        ("Alcibiades 2", "plato-alcibiades-2"),
        ("Tractatus de Deo uno secundum naturam", "franzelin-de-deo-uno"),
        ("Tractatus de Deo Trino secundum personas", "franzelin-de-deo-trino"),
    ],
)
def test_detect_multi_volume_markers_ignores_standalone_traps(title: str, slug: str) -> None:
    assert work_series.detect_multi_volume_markers(title, slug) == []


def test_shared_title_prefix_catches_unnumbered_first_volume_and_ignores_generic_openers() -> None:
    assert work_series.shared_multi_word_title_prefix(
        "Summa summae S. Thomae sive compendium theologiae",
        "Summa summae S. Thomae, Tomus II",
    ) == "summa summae s thomae"
    assert work_series.shared_multi_word_title_prefix(
        "Tractatus de Deo uno secundum naturam",
        "Tractatus de Deo Trino secundum personas",
    ) is None
    assert work_series.shared_multi_word_title_prefix(
        "Enarratio in Isaiam",
        "Enarratio in Ieremiam",
    ) is None


def test_live_author_check_catches_empty_series_and_sibling_prefix(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_fetch(url: str):
        if url.endswith("/api/authors/empty-series-author"):
            return {
                "slug": "empty-series-author",
                "work_series": [{"slug": "cursus-empty", "title": "Cursus"}],
                "works": [],
            }
        if url.endswith("/api/authors/prefix-author"):
            return {
                "slug": "prefix-author",
                "work_series": [],
                "works": [
                    {
                        "slug": "summa-summae-ii",
                        "title": "Summa summae S. Thomae, Tomus II",
                        "series": {"slug": "legacy-series-from-work"},
                    }
                ],
            }
        raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)

    monkeypatch.setattr(bm, "fetch_json", fake_fetch)

    findings, notes = work_series.check_manifest_work_series(
        {
            "works": [
                {
                    "import_mode": "create",
                    "author_slug": "empty-series-author",
                    "title": "Opusculum novum",
                    "slug": "opusculum-novum",
                }
            ]
        },
        api="https://example.invalid",
    )
    assert notes == []
    assert len(findings) == 1
    assert "cursus-empty" in findings[0]
    assert "standalone: true" in findings[0]

    # Unnumbered vol. I matching a live sibling prefix and fallback works[].series
    findings2, _ = work_series.check_manifest_work_series(
        {
            "works": [
                {
                    "import_mode": "create",
                    "author_slug": "prefix-author",
                    "title": "Summa summae S. Thomae sive compendium theologiae",
                    "slug": "summa-summae-compendium",
                }
            ]
        },
        api="https://example.invalid",
    )
    assert len(findings2) == 1
    assert "legacy-series-from-work" in findings2[0]
    assert "summa-summae-ii" in findings2[0]

    # Standalone opt-out clears the finding completely
    findings3, _ = work_series.check_manifest_work_series(
        {
            "works": [
                {
                    "import_mode": "create",
                    "author_slug": "empty-series-author",
                    "title": "Opusculum novum",
                    "slug": "opusculum-novum",
                    "standalone": True,
                }
            ]
        },
        api="https://example.invalid",
    )
    assert findings3 == []

    # 404 for unknown/new author produces no error
    findings4, notes4 = work_series.check_manifest_work_series(
        {
            "works": [
                {
                    "import_mode": "create",
                    "author_slug": "brand-new-author",
                    "title": "De ente et essentia",
                    "slug": "de-ente-et-essentia",
                }
            ]
        },
        api="https://example.invalid",
    )
    assert findings4 == [] and notes4 == []


def test_offline_degrades_gracefully_for_standalone_but_still_catches_markers_and_batch_siblings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def offline(_url: str):
        raise OSError("network unreachable")

    monkeypatch.setattr(bm, "fetch_json", offline)

    # Single-volume work offline: passes without failing, records offline note
    findings, notes = work_series.check_manifest_work_series(
        {
            "works": [
                {
                    "import_mode": "create",
                    "author_slug": "domingo-de-soto",
                    "title": "De natura et gratia libri III",
                    "slug": "de-natura-et-gratia",
                }
            ]
        },
        api="https://example.invalid",
    )
    assert findings == []
    assert len(notes) == 1 and "could not check live work_series" in notes[0]

    # Multi-volume marker offline: still fails deterministically
    findings2, _ = work_series.check_manifest_work_series(
        {
            "works": [
                {
                    "import_mode": "create",
                    "author_slug": "claudius-frassen",
                    "title": "Scotus Academicus, Tomus I",
                    "slug": "scotus-academicus-i",
                }
            ]
        },
        api="https://example.invalid",
    )
    assert len(findings2) == 1 and "Tomus I" in findings2[0]

    # Same-batch siblings sharing a title prefix offline: still caught
    findings3, _ = work_series.check_manifest_work_series(
        {
            "works": [
                {
                    "import_mode": "create",
                    "author_slug": "author-a",
                    "title": "Summa summae S. Thomae sive compendium",
                    "slug": "summa-a",
                },
                {
                    "import_mode": "create",
                    "author_slug": "author-a",
                    "title": "Summa summae S. Thomae appendix altera",
                    "slug": "summa-b",
                },
            ]
        },
        api="https://example.invalid",
    )
    assert len(findings3) == 2 and all("shares title prefix" in f for f in findings3)


def test_preflight_work_series_gate_metadata_and_prose(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(bm, "fetch_json", lambda _url: {"work_series": [], "works": []})
    work_dir = tmp_path / "w"
    (work_dir / "manifests").mkdir(parents=True)

    base = {
        "schema_version": 1,
        "batch_slug": "ws-preflight-v1",
        "title": "Scotus Academicus Tomus I (la)",
        "summary": "create: 1 section, 5 words of source text.",
        "sources": [
            {
                "source_key": "src-la",
                "title": "Rome 1900",
                "source_url": "https://archive.org/details/example",
                "license_code": "CC-BY-4.0",
                "license_url": "https://creativecommons.org/licenses/by/4.0/",
                "rights_basis": "public_domain_edition",
                "publication_year": 1900,
                "attribution_text": "Latin edition by Vetera Novis (veteranovis.org).",
            }
        ],
        "authors": [],
        "works": [
            {
                "import_mode": "create",
                "author_slug": "claudius-frassen",
                "title": "Scotus Academicus, Tomus I",
                "slug": "scotus-academicus-i",
                "is_complete": True,
                "sections": [
                    {
                        "section_key": "cap-1",
                        "parent_key": None,
                        "title": "De Deo",
                        "slug": "de-deo",
                        "section_type": "caput",
                        "texts": [
                            {
                                "language": "la",
                                "content": "Deus est primum principium omnium.",
                                "source_key": "src-la",
                                "source_locator": "p. 1",
                                "role": "transcription",
                                "license_code": "CC-BY-4.0",
                                "rights_basis": "public_domain_edition",
                            }
                        ],
                    }
                ],
            }
        ],
    }

    # 1. Ungrouped multi-volume work fails preflight's work-series gate.
    mpath = work_dir / "manifests" / "ws-v1.json"
    mpath.write_text(json.dumps(base), encoding="utf-8")
    rep = preflight.run(mpath, work_dir=work_dir)
    assert rep["gates"]["work-series"]["passed"] is False
    assert rep["passed"] is False

    # 2. Attaching via declared work_series + series_key clears the gate.
    grouped = json.loads(json.dumps(base))
    grouped["work_series"] = [
        {
            "series_key": "scotus-acad",
            "author_slug": "claudius-frassen",
            "title": "Scotus Academicus",
            "slug": "scotus-academicus",
            "unit_label": "volumes",
            "description": "Twelve-volume Scotist theological course.",
            "catalogue_position": 1,
        }
    ]
    grouped["works"][0]["series_key"] = "scotus-acad"
    grouped["works"][0]["part_title"] = "Tomus I: De Deo"
    grouped["works"][0]["catalogue_position"] = 1
    mpath.write_text(json.dumps(grouped), encoding="utf-8")
    rep2 = preflight.run(mpath, work_dir=work_dir)
    assert rep2["gates"]["work-series"]["passed"] is True
    assert rep2["gates"]["metadata"]["passed"] is True
    assert rep2["gates"]["prose"]["passed"] is True

    # 3. Bad series_slug pattern fails metadata gate; stale prose in work_series.description fails prose gate.
    bad = json.loads(json.dumps(grouped))
    bad["work_series"][0]["description"] = "Remaining volumes will be added later."
    bad["works"][0].pop("series_key")
    bad["works"][0]["series_slug"] = "Not_A_Slug"
    assert preflight.gate_metadata(bad)
    assert preflight.gate_prose(bad)
