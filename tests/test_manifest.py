import json
import subprocess
import sys
from pathlib import Path

import pytest

from exscriptor import manifest as bm

REAL_FETCH_JSON = bm.fetch_json  # before the offline fixture replaces it

OFFLINE = "http://127.0.0.1:9"  # nothing listens: the author check warns and goes on


@pytest.fixture(autouse=True)
def no_library(monkeypatch):
    """Tests never reach production; the author check gets its own fake."""
    monkeypatch.setenv("SCHOLA_API_URL", OFFLINE)

    def offline(url):
        raise OSError("tests are offline")

    monkeypatch.setattr(bm, "fetch_json", offline)

LA_SRC = {"source_key": "ed-1639", "title": "Ed", "source_url": "https://archive.org/details/x",
          "license_code": "CC-BY-4.0", "license_url": "https://creativecommons.org/licenses/by/4.0/",
          "rights_basis": "public_domain_edition",
          "attribution_text": "Latin edition by Vetera Novis (veteranovis.org), from Ed 1639"}
EN_SRC = {"source_key": "x-en", "title": "EN", "source_url": "https://veteranovis.org",
          "license_code": "CC-BY-4.0", "license_url": "https://creativecommons.org/licenses/by/4.0/",
          "rights_basis": "own_contribution",
          "attribution_text": "English translation by Vetera Novis (veteranovis.org)"}


def work(tmp_path, en_blocks=2):
    (tmp_path / "work.json").write_text(json.dumps({"slug": "x", "manifest": {
        "batch_slug": "x-la-en-v1", "work": {"title": "X", "slug": "x", "original_language": "la",
                                            "author_key": "a"},
        "authors": [{"author_key": "a", "name": "A"}], "sources": {"la": LA_SRC, "en": EN_SRC}}}))
    (tmp_path / "structure.json").write_text(json.dumps({"headings": {"quaestio": "^\\*\\*Q"}, "sections": [
        {"key": "pars", "type": "pars", "title": "Pars I", "title_translations": {"en": "Part One"}},
        {"key": "q1", "type": "quaestio", "title": "De Deo", "parent": "pars", "sequence": 1,
         "printed_start": 3, "printed_end": 5, "title_translations": {"en": "On God"}}]}))
    (tmp_path / "assembled").mkdir()
    (tmp_path / "assembled/q1.md").write_text("Primum.\n\nSecundum.\n")
    (tmp_path / "translation-en").mkdir()
    (tmp_path / "translation-en/q1.md").write_text("\n\n".join(["First.", "Second.", "Third."][:en_blocks]))
    return tmp_path


def test_create_with_translation(tmp_path):
    m = bm.build(work(tmp_path), "create", ["la", "en"], None)
    secs = m["works"][0]["sections"]
    assert [s["section_key"] for s in secs] == ["pars", "q1"]
    q1 = secs[1]
    assert q1["parent_key"] == "pars" and q1["title_translations"] == {"en": "On God"}
    la, en = q1["texts"]
    assert la["source_locator"] == "pp. 3-5" and la["role"] == "transcription"
    assert en["role"] == "translation" and en["attribution_text"]
    assert {s["source_key"] for s in m["sources"]} == {"ed-1639", "x-en"}


def test_refuses_block_mismatch(tmp_path):
    work(tmp_path, en_blocks=3)
    r = subprocess.run([sys.executable, "-m", "exscriptor.manifest", str(tmp_path), "--mode", "create",
                        "--languages", "la,en", "--out", str(tmp_path / "m.json")], capture_output=True, text=True)
    assert r.returncode == 1 and "blocks" in r.stdout and not (tmp_path / "m.json").exists()


