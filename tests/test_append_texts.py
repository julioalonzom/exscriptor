"""A translation of a live work: every missing section, its titles, the Latin's structure."""
import hashlib
import json
import sys

import pytest
from typer.testing import CliRunner

from exscriptor import append_texts as at

CREDIT = "English translation by Vetera Novis (veteranovis.org)"
WORK = {"slug": "x", "title": "X", "sections": [
    {"id": 1, "title": "Pars", "slug": "pars", "section_type": "pars", "texts": {}, "children": [
        {"id": 2, "title": "Q1", "slug": "q1", "section_type": "quaestio",
         "texts": {"la": {"content": "*Primum* est.\n\nSecundum ^[nota]."}}},
        {"id": 3, "title": "Q2", "slug": "q2", "section_type": "quaestio",
         "texts": {"la": {"content": "Iam."}, "en": {"content": "Already."}}}]}]}


def review(source, target):
    digest = hashlib.sha256((source + "\0" + target).encode()).hexdigest()
    return {"1#1": {"sha256": digest, "note": "One printed title is continuous across the page break."}}


def test_review_is_bound_to_exact_pair_and_only_italic_signature():
    source, target = "*A* and *B*", "*A and B*"
    errors = ["markdown_block:1:signatures differ"]
    f = at.filter_reviewed_format_errors
    assert f(1, [source], [target], errors, review(source, target)) == []
    assert f(1, [source], [target + " changed"], errors, review(source, target)) == errors
    assert f(1, [source], [target + " ^[note]"], errors, review(source, target + " ^[note]")) == errors
    assert f(1, [source], [target], errors, {}) == errors
    assert f(1, [source], ["**A and B**"], errors, review(source, "**A and B**")) == errors
    assert f(1, [source], [target], ["block_count:0!=1"], review(source, target)) == ["block_count:0!=1"]


def run(tmp_path, texts, titles=None, *extra):
    snap, tdir = tmp_path / "work.json", tmp_path / "en"
    snap.write_text(json.dumps(WORK))
    tdir.mkdir(exist_ok=True)
    for sid, text in texts.items():
        (tdir / f"{sid}.md").write_text(text)
    (tmp_path / "titles.json").write_text(json.dumps({"titles": titles or {"1": "Part", "2": "Question 1"}}))
    out = tmp_path / "m.json"
    r = CliRunner().invoke(at.app, [str(snap), str(tdir), "--title-translations", str(tmp_path / "titles.json"),
                                    "--source-key", "x-en", "--source-url", "https://veteranovis.org/x",
                                    "--batch-slug", "x-en-v1", "--title", "X (en)", "--attribution", CREDIT,
                                    "--out", str(out), *extra])
    return r, out


def test_only_the_untranslated_sections_and_their_parents_go(tmp_path):
    r, out = run(tmp_path, {2: "*First* is.\n\nSecond ^[note]."})
    assert r.exit_code == 0, r.output
    m = json.loads(out.read_text())
    secs = m["works"][0]["sections"]
    assert [s["section_key"] for s in secs] == ["section-1", "section-2"]
    assert secs[0]["texts"] == [] and secs[1]["parent_key"] == "section-1"
    assert secs[1]["texts"][0]["source_locator"] == "pars / q1"
    assert m["sources"][0]["license_code"] == "CC-BY-4.0"


@pytest.mark.parametrize("texts, titles, why", [
    ({}, None, "missing=[2]"),
    ({2: "*First* is.\n\nSecond ^[note].", 3: "Again."}, None, "unexpected=[3]"),
    ({2: "*First* is."}, None, "block_count:1!=2"),
    ({2: "First is.\n\nSecond ^[note]."}, None, "markdown_block:1"),
    ({2: "*First* is.\n\nSecond ^[note]."}, {"2": "Question 1"}, "title translation for section 1"),
])
def test_refuses_and_writes_nothing(tmp_path, texts, titles, why):
    r, out = run(tmp_path, texts, titles)
    assert r.exit_code != 0 and why in str(r.exception) + r.output and not out.exists()