def test_two_works_in_one_batch(tmp_path):
    (tmp_path / "work.json").write_text(json.dumps({"slug": "t5", "manifest": {
        "batch_slug": "t5-q50-v1", "sources": {"la": LA_SRC, "en": EN_SRC},
        "works": [
            {"id": "thomas", "languages": ["la"], "work": {"title": "Summa", "slug": "summa"}},
            {"id": "caietanus", "languages": ["la", "en"], "work": {"title": "In Summam", "slug": "caiet"}}]}}))
    (tmp_path / "structure.json").write_text(json.dumps({"sections": [
        {"key": "thomas-q50", "work": "thomas", "type": "quaestio", "title": "De angelis", "sequence": 500,
         "live_path": None},
        {"key": "thomas-q50a1", "work": "thomas", "type": "articulus", "title": "Utrum", "parent": "thomas-q50",
         "sequence": 1, "source_locator": "Q. L, art. 1", "canonical_locus": "pars.I/quaestio.50/articulus.1"},
        {"key": "caietanus-q50", "work": "caietanus", "type": "quaestio", "title": "De angelis", "sequence": 500,
         "title_translations": {"en": "On angels"}},
        {"key": "caietanus-q50a1", "work": "caietanus", "type": "articulus", "title": "Utrum",
         "parent": "caietanus-q50", "sequence": 1, "source_locator": "Q. L, art. 1",
         "title_translations": {"en": "Whether"},
         "commented_locus": "summa-theologiae:pars.I/quaestio.50/articulus.1"}]}))
    (tmp_path / "assembled").mkdir()
    (tmp_path / "assembled/thomas-q50a1.md").write_text("Videtur.\n\nSed contra.\n")
    (tmp_path / "assembled/caietanus-q50a1.md").write_text("Titulus clarus.\n")
    (tmp_path / "translation-en").mkdir()
    (tmp_path / "translation-en/caietanus-q50a1.md").write_text("The title is clear.\n")
    m = bm.build(tmp_path, "append_sections", None, None)
    t, c = m["works"]
    assert [s["section_key"] for s in t["sections"]] == ["thomas-q50", "thomas-q50a1"]
    assert [x["language"] for x in t["sections"][1]["texts"]] == ["la"]
    assert t["sections"][1]["texts"][0]["source_locator"] == "Q. L, art. 1"
    assert [x["language"] for x in c["sections"][1]["texts"]] == ["la", "en"]
    assert c["sections"][0]["texts"] == [] and set(c) <= bm.APPEND_WORK_KEYS | {"import_mode", "sections"}
    assert {s["source_key"] for s in m["sources"]} == {"ed-1639", "x-en"}
    # Latin first: an explicit --languages narrows every work, and the batch declares only its sources.
    (tmp_path / "translation-en/caietanus-q50a1.md").unlink()
    m = bm.build(tmp_path, "append_sections", ["la"], None)
    assert [x["language"] for x in m["works"][1]["sections"][1]["texts"]] == ["la"]
    assert {s["source_key"] for s in m["sources"]} == {"ed-1639"}


def test_section_key_overrides_the_file_key(tmp_path):
    (tmp_path / "work.json").write_text(json.dumps({"slug": "t5", "manifest": {
        "batch_slug": "t5-v1", "sources": {"la": LA_SRC},
        "works": [{"id": "thomas", "languages": ["la"], "work": {"title": "Summa", "slug": "summa"}}]}}))
    (tmp_path / "structure.json").write_text(json.dumps({"sections": [
        {"key": "thomas-q50", "section_key": "q50", "work": "thomas", "type": "quaestio",
         "title": "De angelis", "sequence": 500},
        {"key": "thomas-q50a1", "section_key": "q50-a1", "work": "thomas", "type": "articulus",
         "title": "Utrum", "parent": "thomas-q50", "sequence": 1, "source_locator": "Q. L, art. 1"}]}))
    (tmp_path / "assembled").mkdir()
    (tmp_path / "assembled/thomas-q50a1.md").write_text("Videtur.\n")
    m = bm.build(tmp_path, "append_sections", ["la"], None)
    secs = m["works"][0]["sections"]
    assert [(s["section_key"], s["parent_key"]) for s in secs] == [("q50", None), ("q50-a1", "q50")]
    assert secs[1]["texts"][0]["content"] == "Videtur."


def test_refuses_missing_translation_titles_including_parent(tmp_path, capsys):
    work(tmp_path)
    p = tmp_path / 'structure.json'
    structure = json.loads(p.read_text())
    structure['sections'][0]['title_translations'] = {'en': 'Part One'}
    structure['sections'][1]['title_translations'] = {'en': '   '}
    p.write_text(json.dumps(structure))
    with pytest.raises(SystemExit):
        bm.build(tmp_path, 'create', ['la', 'en'], None)
    assert "q1: missing nonblank title_translations['en']" in capsys.readouterr().out
    structure['sections'][1]['title_translations'] = {'en': 'On God'}
    structure['sections'][0].pop('title_translations')
    p.write_text(json.dumps(structure))
    with pytest.raises(SystemExit):
        bm.build(tmp_path, 'create', ['la', 'en'], None)

    assert "pars: missing nonblank title_translations['en']" in capsys.readouterr().out


def test_source_only_does_not_require_translation_titles(tmp_path):
    m = bm.build(work(tmp_path), 'create', ['la'], None)
    assert all('title_translations' not in s for s in m['works'][0]['sections'])


FACSIMILE = [{"filename": "pg-003.jpg", "section_slug": "q1", "section_path": "pars/q1",
              "sequence": 0, "page_label": "p. 3", "text_offset": 0}]