def test_a_fully_translated_work_is_refused_not_sent_empty():
    done = json.loads(json.dumps(WORK))
    done["sections"][0]["children"][0]["texts"]["en"] = {"content": "Done."}
    with pytest.raises(SystemExit, match="nothing to translate"):
        at.build(done, {}, {}, "en", {}, "x-en-v1", "X")


def test_an_editors_note_is_the_one_allowed_extra(tmp_path):
    r, out = run(tmp_path, {2: "*First* is ^[Editor's note: the print has primus.].\n\nSecond ^[note]."})
    assert r.exit_code == 0, r.output
    assert "1 Editor's note(s) in section(s) 2" in json.loads(out.read_text())["summary"]


def test_provenance_is_merged_into_the_source(tmp_path):
    (tmp_path / "meta.json").write_text(json.dumps({"base_model": "m-1"}))
    r, out = run(tmp_path, {2: "*First* is.\n\nSecond ^[note]."}, None, "--metadata", str(tmp_path / "meta.json"))
    assert r.exit_code == 0, r.output
    meta = json.loads(out.read_text())["sources"][0]["metadata"]
    assert meta["base_model"] == "m-1" and meta["canonical_latin_work_slug"] == "x"


def test_a_curly_apostrophe_editors_note_is_allowed_too(tmp_path):
    r, out = run(tmp_path, {2: "*First* is ^[Editor’s note: the print has primus.].\n\nSecond ^[note]."})
    assert r.exit_code == 0, r.output


def test_metadata_cannot_replace_provenance_or_exempt_the_licence(tmp_path):
    (tmp_path / "meta.json").write_text(json.dumps({"canonical_latin_work_slug": "other"}))
    r, out = run(tmp_path, {2: "*First* is.\n\nSecond ^[note]."}, None, "--metadata", str(tmp_path / "meta.json"))
    assert json.loads(out.read_text())["sources"][0]["metadata"]["canonical_latin_work_slug"] == "x"
    (tmp_path / "meta.json").write_text(json.dumps({"schola_license_exempt": "because"}))
    out.unlink()
    r, out = run(tmp_path, {2: "*First* is.\n\nSecond ^[note]."}, None, "--metadata", str(tmp_path / "meta.json"))
    assert r.exit_code != 0 and not out.exists()


def test_update_work_rides_on_the_batch(tmp_path):
    (tmp_path / "uw.json").write_text(json.dumps({"expected": {"is_complete": False}, "set": {"is_complete": True}}))
    r, out = run(tmp_path, {2: "*First* is.\n\nSecond ^[note]."}, None, "--update-work", str(tmp_path / "uw.json"))
    assert json.loads(out.read_text())["works"][0]["update_work"]["set"] == {"is_complete": True}


def test_a_reviewed_italic_difference_passes_the_cli_and_only_with_its_review(tmp_path):
    latin, english = "*Primum* est.", "First is."  # the print's italic ran across a page break
    r, out = run(tmp_path, {2: f"{english}\n\nSecond ^[note]."})
    assert r.exit_code != 0 and "markdown_block:1" in r.output and not out.exists()
    digest = hashlib.sha256((latin + "\0" + english).encode()).hexdigest()
    (tmp_path / "reviews.json").write_text(json.dumps(
        {"2#1": {"sha256": digest, "note": "The printed italic runs across the page break."}}))
    r, out = run(tmp_path, {2: f"{english}\n\nSecond ^[note]."}, None, "--format-reviews", str(tmp_path / "reviews.json"))
    assert r.exit_code == 0, r.output


def test_provenance_reads_as_every_live_english_source_does(tmp_path):
    # the server reuses a source_key only with identical metadata; live sources say this
    r, out = run(tmp_path, {2: "*First* is.\n\nSecond ^[note]."})
    meta = json.loads(out.read_text())["sources"][0]["metadata"]
    assert meta["paragraph_alignment"] == "one English block per Latin block"