def test_create_carries_the_facsimile_in_the_batch_shape(tmp_path):
    w = work(tmp_path)
    (w / "facsimile-manifest.json").write_text(json.dumps(FACSIMILE))
    pages = bm.build(w, "create", ["la"], None)["works"][0]["facsimile"]
    assert pages == [{k: v for k, v in FACSIMILE[0].items() if k != "section_slug"}]
    assert "facsimile" not in bm.build(w, "append_sections", ["la"], None)["works"][0]


def test_append_carries_the_facsimile_only_on_request_and_when_it_covers_the_batch(tmp_path):
    w = work(tmp_path)
    (w / "facsimile-manifest.json").write_text(json.dumps(FACSIMILE))
    m = bm.build(w, "append_sections", ["la"], None, with_facsimile=True)
    assert m["works"][0]["facsimile"] == bm.facsimile(w)
    stale = [dict(FACSIMILE[0], section_path="pars/q0")]
    (w / "facsimile-manifest.json").write_text(json.dumps(stale))
    with pytest.raises(SystemExit):
        bm.build(w, "append_sections", ["la"], None, with_facsimile=True)
    with pytest.raises(SystemExit):
        bm.build(w, "create", ["la"], None, with_facsimile=True)


def test_a_replacing_facsimile_must_file_the_live_sections_too(tmp_path):
    w = work(tmp_path)
    s = json.loads((w / "structure.json").read_text())
    s["sections"].insert(1, {"key": "q0", "type": "quaestio", "title": "Prior", "parent": "pars",
                             "live_path": "pars/q0"})
    (w / "structure.json").write_text(json.dumps(s))
    (w / "facsimile-manifest.json").write_text(json.dumps(FACSIMILE))
    with pytest.raises(SystemExit):
        bm.build(w, "append_sections", ["la"], ["q1"], with_facsimile=True)
    both = [dict(FACSIMILE[0], section_slug="q0", section_path="pars/q0", page_label="p. 1",
                 filename="pg-001.jpg"), dict(FACSIMILE[0], sequence=1)]
    (w / "facsimile-manifest.json").write_text(json.dumps(both))
    pages = bm.build(w, "append_sections", ["la"], ["q1"], with_facsimile=True)["works"][0]["facsimile"]
    assert [p["section_path"] for p in pages] == ["pars/q0", "pars/q1"]


def test_attach_facsimile_carries_only_the_facsimile(tmp_path):
    w = work(tmp_path)
    (w / "facsimile-manifest.json").write_text(json.dumps(FACSIMILE))
    m = bm.build(w, "attach_facsimile", ["la"], None)
    assert m["sources"] == [] and m["works"] == [{
        "import_mode": "attach_facsimile", "slug": "x", "title": "X",
        "facsimile": bm.facsimile(w)}]


def test_attach_facsimile_on_a_legacy_work_takes_its_slug(tmp_path):
    w = work(tmp_path)
    (w / "facsimile-manifest.json").write_text(json.dumps(FACSIMILE))
    (w / "work.json").unlink()
    m = bm.build(w, "attach_facsimile", ["la"], None, work_slug="legacy-slug", title="Legacy")
    assert m["works"][0]["slug"] == "legacy-slug" and m["batch_slug"] == "legacy-slug-facsimile"
    with pytest.raises(SystemExit):
        bm.build(w, "attach_facsimile", ["la"], None)


def test_refuses_our_own_text_under_cc0_or_uncredited(tmp_path, capsys):
    w = work(tmp_path)
    cfg = json.loads((w / "work.json").read_text())
    cfg["manifest"]["sources"]["la"] = {**LA_SRC, "license_code": "public_domain", "license_url": None}
    cfg["manifest"]["sources"]["en"] = {**EN_SRC, "attribution_text": "Translation"}
    (w / "work.json").write_text(json.dumps(cfg))
    with pytest.raises(SystemExit):
        bm.build(w, "create", ["la", "en"], None)
    out = capsys.readouterr().out
    assert "source ed-1639 (public_domain_edition): if we made this text it is CC-BY-4.0" in out
    assert "source x-en (own_contribution): if we made this text, attribution_text must credit" in out
    assert "metadata.schola_license_exempt" in out


def test_a_text_not_ours_or_a_third_partys_keeps_its_licence(tmp_path):
    w = work(tmp_path)
    cfg = json.loads((w / "work.json").read_text())
    cfg["manifest"]["sources"]["la"] = {**LA_SRC, "license_code": "public_domain", "license_url": None,
                                        "metadata": {"schola_license_exempt": "PL text taken as is"}}
    cfg["manifest"]["sources"]["en"] = {**EN_SRC, "license_code": "CC-BY-SA-4.0",
                                        "rights_basis": "open_license", "attribution_text": "Perseus"}
    (w / "work.json").write_text(json.dumps(cfg))
    m = bm.build(w, "create", ["la", "en"], None)
    assert {t["license_code"] for t in m["works"][0]["sections"][1]["texts"]} == {"public_domain", "CC-BY-SA-4.0"}


def test_a_revision_file_gets_its_own_batch_slug(tmp_path):
    w = work(tmp_path)
    slug = lambda out: (subprocess.run([sys.executable, "-m", "exscriptor.manifest", str(w), "--mode", "create",
                                        "--languages", "la,en", "--out", str(w / out)], check=True, capture_output=True),
                        json.loads((w / out).read_text())["batch_slug"])[1]
    assert slug("manifests/x-v1.json") == "x-la-en-v1"
    assert slug("manifests/x-v2.json") == "x-la-en-v2"
    cfg = json.loads((w / "work.json").read_text()); cfg["manifest"]["batch_slug"] = "billot-1907"
    (w / "work.json").write_text(json.dumps(cfg))
    assert slug("manifests/x-v3.json") == "billot-1907-v3"


def test_a_latin_title_takes_the_house_pass_its_text_took(tmp_path):
    w = work(tmp_path)
    s = json.loads((w / "structure.json").read_text())
    s["sections"][1]["title"] = "De coelo :"
    (w / "structure.json").write_text(json.dumps(s))
    m = bm.build(w, "create", ["la", "en"], None)
    assert m["works"][0]["sections"][1]["title"] == "De caelo:"


def test_create_carries_the_works_reference_scheme(tmp_path):
    # Aristotle's Parva naturalia, 2026-12-18: a new work's Bekker milestones are refused
    # unless the create sets reference_scheme, which the builder refused as unknown.
    d = work(tmp_path)
    cfg = json.loads((d / "work.json").read_text())
    cfg["manifest"]["work"]["reference_scheme"] = "bekker"
    (d / "work.json").write_text(json.dumps(cfg))
    m = bm.build(d, "create", ["la", "en"], None)
    assert m["works"][0]["reference_scheme"] == "bekker"


def test_create_refuses_a_work_field_the_platform_does_not_take(tmp_path, capsys):
    # Hurtado pilot 3: work.json carried `manifest_key`, retired from the create schema on
    # 2026-10-19; preflight passed and only the submit wrapper's schema check caught it.
    d = work(tmp_path)
    cfg = json.loads((d / "work.json").read_text())
    cfg["manifest"]["work"]["manifest_key"] = "x"
    (d / "work.json").write_text(json.dumps(cfg))
    try:
        bm.build(d, "create", ["la", "en"], None)
        raise AssertionError("built")
    except SystemExit:
        pass
    assert "manifest_key" in capsys.readouterr().out


def test_an_author_the_library_holds_goes_in_as_author_slug(monkeypatch):
    # Hurtado batch 853: Petrus Hurtado de Mendoza was declared anew; the library holds him.
    lib = {"/api/authors?q=": {"items": [{"id": 76, "name": "Pedro Hurtado de Mendoza",
                                          "aliases": ["Petrus Hurtado de Mendoza"]}]},
           "/api/authors/profiles": [{"id": 76, "slug": "pedro-hurtado-de-mendoza"}]}
    monkeypatch.setattr(bm, "fetch_json", lambda url: next(v for k, v in lib.items() if k in url))
    out = bm.existing_authors([{"author_key": "petrus", "name": "petrus hurtado de mendoza"}], "https://x")
    assert len(out) == 1 and "author_slug to pedro-hurtado-de-mendoza" in out[0]
    assert not bm.existing_authors([{"author_key": "n", "name": "Hurtado Novus"}], "https://x")


def test_a_leaf_section_without_text_is_refused_even_without_headings(tmp_path, capsys):
    w = work(tmp_path)
    s = json.loads((w / "structure.json").read_text())
    s.pop("headings")
    (w / "structure.json").write_text(json.dumps(s))
    (w / "assembled/q1.md").unlink()
    with pytest.raises(SystemExit):
        bm.build(w, "create", ["la"], None)
    assert "q1: no assembled/q1.md" in capsys.readouterr().out


def test_a_library_reply_that_is_not_json_is_a_read_failure(monkeypatch):
    class Reply:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return b"<!doctype html>"

    monkeypatch.setattr(bm.https, "urlopen", lambda url, timeout: Reply())
    with pytest.raises(OSError, match="did not answer JSON"):
        REAL_FETCH_JSON("x")


def test_sources_as_a_list_is_a_refusal_not_a_traceback(tmp_path, capsys):
    w = work(tmp_path)
    cfg = json.loads((w / "work.json").read_text())
    cfg["manifest"]["sources"] = [LA_SRC, EN_SRC]
    (w / "work.json").write_text(json.dumps(cfg))
    with pytest.raises(SystemExit):
        bm.build(w, "create", ["la", "en"], None)
    assert "keyed by language" in capsys.readouterr().out