def test_a_latin_editors_note_translated_with_its_label_is_not_an_extra():
    """Banez q. 8 a. 2 (2026-11-27): the Latin's ^[Editor's note: …] rendered
    ^[Nota del editor: …] in the Spanish was counted as a missing note."""
    la = ["Non enim definit Deus in mundo.^[Editor's note: supplied from Rome 1584.]"]
    for es in ("Pues Dios no se define en el mundo.^[Nota del editor: se suple de Roma 1584.]",
               "Pues Dios no se define en el mundo.^[3. Nota del editor: se suple de Roma 1584.]"):
        assert at.structure_errors(la, [es]) == []
    numbered = ["Non enim definit.^[2. Editor's note: the print reads definiit.]"]
    assert at.structure_errors(numbered, ["Pues no define.^[Nota del editor: la impresión dice definiit.]"]) == []
    assert at.editor_notes("^[52. Editor's note: x] ^[Nota del editor: y] ^[note]") == 2


def test_a_source_term_gloss_is_not_extra_italics():
    """Summa Prima Pars, English (2026-12-04): the brief asks for the Latin of
    each technical term in italic brackets, and every section was refused for
    italics the Latin lacks."""
    la = ["Sacra doctrina est *scientia*."]
    assert at.structure_errors(la, ["Sacred doctrine [*sacra doctrina*] is a *science* [*scientia*]."]) == []
    # A gloss is no licence to drop the source's own italics, or to add others.
    assert at.structure_errors(la, ["Sacred doctrine [*sacra doctrina*] is a science."]) != []
    assert at.structure_errors(la, ["*Sacred* doctrine is a *science*."]) != []


def test_non_numeric_translation_files_are_refused(tmp_path):
    tdir = tmp_path / "en"
    tdir.mkdir()
    (tdir / "notes.md").write_text("stray file")
    r, out = run(tmp_path, {2: "*First* is.\n\nSecond ^[note]."})
    assert r.exit_code != 0 and "notes.md" in str(r.exception) + r.output and not out.exists()


def test_source_title_defaults_to_translation_of_work_or_live_source(tmp_path):
    r, out = run(tmp_path, {2: "*First* is.\n\nSecond ^[note]."})
    assert r.exit_code == 0, r.output
    m = json.loads(out.read_text())
    assert m["title"] == "X (en)"
    assert m["sources"][0]["title"] == "English translation of X"
    # Live source title matching source_key wins over the generated default.
    snap = tmp_path / "work-live.json"
    with_live = {**WORK, "sources": [{"source_key": "x-en", "title": "Existing Live Title"}]}
    snap.write_text(json.dumps(with_live))
    out2 = tmp_path / "m2.json"
    r2 = CliRunner().invoke(at.app, [
        str(snap), str(tmp_path / "en"), "--title-translations", str(tmp_path / "titles.json"),
        "--source-key", "x-en", "--source-url", "https://veteranovis.org/x",
        "--batch-slug", "x-en-v2", "--title", "X Part 2 (en)", "--attribution", CREDIT,
        "--out", str(out2),
    ])
    assert r2.exit_code == 0, r2.output
    assert json.loads(out2.read_text())["sources"][0]["title"] == "Existing Live Title"


GREEK = {"slug": "g", "title": "G", "sections": [
    {"id": 7, "title": "Chapter 1", "slug": "chapter-1", "section_type": "caput",
     "texts": {"grc": {"content": "{{16a1}}Πρῶτον δεῖ.\n\nἜστι μὲν οὖν."}}}]}
OWEN = {"source_key": "owen-int-en", "source_url": "https://en.wikisource.org/wiki/On_Interpretation",
        "title": "On Interpretation (O. F. Owen)", "license_code": "public_domain", "license_url": None,
        "rights_basis": "public_domain_life_70", "translator_name": "Octavius Freire Owen",
        "translator_death_year": 1874, "attribution_text": "English translation by O. F. Owen (1853), public domain.",
        "metadata": {"schola_license_exempt": "Owen's 1853 translation, a third party's public-domain text"}}