def test_a_mistyped_parent_is_named(tmp_path, capsys):
    w = work(tmp_path)
    s = json.loads((w / "structure.json").read_text())
    s["sections"][1]["parent"] = "prs"
    (w / "structure.json").write_text(json.dumps(s))
    with pytest.raises(SystemExit):
        bm.build(w, "create", ["la", "en"], None)
    assert "parent prs is neither in the batch nor live_path" in capsys.readouterr().out


def test_the_work_fields_are_the_platform_schemas():
    schema = json.loads((Path(__file__).parents[1] / "skills/reference/manifest-schema.json").read_text())["$defs"]
    builder_own = {"sections", "facsimile"}
    assert bm.CREATE_WORK_KEYS == set(schema["CorpusCreateWork"]["properties"]) - builder_own
    assert bm.WORK_SERIES_KEYS == set(schema["CorpusWorkSeriesManifest"]["properties"])
    assert set(bm.FACSIMILE_KEYS) == set(schema["CorpusFacsimilePage"]["properties"])


def test_an_empty_sources_list_is_refused_too(tmp_path, capsys):
    w = work(tmp_path)
    cfg = json.loads((w / "work.json").read_text())
    cfg["manifest"]["sources"] = []
    (w / "work.json").write_text(json.dumps(cfg))
    with pytest.raises(SystemExit):
        bm.build(w, "create", ["la", "en"], None)
    assert "keyed by language" in capsys.readouterr().out


def test_builder_can_include_a_guarded_edit_to_another_work(tmp_path):
    w = work(tmp_path)
    edits = w / 'edits.json'
    item = {'import_mode': 'edit', 'slug': 'commentary', 'operations': [
        {'op': 'update_section', 'section_id': 7, 'expected': {'canonical_locus': None},
         'set': {'canonical_locus': 'pars.I/quaestio.1/articulus.1'}}]}
    edits.write_text(json.dumps(item))
    out = w / 'mixed.json'
    cmd = [sys.executable, '-m', 'exscriptor.manifest', str(w), '--mode', 'create',
           '--languages', 'la,en', '--out', str(out), '--edit-work', str(edits)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    result = json.loads(out.read_text())
    assert result['works'][1] == item
    item['slug'] = 'x'
    edits.write_text(json.dumps(item))
    out.unlink()
    r = subprocess.run(cmd, capture_output=True, text=True)
    assert r.returncode != 0 and not out.exists()


def test_create_emits_work_series_and_enforces_series_invariants(tmp_path, capsys):
    w = work(tmp_path)
    cfg = json.loads((w / "work.json").read_text())
    cfg["manifest"]["work_series"] = [
        {
            "series_key": "s1",
            "author_slug": "a",
            "title": "Cursus",
            "slug": "cursus",
            "unit_label": "volumes",
            "catalogue_position": 1,
        }
    ]
    cfg["manifest"]["work"].update(
        {
            "series_key": "s1",
            "part_title": "Tomus I",
            "catalogue_position": 1,
        }
    )
    (w / "work.json").write_text(json.dumps(cfg))
    built = bm.build(w, "create", ["la", "en"], None)
    assert built["work_series"] == cfg["manifest"]["work_series"]
    assert built["works"][0]["series_key"] == "s1"
    assert built["works"][0]["part_title"] == "Tomus I"
    assert built["works"][0]["catalogue_position"] == 1

    # standalone: true without series builds cleanly and omits empty work_series
    cfg["manifest"].pop("work_series")
    for k in ("series_key", "part_title", "catalogue_position"):
        cfg["manifest"]["work"].pop(k)
    cfg["manifest"]["work"]["standalone"] = True
    (w / "work.json").write_text(json.dumps(cfg))
    standalone = bm.build(w, "create", ["la", "en"], None)
    assert "work_series" not in standalone
    assert standalone["works"][0]["standalone"] is True

    # part_title without a series is refused before preflight
    cfg["manifest"]["work"].pop("standalone")
    cfg["manifest"]["work"]["part_title"] = "Tomus I"
    (w / "work.json").write_text(json.dumps(cfg))
    with pytest.raises(SystemExit):
        bm.build(w, "create", ["la", "en"], None)
    assert "part_title requires" in capsys.readouterr().out

    # unknown work_series field is refused
    cfg["manifest"]["work"].pop("part_title")
    cfg["manifest"]["work_series"] = [
        {"series_key": "s1", "author_slug": "a", "title": "Cursus", "slug": "cursus", "bogus": 1}
    ]
    (w / "work.json").write_text(json.dumps(cfg))
    with pytest.raises(SystemExit):
        bm.build(w, "create", ["la", "en"], None)
    assert "bogus" in capsys.readouterr().out


def test_public_domain_life_70_requires_exemption_and_never_offers_cc_by():
    from exscriptor import licence
    src = {
        "source_key": "third-party-1900",
        "rights_basis": "public_domain_life_70",
        "license_code": licence.CODE,
        "license_url": licence.URL,
        "attribution_text": f"By {licence.CREDIT}",
    }
    probs = licence.problems(src)
    assert len(probs) == 1 and "metadata.schola_license_exempt" in probs[0]
    assert "CC-BY-4.0" not in probs[0]
    src["metadata"] = {"schola_license_exempt": "Author died 1920; public domain"}
    assert licence.problems(src) == []


def test_locator_uses_printed_start_when_printed_end_missing():
    sec = {"key": "s1", "printed_start": 42}
    assert bm.locator(sec, {"s1": sec}) == "p. 42"


def test_missing_recorded_allow_file_is_refused_cleanly(tmp_path):
    w = work(tmp_path)
    (w / "edition").mkdir(exist_ok=True)
    (w / "edition" / "EXPAND.json").write_text(json.dumps({"allow_file": "missing-allow.txt"}))
    with pytest.raises(SystemExit, match="recorded allow-file"):
        bm.house_titles(w)


def test_two_work_create_with_facsimile_is_refused(tmp_path, capsys):
    w = work(tmp_path)
    cfg = json.loads((w / "work.json").read_text())
    cfg["manifest"]["works"] = [
        {"id": "w1", "work": {**cfg["manifest"]["work"], "slug": "x1"}, "languages": ["la"]},
        {"id": "w2", "work": {**cfg["manifest"]["work"], "slug": "x2"}, "languages": ["la"]},
    ]
    (w / "work.json").write_text(json.dumps(cfg))
    s = json.loads((w / "structure.json").read_text())
    for sec in s["sections"]:
        sec["work"] = "w1"
    s["sections"].append({"key": "w2-s1", "slug": "w2-s1", "title": "W2", "type": "chapter", "work": "w2"})
    (w / "structure.json").write_text(json.dumps(s))
    (w / "assembled" / "w2-s1.md").write_text("Textus alter.\n")
    (w / "facsimile-manifest.json").write_text(json.dumps([
        {"filename": "pg-001.jpg", "section_path": "p1/c1", "sequence": 0, "page_label": "p. 1", "text_offset": 0}
    ]))
    with pytest.raises(SystemExit):
        bm.build(w, "create", ["la"], None)
    assert "cannot be carried on a 2-work create batch" in capsys.readouterr().out


def test_create_refuses_flat_facsimile_paths_and_textless_container_offsets(tmp_path, capsys):
    w = work(tmp_path)
    bad = [
        {"filename": "pg-001.jpg", "section_path": "pars", "sequence": 0, "page_label": "p. 1", "text_offset": 0},
        {"filename": "pg-003.jpg", "section_path": "q1", "sequence": 0, "page_label": "p. 3", "text_offset": 0},
    ]
    (w / "facsimile-manifest.json").write_text(json.dumps(bad))
    with pytest.raises(SystemExit):
        bm.build(w, "create", ["la"], None)
    out = capsys.readouterr().out
    assert "facsimile section path does not exist: q1" in out
    assert "facsimile pars has no la text for text_offset 0" in out


def test_manifest_rebuild_reattaches_verified_upload_receipts(tmp_path):
    import hashlib
    from exscriptor import upload_scans as up
    w = work(tmp_path)
    (w / "pages").mkdir()
    img = b"fake jpeg bytes"
    (w / "pages" / "pg-003.jpg").write_bytes(img)
    sha = hashlib.sha256(img).hexdigest()
    up.save_receipts(w, {"pg-003.jpg": sha})
    (w / "facsimile-manifest.json").write_text(json.dumps(FACSIMILE))
    built = bm.build(w, "create", ["la"], None)
    assert built["works"][0]["facsimile"][0]["sha256"] == sha
    # If the local page file changes, the stale receipt is not reused.
    (w / "pages" / "pg-003.jpg").write_bytes(b"different scan")
    rebuilt = bm.build(w, "create", ["la"], None)
    assert "sha256" not in rebuilt["works"][0]["facsimile"][0]


def test_with_facsimile_checks_full_hierarchical_paths_and_clear_create_refusal(tmp_path, capsys):
    w = work(tmp_path)
    (w / "facsimile-manifest.json").write_text(json.dumps(FACSIMILE))
    with pytest.raises(SystemExit):
        bm.build(w, "create", ["la"], None, with_facsimile=True)
    out = capsys.readouterr().out
    assert "create batches carry facsimile-manifest.json automatically" in out
    # Two branches sharing a leaf slug: filing only pars/q1 must not satisfy pars2/q1 (#19).
    s = json.loads((w / "structure.json").read_text())
    s["sections"] += [
        {"key": "pars2", "slug": "pars2", "type": "pars", "title": "Pars II"},
        {"key": "q1-b", "slug": "q1", "type": "quaestio", "title": "Q1", "parent": "pars2", "printed_start": 6, "printed_end": 6},
    ]
    (w / "structure.json").write_text(json.dumps(s))
    (w / "assembled" / "q1-b.md").write_text("Secundus textus.\n")
    with pytest.raises(SystemExit):
        bm.build(w, "append_sections", ["la"], None, with_facsimile=True)
    assert "pars2/q1" in capsys.readouterr().out


def test_hollow_division_is_skipped_and_its_children_climb(tmp_path):
    """A division the print gives no words of its own is not emitted.

    Billuart's 1754 tome V sets « DISSERTATIO UNICA. Complectens omnia … » and
    goes straight into « ARTICULUS I. »: the dissertation's assembled file is
    empty, the schema refuses an empty text, and the articles are its whole
    content — so they attach to the tractatus.
    """
    w = work(tmp_path)
    s = json.loads((w / "structure.json").read_text())
    s["sections"] += [
        {"key": "diss", "type": "dissertatio", "title": "Unica", "parent": "pars",
         "heading": "**DISSERTATIO UNICA.**"},
        {"key": "a1", "type": "articulus", "title": "Utrum", "parent": "diss",
         "printed_start": 6, "printed_end": 6},
    ]
    (w / "structure.json").write_text(json.dumps(s))
    (w / "assembled" / "diss.md").write_text("\n")  # the assembler writes it empty
    (w / "assembled" / "a1.md").write_text("Textus articuli.\n")
    m = bm.build(w, "create", ["la"], None)
    secs = m["works"][0]["sections"]
    assert "diss" not in [x["section_key"] for x in secs]
    a1 = next(x for x in secs if x["section_key"] == "a1")
    assert a1["parent_key"] == "pars"
    # no emitted section is left with an empty Latin text
    assert all(t[0]["content"].strip() for x in secs for t in [x["texts"]] if t)


def test_hollow_divisions_with_siblings_of_their_kind_stay_as_containers(tmp_path):
    """Albert's Perihermenias (Borgnet I) sets « LIBER I. », « TRACTATUS I. » and
    goes straight into « CAPUT I. »: every book and treatise is hollow, but each
    has siblings of its kind, so they are the contents, not a wrapper to lift.
    """
    w = work(tmp_path)
    s = json.loads((w / "structure.json").read_text())
    for n in (1, 2):
        s["sections"] += [
            {"key": f"t{n}", "type": "tractatus", "title": f"T{n}", "parent": "pars",
             "heading": f"**TRACTATUS {n}.**"},
            {"key": f"t{n}-c1", "type": "caput", "title": "Caput", "parent": f"t{n}",
             "printed_start": 6, "printed_end": 6},
        ]
        (w / "assembled" / f"t{n}.md").write_text("\n")
        (w / "assembled" / f"t{n}-c1.md").write_text(f"Textus {n}.\n")
    (w / "structure.json").write_text(json.dumps(s))
    secs = {x["section_key"]: x for x in bm.build(w, "create", ["la"], None)["works"][0]["sections"]}
    for n in (1, 2):
        assert secs[f"t{n}"]["texts"] == [] and secs[f"t{n}"]["parent_key"] == "pars"
        assert secs[f"t{n}-c1"]["parent_key"] == f"t{n}"


def test_a_titled_division_with_no_text_and_no_heading_is_a_bare_container(tmp_path):
    """Scotus Academicus XII: « TRACTATUS TERTIUS » + title, then a PRAEFATIO section.

    The structure records no heading line, so the node is not hollow; its empty
    assembled file must not become an empty text (the schema refuses it): the
    section travels with texts: [] and its children keep it as their parent.
    """
    w = work(tmp_path)
    s = json.loads((w / "structure.json").read_text())
    s["sections"] += [
        {"key": "diss", "type": "dissertatio", "title": "Unica", "parent": "pars"},
        {"key": "a1", "type": "articulus", "title": "Utrum", "parent": "diss",
         "printed_start": 6, "printed_end": 6},
    ]
    (w / "structure.json").write_text(json.dumps(s))
    (w / "assembled" / "diss.md").write_text("\n")
    (w / "assembled" / "a1.md").write_text("Textus articuli.\n")
    secs = bm.build(w, "create", ["la"], None)["works"][0]["sections"]
    diss = next(x for x in secs if x["section_key"] == "diss")
    assert diss["texts"] == []
    assert next(x for x in secs if x["section_key"] == "a1")["parent_key"] == "diss"


def test_create_drops_a_facsimile_row_of_a_section_it_does_not_emit(tmp_path):
    # Billuart V: rows filed under a hollow division, whose page its first child also files
    w = work(tmp_path)
    rows = FACSIMILE + [{"filename": "pg-003.jpg", "section_path": "pars/diss-1", "sequence": 0,
                         "page_label": "p. 3", "text_offset": 0}]
    (w / "facsimile-manifest.json").write_text(json.dumps(rows))
    pages = bm.build(w, "create", ["la"], None)["works"][0]["facsimile"]
    assert [r["section_path"] for r in pages] == ["pars/q1"]


def test_the_builder_links_scripture_in_every_language_that_prints_it(tmp_path):
    w = work(tmp_path)
    (w / "assembled/q1.md").write_text("Ut Rom. 5, 12.\n\nEt Gen. 1, 1.\n")
    (w / "translation-en/q1.md").write_text("As Rom. 5:12.\n\nAnd so on.")
    out = w / "manifests/x-v1.json"
    subprocess.run([sys.executable, "-m", "exscriptor.manifest", str(w), "--mode", "create",
                    "--languages", "la,en", "--out", str(out)], check=True, capture_output=True)
    la, en = json.loads(out.read_text())["works"][0]["sections"][1]["texts"]
    assert la["content"] == "Ut [[Rom. 5, 12|epistula-ad-romanos:5:12]].\n\nEt Gen. 1, 1."
    assert en["content"] == "As [[Rom. 5:12|epistula-ad-romanos:5:12]].\n\nAnd so on."


def test_a_leaf_is_measured_against_the_text_with_its_scripture_links(tmp_path):
    # William de la Mare art. 104 (2026-12-11): the last leaf began 172 characters before the end of the
    # unlinked text, and the links before it carried its offset past that end
    w = work(tmp_path)
    (w / "assembled/q1.md").write_text("Ut dicitur Rom. 5, 12 et Gen. 1, 1.\n\nFinis.\n")
    linked = "Ut dicitur [[Rom. 5, 12|epistula-ad-romanos:5:12]] et [[Gen. 1, 1|genesis:1:1]].\n\nFinis."
    rows = FACSIMILE + [dict(FACSIMILE[0], filename="pg-004.jpg", sequence=1, page_label="p. 4", text_offset=linked.index("Finis"))]
    (w / "facsimile-manifest.json").write_text(json.dumps(rows))
    m = bm.build(w, "create", ["la"], None)
    assert m["works"][0]["sections"][1]["texts"][0]["content"] == linked
    assert m["works"][0]["facsimile"][1]["text_offset"] == linked.index("Finis")


def test_refuses_a_canonical_locus_the_platform_cannot_parse(tmp_path):
    """Aristotle 2026-12-19: a one-section work's « textus » passed every local gate; staging refused it."""
    work(tmp_path)
    s = json.loads((tmp_path / "structure.json").read_text())
    for loc, ok in (("textus", False), ("quaestio.1", True), ("pars.1/quaestio.1", True), ("q.1.2", False)):
        s["sections"][1]["canonical_locus"] = loc
        (tmp_path / "structure.json").write_text(json.dumps(s))
        r = subprocess.run([sys.executable, "-m", "exscriptor.manifest", str(tmp_path), "--mode", "create",
                            "--languages", "la,en", "--out", str(tmp_path / "m.json")], capture_output=True, text=True)
        assert (r.returncode == 0) == ok, (loc, r.stdout)
        assert ok or "type.ordinal" in r.stdout


def test_a_section_takes_its_text_from_another_source_by_name(tmp_path, capsys):
    """HA X: the work's English is Thompson's, but he has no Book X, which is Cresswell's."""
    w = work(tmp_path)
    cfg = json.loads((w / "work.json").read_text())
    other = dict(EN_SRC, source_key="other-en", title="EN 2")
    cfg["manifest"]["sources"]["en-other"] = other
    (w / "work.json").write_text(json.dumps(cfg))
    st = json.loads((w / "structure.json").read_text())
    st["sections"][1]["text_sources"] = {"en": "en-other"}
    (w / "structure.json").write_text(json.dumps(st))
    m = bm.build(w, "create", ["la", "en"], None)
    la, en = m["works"][0]["sections"][1]["texts"]
    assert la["source_key"] == "ed-1639" and en["source_key"] == "other-en"
    assert {s["source_key"] for s in m["sources"]} == {"ed-1639", "other-en"}  # an unused source is not sent
    st["sections"][1]["text_sources"] = {"en": "en-missing"}
    (w / "structure.json").write_text(json.dumps(st))
    with pytest.raises(SystemExit):
        bm.build(w, "create", ["la", "en"], None)
    assert "'en-missing'" in capsys.readouterr().out