def run_greek(tmp_path, source, *extra):
    snap, tdir = tmp_path / "work.json", tmp_path / "en"
    snap.write_text(json.dumps(GREEK))
    tdir.mkdir(exist_ok=True)
    (tdir / "7.md").write_text("{{16a1}}We must first.\n\nThose things therefore.")
    (tmp_path / "titles.json").write_text(json.dumps({"titles": {"7": "Chapter 1"}}))
    (tmp_path / "source.json").write_text(json.dumps(source))
    out = tmp_path / "m.json"
    r = CliRunner().invoke(at.app, [str(snap), str(tdir), "--title-translations", str(tmp_path / "titles.json"),
                                    "--source-key", "owen-int-en", "--source-url", OWEN["source_url"],
                                    "--batch-slug", "g-en-v1", "--title", "G (en)", "--out", str(out),
                                    "--source-language", "grc", "--third-party-source", str(tmp_path / "source.json"),
                                    *extra])
    return r, out


def test_a_third_partys_public_domain_translation_of_the_greek_keeps_its_own_licence(tmp_path):
    r, out = run_greek(tmp_path, OWEN)
    assert r.exit_code == 0, r.output
    m = json.loads(out.read_text())
    src, text = m["sources"][0], m["works"][0]["sections"][0]["texts"][0]
    assert (src["license_code"], src["rights_basis"]) == ("public_domain", "public_domain_life_70")
    assert src["metadata"]["paragraph_alignment"] == "one English block per Greek block"
    assert text["license_code"] == "public_domain" and text["attribution_text"] == OWEN["attribution_text"]
    assert "of the live Greek" in m["summary"]


@pytest.mark.parametrize("change, extra, why", [
    ({"metadata": {}}, (), "schola_license_exempt"),
    ({"source_key": "other"}, (), "same source_key"),
    ({}, ("--attribution", CREDIT), "a third party's is in its source record"),
])
def test_a_third_party_source_is_refused_unless_it_says_whose_it_is(tmp_path, change, extra, why):
    r, out = run_greek(tmp_path, {**OWEN, **change}, *extra)
    assert r.exit_code != 0 and why in str(r.exception) + r.output and not out.exists()


def test_our_own_translation_still_needs_the_credit(tmp_path):
    run(tmp_path, {2: "*First* is.\n\nSecond ^[note]."})
    r = CliRunner().invoke(at.app, [str(tmp_path / "work.json"), str(tmp_path / "en"), "--title-translations",
                                    str(tmp_path / "titles.json"), "--source-key", "x-en", "--source-url",
                                    "https://veteranovis.org/x", "--batch-slug", "x-en-v1", "--title", "X",
                                    "--out", str(tmp_path / "m2.json")])
    assert r.exit_code != 0 and "--attribution is required" in str(r.exception) + r.output


def test_a_translation_takes_the_scripture_links_of_its_live_source(tmp_path, monkeypatch):
    live = json.loads(json.dumps(WORK))
    live["sections"][0]["children"][0]["texts"]["la"]["content"] = (
        "*Primum* [[Rom. 5, 12|epistula-ad-romanos:5:12]] est.\n\nSecundum Gen. 1, 1 ^[nota].")
    monkeypatch.setattr(sys.modules[__name__], "WORK", live)
    r, out = run(tmp_path, {2: "*First* Rom. 5:12 is.\n\nSecond Gen. 1:1 ^[note]."})
    assert r.exit_code == 0, r.output
    [text] = json.loads(out.read_text())["works"][0]["sections"][1]["texts"]
    # the live Latin's link is matched; its plain Genesis stays plain in both
    assert text["content"] == "*First* [[Rom. 5:12|epistula-ad-romanos:5:12]] is.\n\nSecond Gen. 1:1 ^[note]."
