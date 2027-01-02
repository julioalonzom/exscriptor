import json
import re

import pytest

from typer.testing import CliRunner

from exscriptor import alignment as al
from exscriptor import ledger as lg
from exscriptor import facsimile
from exscriptor import preflight as pf
from exscriptor import spotcheck

LA = "Primum argumentum est hoc.^[1. Arist.]\n\nSecundum sic procedit."
EN = "The first argument is this.^[1. Arist.]\n\nThe second proceeds thus."


def corpus_lexicon(forms: dict) -> str:
    """A corpus lexicon whose every form two independent sources attest."""
    return json.dumps({"files": [], "forms": forms, "spread": dict.fromkeys(forms, 2)})


@pytest.fixture(autouse=True)
def no_live_text(monkeypatch):
    """Preflight reads the live text an edit replaces (the ratchet); these tests never reach the platform."""
    monkeypatch.setattr(pf, "live_before", lambda manifest, api=None: {})


@pytest.fixture(autouse=True)
def nothing_live(monkeypatch):
    """The completeness gate reads the live work; here nothing is live."""
    monkeypatch.setattr(pf.completeness, "live_works", lambda api=None: {})


@pytest.fixture(autouse=True)
def no_accuracy_checks(request, monkeypatch):
    """These tests are about other gates: their batches owe no independent reading.
    The tests named « spot_check » or « independent_reading » run the real requirement."""
    if not any(k in request.node.name for k in ("spot_check", "independent_reading")):
        monkeypatch.setattr(spotcheck, "needs_scan_check", lambda *a, **k: False)
        monkeypatch.setattr(spotcheck, "translation_findings_for_preflight", lambda *a, **k: ([], {}))


@pytest.fixture(autouse=True)
def corpus_map(tmp_path):
    """Every work sits under the corpus spelling map (an empty one here)."""
    (tmp_path / "spelling-map.tsv").write_text("form\tedition\treason\n")



def text(lang, content, role):
    return {"language": lang, "content": content, "source_key": "ed-1900", "role": role,
            "source_locator": "p. 1", "license_code": "public_domain", "rights_basis": "public_domain_edition"}


def manifest(la=LA, en=EN, summary="Latin and English."):
    texts = [text("la", la, "transcription")] + ([text("en", en, "translation")] if en else [])
    return {"title": "X", "summary": summary,
            "works": [{"original_language": "la", "sections": [{"section_key": "q1", "title": "De Deo",
                                                                 "texts": texts}]}]}


def make_work(tmp_path, m):
    wd = tmp_path / "work"
    (wd / "manifests").mkdir(parents=True, exist_ok=True)
    path = wd / "manifests" / "x-v1.json"
    path.write_text(json.dumps(m, ensure_ascii=False))
    return wd, path


def test_latin_only_clean_manifest_passes_and_binds_hash(tmp_path, monkeypatch):
    monkeypatch.setattr(pf.validate, "gate_server_validate", lambda m, **k: ([], {"valid": True, "errors": 0, "warnings": 0, "screen_findings": 0}))
    wd, path = make_work(tmp_path, manifest(en=None))
    lex = tmp_path / "lex.json"
    lex.write_text(corpus_lexicon(dict.fromkeys(["primum", "argumentum", "arist", "secundum", "procedit"], 9)))
    r = CliRunner().invoke(pf.app, [str(path)])
    assert r.exit_code == 0, r.output
    # Passing without --lexicon is not stageable: the misreadings screen never ran.
    assert "misreadings screen did not run" in pf.verify(path)
    r = CliRunner().invoke(pf.app, [str(path), "--lexicon", str(lex)])
    assert r.exit_code == 0, r.output
    assert pf.verify(path) is None
    path.write_text(path.read_text() + " ")
    assert "changed" in pf.verify(path)


def test_each_gate_catches_its_defect(tmp_path):
    bad = manifest(la="Primum ⟦?⟧ argumentum est quòd hoc.^[1. Arist.]\n\nsecundum sic procedit",
                   summary="Some sites need human review.")
    rep = pf.run(make_work(tmp_path, bad)[1], work_dir=tmp_path / "work")
    failed = {g for g, v in rep["gates"].items() if not v["passed"]}
    assert {"residue", "orthography", "seams", "alignment"} <= failed


def test_handoff_is_role_neutral_and_mixed_case_romans_are_caught(tmp_path):
    m = manifest(la="Caput vIII et lib. XLIv.", en=None,
                 summary="Left for the maintainer.")
    findings = pf.gate_residue(m)
    assert any("2 × mixed-case roman numeral" in f and "vIII" in f for f in findings)
    assert any("hands work to a person" in f for f in findings)
    assert pf._mixed_case_romans("Mix et Vi et Ii et VIII et viii manent.") == []


def test_parent_section_lead_in_passes_seams_gate_while_leaf_fails():
    m = {
        "works": [{
            "slug": "w",
            "sections": [
                {"section_key": "caput-8", "parent_key": None, "slug": "caput-8",
                 "texts": [{"language": "la", "content": "Respondeo. His praemissis,"}]},
                {"section_key": "caput-8-p1", "parent_key": "caput-8", "slug": "paragraphus-1",
                 "texts": [{"language": "la", "content": "Primum argumentum solvitur."}]},
            ],
        }],
    }
    assert pf.gate_seams(m) == []
    # Without the child section, the trailing comma is still caught.
    m["works"][0]["sections"] = m["works"][0]["sections"][:1]
    assert any("TAIL-TERMINAL" in f for f in pf.gate_seams(m))


def test_edit_batch_is_not_blocked_by_work_wide_long_s_debt(tmp_path):
    """Issue #39: an edit-only batch patches live sections and must not be blocked on
    untouched diplomatic pages or legacy decisions.tsv rows."""
    wd = tmp_path / "work"
    (wd / "diplomatic").mkdir(parents=True)
    (wd / "manifests").mkdir()
    (wd / "work.json").write_text(json.dumps({
        "page_files": {"print": "old", "dir": "diplomatic"},
        "pages": {"first": 1, "last": 1},
    }))
    # Untouched diplomatic page with all-s (would normally fail gate_long_s_decisions without lexicon)
    (wd / "diplomatic" / "pg-001.md").write_text("Hoc eſt textus qui habet multos defectus.\n")
    edit_manifest = {
        "title": "Fix typo",
        "summary": "Correct one word.",
        "works": [{
            "slug": "w",
            "import_mode": "edit",
            "operations": [{
                "op": "put_text",
                "section_id": 12,
                "language": "la",
                "content": "Textus emendatus est.",
                "expected_text_id": 7,
            }],
        }],
    }
    mp = wd / "manifests" / "fix-v1.json"
    mp.write_text(json.dumps(edit_manifest))
    rep = pf.run(mp, work_dir=wd)
    assert rep["gates"]["long-s"]["passed"]
    assert rep["gates"]["long-s-swap"]["passed"]
    assert rep["gates"]["omission"]["passed"]
    assert rep["passed"]


def test_facsimile_start_missing_ocr_names_public_shared_ocr_command():
    m = manifest(en=None)
    m["works"][0]["facsimile"] = [{"filename": "pg-1.jpg", "section_path": "q1", "sequence": 0, "text_offset": 0}]
    found = pf.gate_facsimile_start(m, None)
    assert len(found) == 1 and "exscriptor.shared ocr" in found[0] and "--engine tesseract" in found[0]


def test_print_reads_matches_guillemets_converted_to_english_quotes():
    """English house quotes converts «…» to “…” inside editor's notes; gate_print_reads must not
    contradict gate_quotes on the same note (pc-2026-11-25-2)."""
    m = manifest(
        la="Textus.^[Editor's note: the print reads «verbum»; read verbum.]",
        en='Text.^[Editor\'s note: the print reads “verbum”; read verbum.]',
    )
    assert pf.gate_quotes(m) == []
    assert pf.gate_print_reads(m) == []


def test_alignment_gate_accepts_multiple_source_language_reports_for_one_target(tmp_path):
    """Multi-work edit batch pairing la->en and es->en reports under one target language (pc-2026-11-15-1)."""
    m = {
        "works": [
            {"slug": "w-la", "sections": [{"section_key": "s1", "texts": [
                {"language": "la", "role": "transcription", "content": "Primum est."},
                {"language": "en", "role": "translation", "content": "First is."},
            ]}]},
            {"slug": "w-es", "sections": [{"section_key": "s2", "texts": [
                {"language": "es", "role": "transcription", "content": "Primero es."},
                {"language": "en", "role": "translation", "content": "First is."},
            ]}]},
        ]
    }
    def make_report(src_lang):
        pairs = {k: v for k, v in al.pairs_by_section(m, src_lang, "en").items() if v[0]}
        secs = al.screen(pairs)
        for sec in secs.values():
            for f in sec["flags"]:
                f["disposition"] = {"verdict": "aligned", "note": f"block {f['index']}: both texts read, exact match throughout"}
        return {"source_language": src_lang, "target": "en", "sections": secs}

    r_la = tmp_path / "la-en.json"
    r_es = tmp_path / "es-en.json"
    r_la.write_text(json.dumps(make_report("la")))
    r_es.write_text(json.dumps(make_report("es")))
    assert pf.gate_alignment(m, [r_la, r_es], []) == []
    # The second report for target='en' must not overwrite and hide a failure in the first.
    r_la.write_text(json.dumps({"source_language": "la", "target": "en", "sections": {}}))
    assert pf.gate_alignment(m, [r_la, r_es], []) != []


def test_main_prints_non_string_site_reader_values_without_crashing(tmp_path, monkeypatch):
    wd, path = make_work(tmp_path, manifest(en=None))
    fake_rep = {
        "passed": False,
        "sha256": "0" * 64,
        "gates": {"misreadings": {
            "passed": False,
            "findings": ["fooo: once"],
            "waived": [],
            "site_reader_read": {"fooo": [("r1", ("bar", "baz"))]},
        }},
        "info": {},
    }
    monkeypatch.setattr(pf, "run", lambda *a, **k: fake_rep)
    r = CliRunner().invoke(pf.app, [str(path), "--work-dir", str(wd)])
    assert r.exit_code == 1 and "site reader read 'fooo'" in r.output


def test_duplicate_pages_catches_copied_neighbor_and_offset_block_without_false_positives(tmp_path):
    """Issue #2: a page file copying another page's text (adjacent or offset-6 block like
    scotus-academicus-t9) is flagged; distinct pages and short/blank pages stay clean."""
    wd = tmp_path / "work"
    (wd / "edition").mkdir(parents=True)
    body = " ".join(f"verbum{chr(97 + i % 26)}{chr(97 + i // 26)}" for i in range(60))
    other = " ".join(f"alterum{chr(97 + i % 26)}{chr(97 + i // 26)}" for i in range(60))
    (wd / "edition" / "pg-202.md").write_text(body + ".\n")
    (wd / "edition" / "pg-203.md").write_text(other + ".\n")
    (wd / "edition" / "pg-204.md").write_text("Titulus brevis.\n")  # short page skipped
    assert pf.duplicate_pages(wd) == []
    # Offset copy (pg-208 copying pg-202)
    (wd / "edition" / "pg-208.md").write_text(body + ".\n")
    hits = pf.duplicate_pages(wd)
    assert len(hits) == 1 and "pg-208.md duplicates" in hits[0] and "pg-202.md" in hits[0]


def test_preflight_scan_checks_workspace_without_manifest_and_marks_manifest_gates_skipped(tmp_path):
    """Issue #3: preflight --scan checks assembled sections and page files without staging."""
    wd = tmp_path / "work"
    (wd / "assembled").mkdir(parents=True)
    (wd / "assembled" / "q1.md").write_text("Primum argumentum est hoc.\n")
    r_ok = CliRunner().invoke(pf.app, [str(wd), "--scan", "--json"])
    assert r_ok.exit_code == 0, r_ok.output
    rep = json.loads(r_ok.output)
    assert rep["passed"] and rep["scan"] is True and rep["sections_scanned"] == 1
    assert rep["gates"]["facsimile"].get("skipped")
    # Introduce a seam defect and re-scan: fails without needing a manifest.
    (wd / "assembled" / "q1.md").write_text("Primum argumentum est hoc\n\nsecundum continuat.\n")
    r_bad = CliRunner().invoke(pf.app, [str(wd), "--scan", "--json"])
    assert r_bad.exit_code == 1
    assert not json.loads(r_bad.output)["gates"]["seams"]["passed"]


def test_parity_and_alignment_gate(tmp_path):
    wd, path = make_work(tmp_path, manifest(en=EN.replace("^[1. Arist.]", "")))
    rep = pf.run(path, work_dir=wd)
    assert not rep["gates"]["parity"]["passed"]
    wd, path = make_work(tmp_path / "b", manifest())
    rep = pf.run(path, work_dir=wd)
    assert "no alignment report" in rep["gates"]["alignment"]["findings"][0]
    m = json.loads(path.read_text())
    pairs = al.pairs_by_section(m, "la", "en")
    sections = al.screen(pairs)
    for f in sections["q1"]["flags"]:
        f["disposition"] = {"verdict": "aligned", "note": f"block {f['index']}: both texts read, same argument throughout"}
    (wd / "alignment").mkdir()
    (wd / "alignment" / "x-v1.json").write_text(json.dumps({"target": "en", "sections": sections}))
    assert pf.run(path, work_dir=wd)["passed"]


def test_ledger_gate_and_waivers(tmp_path):
    wd, path = make_work(tmp_path, manifest(en=None))
    lg.save([lg.normalize({"id": "a", "unit": "q1", "category": "misreading", "quoted": "x",
                           "issue": "y"})], wd / "ledger.jsonl")
    rep = pf.run(path, work_dir=wd)
    assert not rep["gates"]["ledger"]["passed"]
    finding = rep["gates"]["ledger"]["findings"][0]
    (wd / "preflight-waivers.json").write_text(json.dumps(
        [{"gate": "ledger", "finding": finding, "reason": "tracked in another batch"}]))
    rep = pf.run(path, work_dir=wd)
    assert rep["gates"]["ledger"]["passed"] and rep["gates"]["ledger"]["waived"]


def test_a_seam_waiver_holds_when_its_block_number_shifts(tmp_path):
    m = manifest(en=None)
    m["works"][0]["sections"][0]["texts"][0]["content"] = "Textus primus est.\n\nsed continuatio sequitur."
    wd, path = make_work(tmp_path, m)
    [finding] = pf.run(path, work_dir=wd)["gates"]["seams"]["findings"]
    assert " block 2:" in finding
    (wd / "preflight-waivers.json").write_text(json.dumps(
        [{"gate": "seams", "finding": finding.replace(" block 2:", " block 3:"), "reason": "the print's own"}]))
    assert pf.run(path, work_dir=wd)["gates"]["seams"]["passed"]


def test_residue_finds_a_drop_cap_read_with_its_small_capital(tmp_path):
    m = manifest(en=None)
    m["works"][0]["sections"][0]["texts"][0]["content"] = ("DIco 1º. Absolvendus est.\n\nIIae partis quaestio est.\n\n"
                                                           "^[*Q. 11.*] *DIco*: Iure naturali prohibetur.")
    wd, path = make_work(tmp_path, m)
    [f] = pf.run(path, work_dir=wd)["gates"]["residue"]["findings"]
    assert "2 × drop cap read with its small capital near 'DIco" in f


def test_default_work_dir(tmp_path):
    assert pf.default_work_dir(tmp_path / "w" / "manifests" / "m.json") == (tmp_path / "w").resolve()


def test_original_text_in_another_language_needs_no_alignment(tmp_path):
    m = manifest(en=None)
    m["works"][0]["sections"][0]["texts"] = [text("es", "Introducción del editor.", "original")]
    wd, path = make_work(tmp_path, m)
    assert pf.run(path, work_dir=wd)["gates"]["alignment"]["passed"]


def test_a_correction_of_the_source_language_needs_no_alignment(tmp_path):
    m = {"title": "X", "summary": "Notes closed.", "works": [{"import_mode": "edit", "slug": "w", "operations": [
        {"op": "put_text", "section_id": 1, "language": "la", "content": LA, "expected_text_id": 5,
         "source_key": "fix", "role": "correction"}]}]}
    wd, path = make_work(tmp_path, m)
    assert pf.run(path, work_dir=wd)["gates"]["alignment"]["passed"]


def test_a_correction_of_an_original_in_another_language_declares_its_role(tmp_path):
    """The open Greek of Aristotle mended beside its Latin is an original, not a translation: role transcription."""
    def edit(**extra):
        return {"title": "X", "summary": "Notes closed.", "works": [{"import_mode": "edit", "slug": "w", "operations": [
            {"op": "put_text", "section_id": 1, "language": "grc", "content": "Ἡ περὶ φύσεως ἐπιστήμη.", "expected_text_id": 5, **extra}]}]}
    wd, path = make_work(tmp_path, edit(role="transcription"))
    assert pf.run(path, work_dir=wd)["gates"]["alignment"]["passed"]


def test_residue_refuses_a_workers_label():
    edit = lambda s: {"sections": [{"section_key": "s1", "texts": [{"language": "en", "content": s}]}]}
    [f] = pf.gate_residue(edit("=== LATIN\nIdemque patet.\n\n=== ENGLISH\nThe same is clear."))
    assert "2 × worker's label" in f
    assert pf.gate_residue(edit("The same is clear.\n\n===\n\nHeading\n===")) == []


def test_residue_refuses_a_quotation_mark_inside_a_line():
    edit = lambda s: {"sections": [{"section_key": "s1", "texts": [{"language": "la", "content": s}]}]}
    [f] = pf.gate_residue(edit("Aut qui > putat fidem, > *non* esse donum."))
    assert "2 × quotation mark" in f
    assert pf.gate_residue(edit("> Aut qui\n> putat fidem: quia a + b > a.")) == []


def test_residue_refuses_unclosed_doubled_and_nested_notes(tmp_path):
    ok = "Verba^[46. Verba Hugonis … censeas. [Editor's note: the print reads *Quiquid*; read *Quidquid*.]] sunt."
    assert pf.note_defects(ok) == []
    assert [k for k, _ in pf.note_defects("a^[1. b")] == ["unclosed"]
    assert [k for k, _ in pf.note_defects("a^[^[1. b]]")] == ["doubled"]
    assert [k for k, _ in pf.note_defects("a^[1. b^[2. Editor's note: c.] d]")] == ["nested"]
    assert [k for k, _ in pf.note_defects("est,^ [*S. Thomas.*] et")] == ["spaced ('^ [' must be '^[')"]
    nested = manifest(la=LA.replace("Arist.]", "Arist.^[Editor's note: x.]]"), en=None)
    rep = pf.run(make_work(tmp_path, nested)[1], work_dir=tmp_path / "work")
    assert "nested inline note" in " ".join(rep["gates"]["residue"]["findings"])


def test_residue_refuses_a_note_left_cut_at_the_page_foot(tmp_path):
    cases = {"Arist. habet ap-]": "note cut mid-word",
             "Arist. ap. [Editor's note: print ends the note here; no continuation follows.]]": "unfinished note"}
    for i, (bad, label) in enumerate(cases.items()):
        m = manifest(la=LA.replace("Arist.]", bad), en=None)
        rep = pf.run(make_work(tmp_path / str(i), m)[1], work_dir=tmp_path / str(i) / "work")
        assert label in " ".join(rep["gates"]["residue"]["findings"])


def test_residue_tells_the_numeral_thirty_from_a_placeholder():
    from exscriptor.preflight import RESIDUE
    rx = RESIDUE["todo"]
    assert not rx.search("XXX. Ad hoc breviter dicitur")
    assert not rx.search("ut supra^[Qu. XXX, art. 3.] dictum est")
    assert not rx.search("Scripturae, *Proverb.* XXX^[Vers. 4.]: *Quod nomen eius")
    assert not rx.search("ut habes in XXX Distinctione Primi")
    assert not rx.search("as you have in the XXX Distinction of the First Book")
    # a Roman numeral in a citation (Latin disputation or article numbers), not a placeholder
    assert not rx.search("Praesertim quia disputatione XXX dixisse me recordor")
    assert not rx.search("quod disputat. XXIX et XXX constituimus inter concursum")
    # a citation set tight and then linked: the stop after it gave way to the link's bar (Molina, 2026-12-13)
    assert not rx.search("quam regius Propheta, [[Psalm.XXX|psalmi:caput.30]], illis verbis postulabat")
    assert rx.search("Dixit XXX et constituit")
    assert not rx.search("Psalmo XXX ait regius Propheta")
    assert not rx.search("in Psalmi XXX versu 4")
    assert not rx.search("como tienes en la Distinción XXX del Primero")
    assert not rx.search("*Contra Gentiles*, chapters XXX and LV, and in")
    assert not rx.search("fue discutido en la cuestión XXX aquí")
    assert rx.search("the reading here is XXX until checked")
    assert rx.search("XXX")
    assert rx.search("TODO: fix")
    assert rx.search("TODO fix the gloss") and rx.search("text. TODO")
    assert not rx.search("**104. LA TEOLOGÍA USA DE TODO GÉNERO DE ARGUMENTOS.**")
    assert not rx.search("**TODO EL MUNDO**")


def test_one_alignment_report_per_translated_language(tmp_path):
    wd, path = make_work(tmp_path, manifest())
    m = json.loads(path.read_text())
    # a second translation of the same section
    for sec in m["works"][0]["sections"]:
        en = [t for t in sec["texts"] if t["language"] == "en"]
        if en:
            sec["texts"].append(dict(en[0], language="es"))
    path.write_text(json.dumps(m))
    (wd / "alignment").mkdir()
    for lang in ("en", "es"):
        sections = al.screen(al.pairs_by_section(m, "la", lang))
        for s in sections.values():
            for f in s["flags"]:
                f["disposition"] = {"verdict": "aligned", "note": f"block {f['index']}: both texts read, same argument throughout"}
        (wd / "alignment" / f"x-v1.{lang}.json").write_text(
            json.dumps({"target": lang, "sections": sections}))
        if lang == "en":
            rep = pf.run(path, work_dir=wd)
            assert "no alignment report for it" in rep["gates"]["alignment"]["findings"][0]
    assert pf.run(path, work_dir=wd)["passed"]


def test_residue_finds_stray_asterisks_not_markup():
    from exscriptor.preflight import RESIDUE
    rx = RESIDUE["stray asterisk"]
    for bad in ("pues «sacra doctrina» ** se toma", "intelligentem? - *^[Num. 71.] *Sit*",
                "ad propositum **^[Cf. num. XXXI.]", "*Fourth, * he derives", "que «simpliciter» * * determina"):
        assert rx.search(bad), bad
    for good in ("**Ad primum** quod", "*Sent.*^[Cf.]", "the *fourth* point", "* a list item",
                 "ly *sacra doctrina* sumitur", "**QUAESTIO XVI**"):
        assert not rx.search(good), good


def test_page_check_finds_a_doubled_reference_mark_in_zoned_pages():
    from exscriptor.check_markers import check_page, markup_issues
    assert any("stray asterisk" in i for i in markup_issues("rationis *[*1] et", "pg", apparatus_keys=True))
    assert not any("stray asterisk" in i for i in markup_issues("rationis[*1] et *quod*[*2]", "pg",
                                                                apparatus_keys=True))
    assert not any("stray asterisk" in i for i in check_page("<<<AUTHOR>>>\nTextus[*1].\n"
                                                             "<<<AUTHOR-MARGINALIA>>>\n*1 Cf.\n", "pg"))


P1 = "1. Primum argumentum est quod omnis scientia habet obiectum suum proprium et adaequatum."
P2 = "2. Secundo arguitur quia metaphysica considerat ens in quantum ens et eius passiones."
P3 = "1. Explicata ratione obiecti dicendum est de passionibus entis in communi et in particulari."
P4 = "2. Ratio dubitandi est quia ut aliqua sit vera proprietas quatuor conditiones requirit."


def two_sections(s1, s2):
    m = manifest(en=None)
    sec = m["works"][0]["sections"][0]
    sec2 = json.loads(json.dumps(sec))
    sec["section_key"], sec["texts"][0]["content"] = "s1", s1
    sec2["section_key"], sec2["texts"][0]["content"] = "s2", s2
    sec2["title"] = "Utrum ens habeat passiones"
    m["works"][0]["sections"].append(sec2)
    return m


def test_duplicates_catch_a_section_that_carries_its_neighbour():
    good = two_sections(f"{P1}\n\n{P2}", f"{P3}\n\n{P4}")
    assert pf.gate_duplicates(good) == []
    bad = two_sections(f"{P1}\n\n{P2}", f"{P1}\n\n{P2}\n\n{P3}\n\n{P4}")
    found = pf.gate_duplicates(bad)
    assert len(found) == 2 and "repeats s1 block 1" in found[0]


def test_a_duplicate_reads_the_same_before_and_after_its_citations_are_linked():
    # A link batch is passed for what its live text already had only if the finding is worded the same.
    plain = "S. Th. I-II, q. 64, a. 1, 2, 3; De Virt. q. 1, a. 13; Quodl. VI, a. 10; In Eth. II, lect. 6."
    linked = plain.replace("S. Th. I-II, q. 64, a. 1", "[[S. Th. I-II, q. 64, a. 1|summa-theologiae-prima-secundae:pars.i-ii/quaestio.64/articulus.1]]")
    before = pf.gate_duplicates(two_sections(f"{plain}\n\n{P1}", f"{plain}\n\n{P2}"))
    assert len(before) == 1 and before == pf.gate_duplicates(two_sections(f"{linked}\n\n{P1}", f"{linked}\n\n{P2}"))


def test_source_order_passes_the_source_and_fails_each_defect():
    flow = ["DISPUTATIO III", P1, P2, "SECTIO II Utrum ens habeat passiones", "Solvuntur argumenta", P3, P4]
    assert pf.gate_source_order(two_sections(f"{P1}\n\n{P2}", f"### Solvuntur argumenta\n\n{P3}\n\n{P4}"), flow) == []
    dropped = pf.gate_source_order(two_sections(f"{P1}\n\n{P2}", f"{P3}\n\n{P4}"), flow)
    assert dropped == ["source paragraph 5 missing before s2 block 1: 'Solvuntur argumenta'"]
    dup = pf.gate_source_order(two_sections(f"{P1}\n\n{P2}", f"{P1}\n\n{P2}\n\n{P3}\n\n{P4}"), flow)
    assert any("repeats source paragraph 2" in f for f in dup)
    swapped = pf.gate_source_order(two_sections(f"{P1}\n\n{P2}", f"{P4}\n\n{P3}"), flow)
    assert any("out of order" in f for f in swapped)
    missing = pf.gate_source_order(two_sections(P1, f"### Solvuntur argumenta\n\n{P3}\n\n{P4}"), flow)
    assert missing == [f"source paragraph 3 missing before s2 block 2: {P2[:70]!r}"]
    foreign = pf.gate_source_order(two_sections(f"{P1}\n\n{P2}", "Hoc non est in fonte neque in libro ullo."), flow)
    assert any("not in the source" in f for f in foreign)


def test_source_order_checks_an_edit_batch_text_by_text():
    flow = [P1, P2, P3, P4]
    edit = {"works": [{"slug": "w", "import_mode": "edit", "operations": [
        {"op": "put_text", "section_id": 1, "language": "la", "content": P1},
        {"op": "put_text", "section_id": 3, "language": "la", "content": f"{P4}"}]}]}
    assert pf.gate_source_order(edit, flow) == []
    edit["works"][0]["operations"][1]["content"] = f"{P3}\n\n{P1}"
    assert any("repeats source paragraph 1" in f for f in pf.gate_source_order(edit, flow))
    edit["works"][0]["operations"][1]["content"] = f"{P2}\n\n{P4}"
    assert pf.gate_source_order(edit, flow) == [f"source paragraph 3 missing before section-3 block 2: {P3[:70]!r}"]


def test_source_order_tolerates_a_reading_corrected_in_the_opening_words():
    flow = [P1, P2]
    fixed = P2.replace("Secundo arguitur", "Secundo arguitur etiam")
    assert pf.gate_source_order(two_sections(P1, fixed), flow) == []


def test_source_order_runs_from_the_work_dir(tmp_path):
    wd, path = make_work(tmp_path, two_sections(f"{P1}\n\n{P2}", f"{P1}\n\n{P3}\n\n{P4}"))
    (wd / "source-flow").mkdir()
    (wd / "source-flow" / "01-d03.txt").write_text("\n".join([P1, P2, P3, P4]))
    rep = pf.run(path, work_dir=wd)
    assert not rep["gates"]["source-order"]["passed"]
    assert not rep["gates"]["duplicates"]["passed"]


def test_residue_finds_an_italic_numeral():
    assert pf.RESIDUE["italic numeral"].search("1*. Ratio dubitandi pro utraque parte*.— Ex dictis")
    assert pf.RESIDUE["italic numeral"].search("*27.* Ad argumenta")
    assert not pf.RESIDUE["italic numeral"].search("1. *Ratio dubitandi*.— Ex dictis")


def test_residue_finds_a_space_before_punctuation_in_latin_only():
    rx = pf.SPACE_BEFORE
    assert rx.search("sine causa ; tum") and rx.search("de Trinit , c. 4")
    assert rx.search("q. 18^[Cf. Problems.] , inquit")
    assert not rx.search("sine causa; tum « ; » ( , )")
    m = two_sections("Sine causa ; tum etiam quia.", "Ita est.")
    assert any("space before punctuation" in f for f in pf.gate_residue(m))
    m["works"][0]["sections"][0]["texts"][0]["language"] = "fr"
    assert pf.gate_residue(m) == []


def test_source_order_checks_companion_batches_as_one(tmp_path):
    flow = [P1, "DISPUTATIO III", P2, P3, P4]
    main = two_sections(P1, f"{P3}\n\n{P4}")
    main["works"][0]["sections"].insert(1, {"section_key": "d3", "section_type": "disputatio",
                                            "title": "De passionibus entis", "texts": []})
    append = manifest(en=None)
    sec = append["works"][0]["sections"][0]
    sec["section_key"], sec["texts"][0]["content"] = "d3", P2
    assert pf.gate_source_order(main, flow)            # P2 missing on its own
    assert pf.gate_source_order(pf.with_companions(main, [append]), flow) == []
    assert pf.gate_source_order(pf.with_companions(append, [main]), flow) == []
    wd, path = make_work(tmp_path, main)
    (wd / "source-flow").mkdir()
    (wd / "source-flow" / "01-d03.txt").write_text("\n".join(flow))
    other = wd / "manifests" / "append.json"
    other.write_text(json.dumps(append))
    rep = pf.run(path, work_dir=wd, companions=[other])
    assert rep["gates"]["source-order"]["passed"] and "append.json" in rep["companions"]


def test_facsimile_gate_finds_a_step_back_and_a_gap():
    def row(path, seq, page, off):
        return {"filename": f"pg-{page}.jpg", "section_path": path, "sequence": seq,
                "page_label": f"p. {page}", "text_offset": off}
    good = {"works": [{"facsimile": [row("d/s1", 0, 2, 0), row("d/s1", 1, 3, 900),
                                     row("d/s2", 0, 3, 0), row("d/s2", 1, 4, 700)]}]}
    assert pf.gate_facsimile(good) == []
    bad = {"works": [{"facsimile": [row("d/s1", 0, 2, 0), row("d/s1", 1, 4, 300), row("d/s1", 2, 7, 200),
                                    row("d/s2", 0, 5, 0)]}]}
    found = pf.gate_facsimile(bad)
    assert "d/s1 p. 4: no row for p. 3" in found
    assert "d/s1 p. 7: offset 200 before the previous page's 300" in found
    assert "d/s1 p. 7: no row for p. 5-6" in found
    assert "d/s2 p. 5: page 5 after page 7 in reading order" in found
    two_vols = {"works": [{"facsimile": [row("d/s1", 0, 708, 0), row("d/s2", 0, 709, 0),
                                         dict(row("d/s3", 0, 7, 0), page_label="t. II, p. 1"),
                                         dict(row("d/s3", 1, 8, 500), page_label="t. II, p. 2")]}]}
    assert pf.gate_facsimile(two_vols) == []
    late = {"works": [{"facsimile": [row("d/s1", 0, 2, 0), row("d/s2", 0, 3, 50)]}]}
    assert pf.gate_facsimile(late) == ["d/s2 p. 3: the section's first page starts at offset 50: its opening is on no page"]


def test_facsimile_gate_leaves_blank_leaves_out(tmp_path):
    """A blank page is no page of the work: its row is refused, and the gap it
    leaves is not (Billot 1907: pp. 2 and 8 shadowed pp. 1 and 7 in the reader)."""
    def row(path, seq, leaf, page, off):
        return {"filename": f"pg-{leaf:03d}.jpg", "section_path": path, "sequence": seq,
                "page_label": f"p. {page}", "text_offset": off}
    (tmp_path / "edition").mkdir()
    for leaf, text in [(183, "DE IMMUTABILITATE"), (184, "<!-- notes: blank -->\n"), (185, "Prooemium")]:
        (tmp_path / "edition" / f"pg-{leaf:03d}.md").write_text(text)
    blank = pf.blank_leaves(tmp_path)
    assert blank == {"pg-184"}
    # a verso with only an owner's mark, in a layer the assembly dropped, is blank too
    (tmp_path / "edition/pg-186.md").write_text("<<<MARKS>>>\nex libris\n<<<END MARKS>>>\n")
    assert "pg-186" not in pf.blank_leaves(tmp_path)
    (tmp_path / "assembled").mkdir()
    (tmp_path / "assembled/ASSEMBLY.json").write_text('{"drop_layers": ["MARKS"]}')
    assert pf.blank_leaves(tmp_path) == {"pg-184", "pg-186"}
    (tmp_path / "edition/pg-186.md").unlink()
    (tmp_path / "edition/pg-187.md").write_text("<<<PLATES>>>\n⟪OMITTED: engraved plate⟫\n<<<END PLATES>>>\n")
    assert "pg-187" in pf.blank_leaves(tmp_path)
    (tmp_path / "edition/pg-187.md").unlink()
    without = {"works": [{"facsimile": [row("d/s1", 0, 183, 1, 0), row("d/s2", 0, 185, 3, 0)]}]}
    assert pf.gate_facsimile(without, blank) == []
    assert pf.gate_facsimile(without) == ["d/s2 p. 3: no row for p. 2"]
    padded = {"works": [{"facsimile": [row("d/s1", 0, 183, 1, 0), row("d/s1", 1, 184, 2, 0),
                                       row("d/s2", 0, 185, 3, 0)]}]}
    assert pf.gate_facsimile(padded, blank) == [
        "d/s1 p. 2: pg-184.jpg is a blank leaf: leave it out of the facsimile"]


def test_title_page_gate_keeps_the_title_page_out_of_the_body():
    m = two_sections(f"{P1}\n\n{P2}", f"{P3}\n\n{P4}")
    assert pf.gate_title_page(m) == []
    m["works"][0]["sections"][0].update(section_key="titulus", title="Title page")
    assert pf.gate_title_page(m) == [
        "titulus: a title-page section. The title page is front matter, not the work's body: "
        "drop it (its edition, place and year belong in the source record)"]


def test_guillemets_gate_finds_a_repetition_mark():
    m = two_sections(f"{P1}\n\nAit: « Prima linea,\n\n« secunda ».", f"{P3}\n\n{P4}")
    assert pf.gate_guillemets(m) == []
    m = two_sections(f"{P1}\n\nAit: « Prima linea, « secunda ».", f"{P3}\n\n{P4}")
    [f] = pf.gate_guillemets(m)
    assert f.startswith("s1 [la]: unbalanced guillemets (line 3)")


def test_facsimile_start_gate_finds_a_section_filed_a_leaf_early():
    m = two_sections(f"{P1}\n\n{P2}", f"{P3}\n\n{P4}")
    def rows(first):
        return [{"filename": "pg-1.jpg", "section_path": "d/s1", "sequence": 0, "page_label": "p. 1", "text_offset": 0},
                {"filename": first, "section_path": "d/s2", "sequence": 0, "page_label": "p. 2", "text_offset": 0},
                {"filename": "pg-3.jpg", "section_path": "d/s2", "sequence": 1, "page_label": "p. 3", "text_offset": 90}]
    # the print's OCR: long s read as f, a column per key, a stray running head
    ocr = {"pg-1-c1.jpg": P1.replace("s", "f"), "pg-1-c2.jpg": P2,
           "pg-2-c1.jpg": "12 Difput. III", "pg-2-c2.jpg": "SECTIO II Utrum ens habeat paffiones " + P3,
           "pg-3-c1.jpg": P4, "pg-3-c2.jpg": "Tertio arguitur quod nihil horum probat intentum."}
    m["works"][0]["facsimile"] = rows("pg-2.jpg")
    assert pf.gate_facsimile_start(m, ocr) == []
    m["works"][0]["facsimile"] = rows("pg-1.jpg")
    found = pf.gate_facsimile_start(m, ocr)
    assert len(found) == 1 and found[0].startswith("d/s2: opening not found on its first leaf pg-1.jpg")
    assert pf.gate_facsimile_start(m, None) and pf.gate_facsimile_start({"works": [{}]}, None) == []
    # bilingual: the probe is the source language's text, whatever order the texts come in
    m["works"][0]["facsimile"] = rows("pg-2.jpg")
    for sec in m["works"][0]["sections"]:
        sec["texts"].append(text("en", "Whether being has properties, and how they are known to us by reason", "translation"))
    assert pf.gate_facsimile_start(m, ocr, "la") == []


def test_facsimile_start_takes_the_page_files_over_the_ocr(tmp_path):
    m = two_sections(f"{P1}\n\n{P2}", f"{P3}\n\n{P4}")
    m["works"][0]["facsimile"] = [
        {"filename": "pg-1.jpg", "section_path": "d/s1", "sequence": 0, "page_label": "p. 1", "text_offset": 0},
        {"filename": "pg-1.jpg", "section_path": "d/s2", "sequence": 0, "page_label": "p. 1", "text_offset": 0},
        {"filename": "pg-2.jpg", "section_path": "d/s2", "sequence": 1, "page_label": "p. 2", "text_offset": 0}]
    ocr = {"pg-1.jpg": "noise", "pg-2.jpg": "noise"}     # an OCR that matches nothing
    (tmp_path / "pg-1.md").write_text(f"{P1}\n\n{P2}\n\n**SECTIO II**\n\n{P3}")
    (tmp_path / "pg-2.md").write_text(P4)
    assert pf.gate_facsimile_start(m, ocr, "la", tmp_path) == []      # each opening is on its page file
    (tmp_path / "pg-1.md").write_text(f"{P1}\n\n{P2}")
    (tmp_path / "pg-2.md").write_text(f"**SECTIO II**\n\n{P3}\n\n{P4}")
    [f] = pf.gate_facsimile_start(m, ocr, "la", tmp_path)
    assert f.startswith("d/s2: filed a leaf early: its opening is on pg-2.jpg") and "--fix" in f


def test_preflight_facsimile_gate_catches_missing_sha256_and_bad_paths_and_missing_manifest(tmp_path):
    from typer.testing import CliRunner
    m = manifest()
    m["works"][0]["facsimile"] = [
        {"filename": "pg-001.jpg", "section_path": "q1", "sequence": 0, "page_label": "p. 1", "text_offset": 0},
    ]
    wd, path = make_work(tmp_path, m)
    rep = pf.run(path, work_dir=wd)
    fac_findings = rep["gates"]["facsimile"]["findings"]
    assert any("without sha256" in f for f in fac_findings)
    r = CliRunner().invoke(pf.app, [str(tmp_path / "missing.json")])
    assert r.exit_code != 0 and "no such manifest" in (r.output + str(r.exception))


def test_edit_batch_put_text_is_gated():
    def edit(content, expected_text_id=7, **extra):
        return {"title": "X", "summary": "Corrections.", "works": [{"slug": "w", "import_mode": "edit",
                "operations": [{"op": "put_text", "section_id": 12, "language": "la",
                                "content": content, "expected_text_id": expected_text_id, **extra}]}]}
    assert list(lg.manifest_texts(edit(LA))) == [("section-12", "la", LA)]
    # a replacement inherits provenance; an added language must declare it
    assert pf.gate_metadata(edit(LA)) == []
    assert pf.gate_metadata(edit(LA, expected_text_id=None)) == [
        "section-12 [la]: missing source_key, role, license_code, rights_basis"]
    assert pf.gate_residue(edit("Primum ⟦?⟧ argumentum."))


def test_parity_counts_the_print_apparatus_against_the_live_source():
    la = "1. Verba I Cor., 13.^[[haec autem] Vide supra.]"
    en = "1. The words of 1 Cor. 12.^[Editor's note: The print reads 13.]^[\\[*haec autem*\\] See above.]"
    m = {"works": [{"slug": "w", "sections": [{"section_key": "q1", "texts": [{"language": "en", "content": en}]}]}]}
    live = {"works": [{"slug": "w", "sections": [{"section_key": "q1", "texts": [{"language": "la", "content": la}]}]}]}
    assert pf.gate_parity(m) == []  # nothing to pair with
    assert pf.gate_parity(m, [live]) == []
    dropped = json.loads(json.dumps(m).replace("^[\\\\[*haec autem*\\\\] See above.]", ""))
    assert pf.gate_parity(dropped, [live]) == ["q1: footnotes differ: en=0, la=1"]
    es = "1. Las palabras de 1 Cor. 12.^[Nota del editor: el impreso lee 13.]^[\\[*haec autem*\\] Véase arriba.]"
    m_es = {"works": [{"slug": "w", "sections": [{"section_key": "q1", "texts": [{"language": "es", "content": es}]}]}]}
    assert pf.gate_parity(m_es, [live]) == []


def test_translation_avoid_finds_a_banned_rendering_in_any_block(tmp_path):
    m = manifest(en="The first argument is this.^[1. Arist.]\n\nIt would be no Inconvenience to say so.")
    wd, path = make_work(tmp_path, m)
    (wd / "translation-avoid.tsv").write_text("# calibration\nno inconvenience\tnullum inconveniens: nothing unfitting\n")
    rep = pf.run(path, work_dir=wd)
    assert rep["gates"]["translation-avoid"]["findings"] == [
        "q1 en block 1: « no inconvenience » (nullum inconveniens: nothing unfitting)"]
    assert pf.gate_translation_avoid(manifest(), pf.read_avoid(wd / "translation-avoid.tsv")) == []


def test_gloss_refuses_ordinary_and_echoed_latin_and_trim_keeps_terms_of_art():
    from exscriptor import gloss
    en = ("A teacher [*doctor*] instructs beginners [*incipientes*], which is fitting [*conveniens*]; "
          "a *difficult* [*difficile*] thing, species [*species*] and being [*esse*] by participation "
          "[*per participationem*].")
    m = manifest(en=en)
    assert pf.gate_gloss(m) == [
        "q1 en: 1 × echo gloss [*species*]",
        "q1 en: 1 × ordinary gloss [*conveniens*]",
        "q1 en: 1 × ordinary gloss [*doctor*]",
        "q1 en: 1 × ordinary gloss [*incipientes*]",
    ]
    assert gloss.trim(en) == (
        "A teacher instructs beginners, which is fitting; a *difficult* [*difficile*] thing, species "
        "and being [*esse*] by participation [*per participationem*].")
    edit = {"works": [{"slug": "w", "import_mode": "edit", "operations": [
        {"op": "put_text", "section_id": 7, "language": "en", "content": en, "expected_text_id": 1},
        {"op": "put_text", "section_id": 7, "language": "la", "content": "doctor [*doctor*]",
         "expected_text_id": 2}]}]}
    assert len(pf.gate_gloss(edit)) == 4
    note = "as the Apostle says^[*Doctor* gentium.] and a teacher^[*doctor*] said"
    assert gloss.needless(note) == [] and gloss.trim(note) == note


def test_metadata_holds_slugs_and_paths_to_the_platform_patterns():
    m = manifest()
    m["works"][0]["sections"][0].update({"slug": "cap2_5_s1", "section_key": "cap2_5_s1"})
    m["works"][0]["facsimile"] = [{"filename": "pg-1.jpg", "section_path": "pars_altera/cap2_5_s1"}]
    found = [f for f in pf.gate_metadata(m) if "is not" in f]
    assert found == ["cap2_5_s1 slug 'cap2_5_s1' is not ^[a-z0-9-]+$",
                     "batch section_path 'pars_altera/cap2_5_s1' is not ^[a-z0-9-]+(/[a-z0-9-]+)*$"]
    m["works"][0]["sections"][0]["slug"] = "caput-2-5-paragraphus-1"
    m["works"][0]["facsimile"][0]["section_path"] = "pars-altera/caput-2-5-paragraphus-1"
    assert [f for f in pf.gate_metadata(m) if "is not" in f] == []


def test_metadata_holds_titles_to_the_platform_length():
    m = manifest()
    m["works"][0]["sections"][0]["title"] = "§ 2. — " + "Quod Deus est auctor " * 30
    assert [f for f in pf.gate_metadata(m) if "over the platform" in f] == [
        "q1 title is 637 characters, over the platform's 500"]


def test_metadata_wants_the_year_of_a_public_domain_edition():
    # Billot 1907, batch 784: the platform warned "uses public_domain_edition without publication_year".
    m = manifest()
    m["sources"] = [{"source_key": "billot-1907-la", "rights_basis": "public_domain_edition"},
                    {"source_key": "billot-1907-en", "rights_basis": "own_contribution"}]
    assert [f for f in pf.gate_metadata(m) if f.startswith("source ")] == [
        "source billot-1907-la: public_domain_edition without publication_year (the year of the edition transcribed)"]
    m["sources"][0]["publication_year"] = 1907
    assert [f for f in pf.gate_metadata(m) if f.startswith("source ")] == []


def test_structure_gate_finds_the_hierarchy_left_in_the_text():
    # Hurtado 1624 (pilot 3): two books' Disputatio I side by side, a subsectio glued into a
    # sectio title, another left as a bold line at the end of a paragraphus, an empty D8 shell.
    sec = lambda key, title, parent=None, text="Textus.": {
        "section_key": key, "parent_key": parent, "title": title,
        "texts": [{"language": "la", "content": text}] if text else []}
    manifest = {"works": [{"import_mode": "create", "sections": [
        sec("sum-d1", "Disputatio I. De terminis.", text=None),
        sec("sum-d1-s1", "Sectio I. Quid sint?", "sum-d1"),
        sec("log-d1", "Disputatio I. De obiecto Logicae.", text=None),
        sec("log-d1-s3", "Sectio III. Utrum? SUBSECTIO I. Sententia.", "log-d1"),
        sec("log-d1-s3-p21", "21", "log-d1-s3", "Textus.\n\n**SUBSECTIO II. Voces non sunt obiectum.**"),
        sec("log-d8", "Disp. VIII De signo", text=None),
    ]}]}
    found = pf.gate_structure(manifest)
    assert len(found) == 4
    assert any(f.startswith("log-d1: sibling of sum-d1") for f in found)
    assert any(f.startswith("log-d1-s3: one title holds two headings") for f in found)
    assert any(f.startswith("log-d1-s3-p21 [la] block 2 is a heading") for f in found)
    assert any(f.startswith("log-d8: no text") for f in found)
    # A bold thesis line is text, and a metadata batch lists sections without texts.
    manifest["works"][0]["sections"][4]["texts"][0]["content"] = "**Quod traditio regula fidei est.**\n\nTextus."
    manifest["works"][0]["import_mode"] = "update_metadata"
    assert len(pf.gate_structure(manifest)) == 2


def test_siblings_sharing_a_sequence_are_refused():
    # Hurtado 1624 (pilot 3): every sectio of the Logica's disputations had sequence 1;
    # the server refused the batch. A sequence left out is placed in list order.
    sec = lambda key, seq, parent="d1": {"section_key": key, "parent_key": parent, "title": key,
                                         "sequence": seq, "texts": [{"language": "la", "content": "Textus."}]}
    secs = [sec("s1", 1), sec("s2", 1), sec("s3", 2), sec("e1", 1, "d2"), sec("n1", None), sec("n2", None)]
    found = pf.gate_structure({"works": [{"import_mode": "create", "sections": secs}]})
    assert found == ["s2: same sequence 1 as its sibling s1: number siblings in print order "
                     "in structure.json, or leave sequence out"]


def test_an_old_print_page_without_its_long_s_is_refused(tmp_path):
    # Hurtado 1624 (pilot 3): pp. 75-105 kept the FT4 draft's normalized s.
    (tmp_path / "work.json").write_text(json.dumps(
        {"page_files": {"print": "old", "dir": "diplomatic"}, "pages": {"first": 1, "last": 3}}))
    d = tmp_path / "diplomatic"; d.mkdir()
    (d / "pg-001.md").write_text("ipſo eſt poſſit quæſtio " * 10)
    (d / "pg-002.md").write_text("ipso est possit quæstio " * 10 + "<!-- notes: ſ -->")
    (d / "pg-004.md").write_text("ipso est possit quæstio " * 10)  # outside the batch's pages
    assert [f.split(":")[0] for f in pf.gate_long_s(tmp_path)] == ["pg-002"]
    (d / "pg-001.md").write_text("ipso est possit quæstio " * 10)  # a print without ſ
    assert pf.gate_long_s(tmp_path) == []


def test_a_hapax_one_letter_from_a_common_form_is_a_likely_misreading():
    # Hurtado 1624 (pilot 3): "neguit" and "secudum" were triaged away as names.
    from collections import Counter
    from exscriptor import lexicon
    lex = Counter({"nequit": 900, "secundum": 5000, "summulistae": 0})
    found = lexicon.oov(["Neguit Deus. secudum illud. Summulistae dicunt. Summulistae negant."], lex)
    assert lexicon.near_misses(found, lex) == [("neguit", "nequit"), ("secudum", "secundum")]


def test_a_misreading_is_waived_only_by_a_blind_read_of_the_form(tmp_path):
    # Hurtado 1624 (pilot 3, p3-007): 54 waivers said "checked on the scan";
    # the print had perficere, Abſtractio, mediat where they claimed otherwise.
    wd, path = make_work(tmp_path, manifest(la="Intellectum persicere dicunt. Abstratio est duplex.", en=None))
    lex = tmp_path / "lex.json"
    lex.write_text(corpus_lexicon({"perficere": 900, "abstractio": 600, "est": 9, "dicunt": 9,
                                                      "intellectum": 9, "duplex": 9}))
    finding = {f.split(":")[0]: f for f in pf.run(path, work_dir=wd, lexicon_path=lex)["gates"]["misreadings"]["findings"]}
    (wd / "preflight-waivers.json").write_text(json.dumps([
        {"gate": "misreadings", "finding": finding["persicere"], "reason": "checked on the scan, a genuine form"},
        {"gate": "misreadings", "finding": finding["abstratio"], "reason": "blind read: Abſtratio; the print's form"}]))
    gate = pf.run(path, work_dir=wd, lexicon_path=lex)["gates"]["misreadings"]
    assert set(gate["findings"]) == {finding["persicere"], finding["abstratio"]} and len(gate["waived"]) == 0
    (wd / "preflight-waivers.json").write_text(json.dumps([
        {"gate": "misreadings", "finding": finding["abstratio"], "reason": "blind read: Abſtractio"}]))
    assert finding["abstratio"] in pf.run(path, work_dir=wd, lexicon_path=lex)["gates"]["misreadings"]["findings"]


def test_a_misreading_waiver_holds_only_when_the_site_reader_read_the_form():
    from exscriptor.preflight import misreading_waived, reads_as
    readings = {"testimonnio": [("a", "teſtimomnio"), ("b", "teſtimonnio")], "constantur": [("a", "cõſtantur,"), ("b", "cóſtantur")],
                "tubae": [("a", "tu-bæ"), ("b", "tubæ")], "diobus": [("m80", "diobus")],
                "verga": [("m81", "verga"), ("codex", "verga"), ("codex-2", "virga")]}
    # Hurtado p3-010: a quoted read the reader never gave.
    assert not misreading_waived("testimonnio", "blind read: testimonnio", readings)
    assert misreading_waived("constantur", "blind read: cóſtantur", readings)
    assert misreading_waived("tubae", "blind read: tubae", readings)
    assert not misreading_waived("amatu", "blind read: amatu; BSB OCR witness reads it", readings)
    # Scotus Academicus X pg-447 (pc-2026-11-08-4): one weak reader read the error back.
    assert not misreading_waived("diobus", "blind read: diobus", readings)
    assert not misreading_waived("diobus", "blind read: diobus", {"diobus": [("m80", "diobus"), ("m80", "diobus")]})
    # A recorded read that gives another form blocks the waiver.
    assert not misreading_waived("verga", "blind read: verga", readings)
    assert reads_as("cóſtantur", "constantur") and reads_as("Reſpondet", "respondet")
    assert not reads_as("Reſpondet", "responder")
    assert reads_as("senciencia", "sentientia") and not reads_as("sentientia", "senciencia")
    assert not reads_as("sentencia", "sentientia")
    assert reads_as("salse", "salsae") and reads_as("sciencie", "scientiae") and not reads_as("salsae", "salse")
    assert not reads_as("falsae", "salsae")
    # Ligatures æ/œ fold before spelling-map lookup (Freitas W0046: fœcundas -> fecundas, cæteram -> ceteram)
    assert reads_as("fœcundas", "fecundas") and reads_as("fœcundis", "fecundis") and reads_as("cæteram", "ceteram")


def test_an_escalated_reading_needs_its_editors_note():
    from exscriptor.preflight import escalations_without_note
    row = {"id": "x", "unit": "pg-097", "verdict": "corrected", "escalate": True, "final": "in vno ſolo conſiſtit"}
    bare = {"pg-097": "excluſio omnium, & in vno ſolo conſiſtit. Hæc de"}
    noted = {"pg-097": "excluſio omnium, & in vno ſolo conſiſtit^[Editor's note: the print reads conſiſti; read conſiſtit.]. Hæc"}
    assert escalations_without_note([row], bare, {})
    assert not escalations_without_note([row], noted, {})
    assert not escalations_without_note([dict(row, escalate=False)], bare, {})
    # a rubric in the margin: its note travels as ^[⟦R-NOTE⟧ Editor's note: ...]
    rubric = {"pg-097": "^[⟦M⟧⟦R⟧ in vno ſolo conſiſtit.]^[⟦R-NOTE⟧ Editor's note: the print reads conſiſti; read conſiſtit.]"}
    assert not escalations_without_note([dict(row, final="in vno ſolo conſiſtit")], rubric, {})
    # a faded marginal reference: the note goes at the footnote's end, plain brackets
    ref = dict(row, final="S. Th. lect. II")
    in_note = {"pg-097": "dicit^[⟦M⟧ S. Th. lect. II. [Editor's note: the rest of the reference is faded in the print.]] quod"}
    assert not escalations_without_note([ref], in_note, {})


def test_every_site_reading_lands_in_the_text_or_its_note(tmp_path):
    from exscriptor.preflight import unreconciled_sites
    p = tmp_path / "readings.jsonl"
    rows = [{"id": "m46", "unit": "pg-097", "edition": "consisti", "found": True, "word": "ſiſti."},
            {"id": "m05", "unit": "pg-009", "edition": "testimonnio", "found": True, "word": "teſtimomnio"},
            {"id": "m30", "unit": "pg-058", "edition": "idemq", "found": True, "word": "idemq;"},
            {"id": "m34", "unit": "pg-071", "edition": "paper", "found": False, "word": ""}]
    p.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows))
    text = ("quo testimonio^[Editor's note: the print reads teſtimomnio; read testimonio.] idemque dixerim, "
            "in uno solo consistit^[Editor's note: the printed word is cut by the line break.]")
    out = unreconciled_sites(p, [text])
    assert len(out) == 1 and out[0].startswith("site m46")


def test_a_reading_row_with_control_characters_is_a_failed_read(tmp_path):
    from exscriptor.preflight import unreconciled_sites
    p = tmp_path / "readings.jsonl"
    p.write_text(json.dumps({"id": "m135", "unit": "pg-466", "edition": "Pœnitentiæ", "found": True,
                             "word": "Pœnitenti\x00\x00\x00"}, ensure_ascii=False))
    assert unreconciled_sites(p, ["Pœnitentiæ"]) == []


def test_a_site_withdrawn_from_the_chunk_is_not_an_unreconciled_reading(tmp_path):
    # Tome X of the Leonine: the OCR layer raised 1015 sites; the 512 in St Thomas's own blocks
    # were withdrawn (Corpus Thomisticum is this edition keyed by hand), and every one of their
    # readings was then reported as overruled silently.
    from exscriptor.preflight import unreconciled_sites
    run = tmp_path / "tmp" / "sites-045-596" / "read"
    run.mkdir(parents=True)
    (run / "jobs.json").write_text("[]")
    (run / "readings.jsonl").write_text("".join(json.dumps(
        {"id": i, "unit": "pg-050", "edition": "quondam", "found": True, "word": "quendam"}) + "\n"
        for i in ("s01", "s02")))
    (tmp_path / "collation").mkdir()
    # s01 is still raised, s02 was withdrawn from the chunk: only s01 can be unreconciled.
    (tmp_path / "collation" / "sites-045-596.jsonl").write_text(json.dumps({"id": "s01"}) + "\n")
    pages = {"pg-050": "dixit quondam quod ille"}
    assert len(unreconciled_sites([run / "readings.jsonl"], list(pages.values()), pages)) == 1


def test_a_translations_print_reads_note_quotes_the_latins():
    from exscriptor.preflight import gate_print_reads
    def m(en):
        return {"works": [{"slug": "w", "sections": [{"key": "s1", "texts": [
            {"language": "la", "content": "testimonio^[Editor's note: the print reads teſtimomnio; read testimonio.]"},
            {"language": "en", "content": en}]}]}]}
    assert gate_print_reads(m("testimony^[1. Editor's note: the print reads teſtimomnio; read testimonio.]")) == []
    assert gate_print_reads(m("testimony^[1. Editor's note: the print reads testimonnio; read testimonio.]"))


def test_print_reads_takes_a_greek_original_as_the_source():
    note = "^[Editor's note: the print reads σπόδρα; read σφόδρα.]"
    work = {"slug": "w", "original_language": "grc", "sections": [{"key": "s1", "texts": [
        {"language": "grc", "content": "σφόδρα" + note}, {"language": "en", "content": "very"}]}]}
    assert pf.gate_print_reads({"works": [work]}) == []


def test_every_site_reader_run_is_reconciled_on_its_own_page(tmp_path):
    # Hurtado p3-018: a run kept in tmp/witness-lector/ was never read by the gate, and the
    # reader's spiritalis was dropped; elsewhere in the work the word would have hidden it.
    from exscriptor.preflight import site_reading_files, unreconciled_sites
    run = tmp_path / "tmp" / "witness-lector" / "gemini"
    run.mkdir(parents=True)
    (run / "jobs.json").write_text("[]")
    (run / "readings.jsonl").write_text(json.dumps(
        {"id": "w08", "unit": "pg-064", "edition": "spiritualis", "found": True, "word": "ſpirita-lis"}) + "\n")
    (tmp_path / "tmp" / "scratch").mkdir()
    (tmp_path / "tmp" / "scratch" / "readings.jsonl").write_text("not a site run\n")
    files = site_reading_files(tmp_path)
    assert files == [run / "readings.jsonl"]
    pages = {"pg-064": "substantia spiritualis completa", "pg-070": "anima spiritalis"}
    assert len(unreconciled_sites(files, list(pages.values()), pages)) == 1
    assert not unreconciled_sites(files, list(pages.values()))


def test_a_site_sent_to_the_reader_needs_a_reading(tmp_path):
    # Hurtado p3-019: verdicts on a 'found false' read and on two deleted rows.
    from exscriptor.preflight import unread_sites
    run = tmp_path / "tmp" / "w" / "gemini3"
    run.mkdir(parents=True)
    (run / "jobs.json").write_text(json.dumps([{"name": "b/1", "ids": ["w01", "w02", "w07", "m34"], "harvested": True}]))
    rows = [{"id": "w01", "unit": "pg-006", "edition": "effectus", "found": True, "word": "affectus"},
            {"id": "w02", "unit": "pg-035", "edition": "ſecúda", "found": False, "word": ""},
            {"id": "m34", "unit": "pg-071", "edition": "paper", "found": False, "word": ""}]
    (run / "readings.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows))
    escalated = [{"unit": "pg-071", "escalate": True, "quoted": "actus a…", "proposed": "^[Editor's note: a paper repair]"}]
    out = unread_sites([run / "readings.jsonl"], escalated)
    assert [o.split(" (")[0] for o in out] == ["site w02", "site w07"]
    assert "its row deleted" in out[1]


def test_a_note_whose_reading_is_the_prints_says_nothing():
    from exscriptor.preflight import gate_print_reads
    m = {"works": [{"slug": "w", "sections": [{"key": "s1", "texts": [
        {"language": "la", "content": "ſecunda^[Editor's note: the print reads ſecunda; read secunda.] et "
                                      "quo testimonio^[Editor's note: the print reads teſtimomnio; read testimonio.]"}]}]}]}
    out = gate_print_reads(m)
    assert len(out) == 1 and "'ſecunda'" in out[0]


def test_a_site_reading_lands_on_the_readers_own_line(tmp_path):
    # Hurtado p3-022: p. 35 prints ſecunda once and ſecũda once; the worker put each reading
    # on the other's line, and the word was on the page both times.
    from exscriptor.preflight import unreconciled_sites
    p = tmp_path / "readings.jsonl"
    p.write_text(json.dumps({"id": "w02", "unit": "pg-035", "edition": "ſecúda", "found": True, "word": "ſecũda",
                             "printed_line": "prima,& ſecũda propoſitione, & negatos in t"}, ensure_ascii=False))
    def dip(a, b):
        return {"pg-035": f"Idem patet in prima, & {a} propoſitione, *Petrum non currere\n"
                          f"modos affirmatos in prima, & {b} propoſitione, & negatos in tertia"}
    swapped, right = dip("ſecũda", "ſecunda"), dip("ſecunda", "ſecũda")
    assert len(unreconciled_sites(p, list(swapped.values()), swapped, swapped)) == 1
    assert not unreconciled_sites(p, list(right.values()), right, right)
    noted = {"pg-035": swapped["pg-035"] + "^[Editor's note: the print reads ſecũda; read secunda.]"}
    assert not unreconciled_sites(p, list(noted.values()), noted, swapped)


def test_a_staged_manifest_is_not_revised_in_place(tmp_path):
    from exscriptor.preflight import gate_revision
    m = tmp_path / "manifests" / "w-v1.json"
    m.parent.mkdir()
    (tmp_path / "staged.jsonl").write_text(json.dumps({"batch_id": 848, "manifest": "w-v1.json", "sha256": "old"}) + "\n")
    assert "w-v<n+1>.json" in gate_revision(m, b"{}", tmp_path)[0]
    assert not gate_revision(m.with_name("w-v2.json"), b"{}", tmp_path)
    assert not gate_revision(tmp_path / "x.json", b"{}", tmp_path / "nowhere")


def test_a_reading_from_a_look_alike_line_settles_nothing(tmp_path):
    # Hurtado p3-021: p. 35's crop held "Idem patet in prima, & ſecunda propoſitione", a line
    # like the site's; a reading there would have matched the page and settled the wrong spot.
    from exscriptor.preflight import unreconciled_sites
    dip = {"pg-035": "Idem patet in prima, & ſecunda propoſitione, *Petrum non currere\n"
                     "modos affirmatos in prima, & ſecũda propoſitione, & negatos in tertia"}
    p = tmp_path / "readings.jsonl"
    def row(line):
        return json.dumps({"id": "w02", "unit": "pg-035", "edition": "ſecũda", "found": True, "word": "ſecunda",
                           "context": "modos affirmatos in prima, & […] propoſitione, & negatos in tertia",
                           "printed_line": line}, ensure_ascii=False)
    p.write_text(row("Idem patet in prima, & ſecunda propoſitione, Petrum"))
    out = unreconciled_sites(p, list(dip.values()), dip, dip)
    assert len(out) == 1 and "--wide w02" in out[0]
    p.write_text(row("affirmatos in prima, & ſecunda propoſitione, & negatos"))
    assert "look-alike" not in " ".join(unreconciled_sites(p, list(dip.values()), dip, dip))


def test_a_page_that_skipped_a_column_is_refused(tmp_path):
    # Soto 1550 (pilot 4), lector-4b: the model card warns it can stop at the foot of column one.
    # The BSB OCR reads long s as f; the page keeps it.
    col1 = "Deus tamen rectos facit eoſdem gratia ſua. "
    col2 = "Non autem ſatis eſt veritatem hanc libere arbitrii ſuis propriis fundamentis conſtabiliſſe. "
    wit = {"pg-060.jpg": "DE NATVRA ET GRATIA\n" + (col1 + col2).replace("ſ", "f")}
    (tmp_path / "witness.json").write_text(json.dumps(wit))
    (tmp_path / "work.json").write_text(json.dumps(
        {"page_files": {"print": "old", "dir": "diplomatic"}, "pages": {"first": 9, "last": 266},
         "witness": {"path": "witness.json", "key": "pg-{page03}.jpg", "drop_words": ["natura", "gratia"]}}))
    d = tmp_path / "diplomatic"; d.mkdir()
    (d / "pg-060.md").write_text(col1 + col2)
    assert pf.gate_omission(tmp_path) == []
    (d / "pg-060.md").write_text(col1)
    found = pf.gate_omission(tmp_path)
    assert len(found) == 1 and found[0].startswith("pg-060: 12 consecutive words")
    (tmp_path / "work.json").write_text(json.dumps({"page_files": {"print": "old"}}))  # no witness declared
    assert pf.gate_omission(tmp_path) == []


def test_structure_refuses_a_printed_navigational_index_but_keeps_substantive_index():
    entries = '\n\n'.join(f'*Topic {n}* {n + 10}' for n in range(20))
    nav = {'section_key': 'index', 'title': 'Index sententiarum', 'section_type': 'index',
           'texts': [{'language': 'la', 'content': entries}]}
    substantive = {'section_key': 'index-haereticorum', 'title': 'Index haereticorum', 'section_type': 'index',
                   'texts': [{'language': 'la', 'content': '\n\n'.join(f'Author {n}: an account of the doctrine.' for n in range(20))}]}
    manifest = {'works': [{'import_mode': 'create', 'sections': [nav, substantive]}]}
    findings = pf.gate_structure(manifest)
    assert any(f.startswith('index:') and 'navigation' in f.lower() for f in findings)
    assert not any(f.startswith('index-haereticorum:') for f in findings)


def test_structure_refuses_a_table_of_contents_section():
    sec = {'section_key': 'contents', 'title': 'Table of Contents',
           'texts': [{'language': 'en', 'content': 'Chapter one ... 1'}]}
    assert any('navigation' in x.lower() for x in pf.gate_structure({'works': [{'sections': [sec]}]}))


def test_old_print_flags_an_f_that_is_a_long_s(tmp_path):
    from collections import Counter
    (tmp_path / 'diplomatic').mkdir()
    (tmp_path / 'diplomatic/pg-009.md').write_text('non violentius ac periculofius\n')
    (tmp_path / 'work.json').write_text(json.dumps({'pages': {'first': 9, 'last': 9},
        'page_files': {'print': 'old', 'dir': 'diplomatic'}}))
    findings = pf.gate_long_s_swap(tmp_path, Counter({'periculosius': 10}))
    assert len(findings) == 1 and 'pg-009' in findings[0] and 'periculofius' in findings[0]
    (tmp_path / 'diplomatic/pg-009.md').write_text('non violentius ac periculoſius\n')
    assert pf.gate_long_s_swap(tmp_path, Counter({'periculosius': 10})) == []


def test_long_s_context_decisions_cannot_use_global_wildcards(tmp_path):
    from collections import Counter
    (tmp_path / 'work.json').write_text(json.dumps({'page_files': {'print': 'old', 'dir': 'diplomatic'}}))
    (tmp_path / 'decisions.tsv').write_text('page\ttoken\toccurrence\tedition\tmethod\tevidence\n'
        '*\tfit\t*\tfit\teditor\tcontext says it is made\n')
    found = pf.gate_long_s_decisions(tmp_path, Counter({'fit': 100, 'sit': 100}))
    assert len(found) == 1 and 'fit' in found[0] and 'wildcard' in found[0]
    (tmp_path / 'decisions.tsv').write_text('page\ttoken\toccurrence\tedition\tmethod\tevidence\n'
        'pg-009\tfit\t1\tfit\tscan\tpage 9 line 4\n')
    assert pf.gate_long_s_decisions(tmp_path, Counter({'fit': 100, 'sit': 100})) == []


def test_long_s_context_decision_cannot_hide_multiple_occurrences_on_one_page(tmp_path):
    from collections import Counter
    (tmp_path / 'diplomatic').mkdir()
    (tmp_path / 'diplomatic/pg-009.md').write_text('fit hoc. fit illud.\n')
    (tmp_path / 'work.json').write_text(json.dumps({'page_files': {'print': 'old', 'dir': 'diplomatic'}}))
    (tmp_path / 'decisions.tsv').write_text('page\ttoken\toccurrence\tedition\tmethod\tevidence\n'
        'pg-009\tfit\t*\tfit\tscan\tone line\n')
    assert any('wildcard' in f for f in pf.gate_long_s_decisions(tmp_path, Counter({'fit': 10, 'sit': 10})))


def test_contextual_wildcard_cannot_be_waived():
    finding = "decisions.tsv: wildcard 'fit' suppresses context-sensitive readings"
    assert not pf.contextual_waiver_allowed('long-s', finding)
    assert pf.contextual_waiver_allowed('long-s', 'pg-009: a different long-s finding')


def test_old_print_context_screen_requires_a_lexicon(tmp_path):
    (tmp_path / 'work.json').write_text(json.dumps({'page_files': {'print': 'old', 'dir': 'diplomatic'}}))
    assert any('--lexicon' in f for f in pf.gate_long_s_decisions(tmp_path, None))


def test_navigational_index_is_caught_even_if_ocr_makes_one_block():
    text = ' '.join(f'topic {n} {n + 20}' for n in range(40))
    section = {'section_key': 'index', 'title': 'Index rerum', 'section_type': 'index',
               'texts': [{'language': 'la', 'content': text}]}
    assert any('navigation list' in x for x in pf.gate_structure({'works': [{'sections': [section]}]}))


def test_old_print_unresolved_contextual_readings_cannot_bypass_preflight(tmp_path):
    from collections import Counter
    (tmp_path / 'diplomatic').mkdir()
    (tmp_path / 'diplomatic/pg-009.md').write_text('ſit fit.\n')
    (tmp_path / 'work.json').write_text(json.dumps({'page_files': {'print': 'old', 'dir': 'diplomatic'},
                                                   'pages': {'first': 9, 'last': 9}}))
    lex = Counter({'fit': 100, 'sit': 100})
    assert any('fit' in f and 'unresolved' in f for f in pf.gate_long_s_decisions(tmp_path, lex))
    (tmp_path / 'decisions.tsv').write_text('page\ttoken\toccurrence\tedition\tmethod\tevidence\n'
        'pg-009\tfit\t1\tfit\tscan\tpage 9 line 1\n')
    assert pf.gate_long_s_decisions(tmp_path, lex) == []


def test_long_s_global_wildcard_needs_review_even_if_f_form_is_unknown(tmp_path):
    from collections import Counter
    (tmp_path / 'work.json').write_text(json.dumps({'page_files': {'print': 'old', 'dir': 'diplomatic'}}))
    (tmp_path / 'decisions.tsv').write_text('page\ttoken\toccurrence\tedition\tmethod\tevidence\n'
        '*\tconfe\t*\tconfe\teditor\tassumed citation\n')
    assert any('wildcard' in f for f in pf.gate_long_s_decisions(tmp_path, Counter({'conse': 31})))


def test_contextual_long_s_decision_requires_scan_method(tmp_path):
    from collections import Counter
    (tmp_path / 'diplomatic').mkdir()
    (tmp_path / 'diplomatic/pg-009.md').write_text('ſit fit.\n')
    (tmp_path / 'work.json').write_text(json.dumps({'page_files': {'print': 'old', 'dir': 'diplomatic'}}))
    (tmp_path / 'decisions.tsv').write_text('page\ttoken\toccurrence\tedition\tmethod\tevidence\n'
        'pg-009\tfit\t1\tfit\teditor\tseems correct in context\n')
    assert any('scan' in f and 'method' in f for f in pf.gate_long_s_decisions(tmp_path, Counter({'fit': 100, 'sit': 100})))


def test_durable_blind_readings_require_traceable_scan_evidence(tmp_path):
    import hashlib
    p = tmp_path / 'qa-reports' / 'blind-readings.jsonl'
    p.parent.mkdir()
    crop = tmp_path / 'qa-reports' / 'site.png'
    crop.write_bytes(b'scan crop')
    sha = hashlib.sha256(crop.read_bytes()).hexdigest()
    row = {'id': 'site-1', 'unit': 'pg-001', 'edition': 'abstratio', 'word': 'Abſtratio',
           'found': True, 'reader': 'vision reader', 'printed_line': 'est Abſtratio duplex', 'confidence': 'high', 'crop': 'qa-reports/site.png',
           'crop_sha256': sha, 'page_sha256': 'a' * 64, 'prompt_sha256': 'b' * 64}
    p.write_text(json.dumps(row) + '\n')
    assert pf.durable_blind_readings(tmp_path) == {'abstratio': [('vision reader', 'Abſtratio')]}
    row['confidence'] = 'low'
    p.write_text(json.dumps(row) + '\n')
    assert pf.durable_blind_readings(tmp_path) == {}
    row['confidence'] = 'high'
    p.write_text(json.dumps(row) + '\n')
    crop.write_bytes(b'changed')
    assert pf.durable_blind_readings(tmp_path) == {}


def test_site_reading_needs_word_on_recorded_line_and_not_low_confidence(tmp_path):
    p = tmp_path / 'readings.jsonl'
    rows = [
        {'found': True, 'edition': 'abdunt', 'word': 'abdunt', 'printed_line': 'alia verba sine eo', 'confidence': 'high', 'model': 'm'},
        {'found': True, 'edition': 'abeatis', 'word': 'abeatis', 'printed_line': 'ne longe abeatis', 'confidence': 'low', 'model': 'm'},
        {'found': True, 'edition': 'adducite', 'word': 'adducite', 'printed_line': 'ſoluite et adducite mihi', 'confidence': 'high', 'model': 'm'},
        # Correctorium (2026-12-11): rows the agent typed itself, in the shape the gate read
        {'found': True, 'edition': 'virtusiorem', 'word': 'virtusiorem', 'printed_line': 'virtusiorem esse', 'confidence': 'high'},
    ]
    p.write_text(''.join(json.dumps(r) + '\n' for r in rows))
    assert pf.site_readings(p) == {'adducite': [(str(p), 'adducite')]}


def test_blind_reader_can_confirm_printed_que_abbreviation():
    # Soto: the reader transcribed an accented q; while expansion makes daque.
    assert pf.reads_as("da'q́;", 'daque')
    assert pf.reads_as("daq;", 'daque')
    assert not pf.reads_as('daq;', 'deque')
    assert pf.misreading_waived('daque', 'blind read: da\'q́;', {'daque': [('a', "da'q́;"), ('b', 'daq;')]})


def test_misreading_waiver_refusal_explains_missing_recorded_reads(tmp_path):
    wd, path = make_work(tmp_path, manifest(la="Haec ratio curta est.", en=None))
    lex = tmp_path / "lex.json"
    lex.write_text(corpus_lexicon({"cura": 900, "haec": 9, "ratio": 9, "est": 9}))
    finding = pf.run(path, work_dir=wd, lexicon_path=lex)["gates"]["misreadings"]["findings"][0]
    assert "preflight-waivers.json" in finding and "two distinct recorded blind reads" in finding
    (wd / "preflight-waivers.json").write_text(json.dumps([
        {"gate": "misreadings", "finding": finding, "reason": "blind read: curta"}]))
    gate = pf.run(path, work_dir=wd, lexicon_path=lex)["gates"]["misreadings"]
    assert not gate["passed"]
    assert "only 0 distinct recorded blind read(s)" in gate["waiver_refused"]["curta"]


def _swap_work(tmp_path, text):
    (tmp_path / "diplomatic").mkdir()
    (tmp_path / "diplomatic" / "pg-009.md").write_text(text, encoding="utf-8")
    (tmp_path / "work.json").write_text(json.dumps(
        {"pages": {"first": 9, "last": 9}, "page_files": {"print": "old", "dir": "diplomatic"}}))
    return tmp_path


def test_long_s_swap_flags_both_directions_and_honours_retained(tmp_path):
    from collections import Counter
    from exscriptor.preflight import gate_long_s_swap
    w = _swap_work(tmp_path, "Reſutatio eius, quem infinuauit, & diſſerebam.\n")
    lex = Counter({"Refutatio": 9, "inſinuauit": 4, "differebam": 3})
    out = gate_long_s_swap(w, lex)
    assert [f.split(":")[1].split()[0] for f in out] == ["'Reſutatio'", "'infinuauit'", "'diſſerebam'"]
    kept = [{"pg": "pg-009", "quoted": "diſſerebam", "verdict": "retained"}]
    assert len(gate_long_s_swap(w, lex, kept)) == 2
    assert gate_long_s_swap(w, None) == ["old-print f/long-s swap screen needs --lexicon with the work excluded"]


def test_title_repeated_in_body_and_incomplete_create_are_advisories_not_failures():
    sec = {"section_key": "s1", "slug": "s1", "title": "De cognitione Dei naturali",
           "texts": [{"language": "la", "content": "**De cognitione Dei naturali**\n\n**7.** In hac sectione."}]}
    m = {"works": [{"slug": "w", "import_mode": "create", "is_complete": False, "sections": [sec]}]}
    assert "repeated" not in "".join(pf.gate_structure(m))
    assert any("only the section's own title" in f for f in pf.advise_title_in_body(m))
    assert any("is_complete is false" in f for f in pf.advise_incomplete(m))
    sec["texts"][0]["content"] = "**7.** In hac sectione."
    m["works"][0]["is_complete"] = True
    assert not pf.advise_title_in_body(m) and not pf.advise_incomplete(m)


def test_print_reads_uses_live_source_and_allows_punctuation_correction():
    from exscriptor.preflight import gate_print_reads
    la = "word^[1. Editor's note: the print reads (ML 22, 1024) s.); read (ML 22, 1024 s.).]"
    en = "word^[1. Editor's note: the print reads (ML 22, 1024) s.); read (ML 22, 1024 s.).]"
    def doc(lang, text):
        return {"works": [{"slug": "w", "sections": [{"section_key": "section-1", "texts": [{"language": lang, "content": text}]}]}]}
    assert gate_print_reads(doc('en', en), [doc('la', la)]) == []
    assert gate_print_reads(doc('en', en.replace('1024) s.)', '1025) s.)')), [doc('la', la)])


def test_section_label_gate_hides_a_type_that_is_its_own_title():
    """« Introductio I » over a section titled « Introductio » prints the word twice."""
    m = two_sections(f"{P1}\n\n{P2}", f"{P3}\n\n{P4}")
    m["works"][0]["sections"][0].update(section_type="introductio", title="Introductio")
    found = pf.gate_section_label(m)
    assert len(found) == 1 and found[0].startswith("s1: the section type «introductio»")
    assert "show_section_label" in found[0]
    # a differently cased, accented or u/v-spelled title is the same word
    for title in ("INTRODUCTIO", "Introductió", "Introdvctio"):
        m["works"][0]["sections"][0]["title"] = title
        assert len(pf.gate_section_label(m)) == 1, title
    # a live section is not this batch's to change
    m["works"][0]["import_mode"] = "append_texts"
    assert pf.gate_section_label(m) == []
    m["works"][0]["import_mode"] = "append_sections"
    assert len(pf.gate_section_label(m)) == 1
    del m["works"][0]["import_mode"]
    # a type whose section carries its own title says nothing twice
    m["works"][0]["sections"][0]["title"] = "De ordine creationis"
    assert pf.gate_section_label(m) == []
    # and the workaround the gate asks for silences it
    m["works"][0]["sections"][0].update(title="Introductio", show_section_label=False)
    assert pf.gate_section_label(m) == []
    assert pf.gate_section_label(two_sections(f"{P1}\n\n{P2}", f"{P3}\n\n{P4}")) == []


def test_a_site_decided_on_the_print_is_reconciled(tmp_path):
    # Leonine tome V: the blind reader's « Scoti » at a faded margin (pg-083) was overruled by an
    # adjudicator in collation/decisions-064-106.tsv, with what the print shows; that line is
    # the record, and a site of the same chunk with no decision still needs one.
    from exscriptor.preflight import site_reading_files, unreconciled_sites
    run = tmp_path / "tmp" / "sites-064-106" / "read"
    run.mkdir(parents=True)
    (run / "jobs.json").write_text("[]")
    rows = [{"id": "s0028", "unit": "pg-083", "edition": "num.", "found": True, "word": "Scoti"},
            {"id": "s0029", "unit": "pg-083", "edition": "anima", "found": True, "word": "animae"}]
    (run / "readings.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    (tmp_path / "collation").mkdir()
    (tmp_path / "collation" / "decisions-064-106.tsv").write_text("s0028\t=a\tscan: faded margin, « Cf. num. 4 »\n")
    pages = {"pg-083": "obiecta ut supra anima"}
    out = unreconciled_sites(site_reading_files(tmp_path), list(pages.values()), pages)
    assert [x.split()[1] for x in out] == ["s0029"], out


def test_a_site_the_reader_missed_but_an_adjudicator_decided_is_read(tmp_path):
    # Leonine tome V s0001 (pg-067): the blind reader found nothing at a marginal reference;
    # an adjudicator settled it on the print. A resent site (s0002#page) reads into s0002.
    from exscriptor.preflight import site_reading_files, unread_sites
    run = tmp_path / "tmp" / "sites-064-106" / "read"
    run.mkdir(parents=True)
    (run / "jobs.json").write_text(json.dumps([{"ids": ["s0001", "s0002#page", "s0003"], "harvested": True}]))
    rows = [{"id": "s0001", "unit": "pg-067", "edition": "lib", "found": False, "word": ""},
            {"id": "s0002", "unit": "pg-067", "edition": "cap", "found": True, "word": "cap"},
            {"id": "s0003", "unit": "pg-068", "edition": "num", "found": False, "word": ""}]
    (run / "readings.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    (tmp_path / "collation").mkdir()
    (tmp_path / "collation" / "decisions-064-106.tsv").write_text("s0001\t=a\tscan: « Lib. II, cap. V »\n")
    out = unread_sites(site_reading_files(tmp_path), [])
    assert [x.split()[1] for x in out] == ["s0003"], out


def test_section_label_gate_refuses_a_title_that_opens_with_its_label():
    """« Liber II: Liber secundus. De attributis » (Meyer, live 2026-11-22): the reader prints
    the label before the title, so a title carrying it reads it twice, in any language."""
    m = two_sections(f"{P1}\n\n{P2}", f"{P3}\n\n{P4}")
    s = m["works"][0]["sections"][0]
    s.update(section_type="liber", title="Liber secundus. De attributis moralibus",
             title_translations={"en": "Book Two. The Moral Attributes"})
    found = pf.gate_section_label(m)
    assert len(found) == 2, found
    assert "«De attributis moralibus»" in found[0] and "[en]" in found[1]
    s.update(title="Sectio I", section_type="sectio", title_translations={})
    assert "show_section_label" in pf.gate_section_label(m)[0]  # nothing left: hide the label
    s["show_section_label"] = False
    assert pf.gate_section_label(m) == []
    s.update(show_section_label=True, title="Liber de causis", section_type="liber")
    assert pf.gate_section_label(m) == []  # a label word, but no number after it
    s["title"] = "Caput dici potest"
    assert pf.gate_section_label(m) == []  # lower-case letters are Latin, not a numeral


def test_label_number_reads_the_printed_number():
    cases = {"Caput decimum tertium. — De x": 13, "Book XVI. The": 16, "Question 3 - Whether": 3,
             "Quaestio unica": 1, "Liber Primus — De": 1, "Disputatio XIV. De": 14}
    for title, n in cases.items():
        assert pf.label_number(pf.label_prefix(title)) == n, title
    assert pf.label_number(pf.label_prefix("Capitulum Ultimum. Quod")) is None


def test_work_title_gate_refuses_the_authors_name():
    """« Theodor Meyer, Ius naturae generale » (live 2026-11-22): the reader shows the author."""
    m = {"authors": [{"author_key": "theodorus-meyer", "name": "Theodor Meyer"}],
         "works": [{"slug": "w", "import_mode": "create", "author_key": "theodorus-meyer",
                    "title": "Theodor Meyer, Ius naturae generale",
                    "original_title": "Institutiones iuris naturalis, Pars I: Ius naturae generale"}]}
    found = pf.gate_work_title(m)
    assert len(found) == 1 and "meyer" in found[0]
    m["works"][0]["title"] = "Institutiones iuris naturalis, Pars I: Ius naturae generale"
    assert pf.gate_work_title(m) == []
    m["works"][0].update(title="Commentaria Caietani in Summam", author_key="thomas-de-vio-caietanus")
    assert pf.gate_work_title(m)  # an existing author: the key names him
    m["works"][0]["import_mode"] = "append_sections"
    assert pf.gate_work_title(m) == []


def test_title_form_refuses_capitals_markup_placeholders_and_loose_spaces():
    """The live library on 2026-11-22: titles set in capitals, bold, placeholders, « quaestio : »."""
    bad = {"DE VIRTUTIBUS THEOLOGICIS": "capitals", "An FIDES sit UNA VIRTUS": "capitals",
           "Utrum* **DONO INTELLECTUS** *respondeat": "'**'", "Section frag_1": "frag_1",
           "Etsi effati^[15. Cf.": "'^['", "Proponitur quaestio : Quodnam": "stray space",
           "Utrum *Deus sit nomen": "unpaired"}
    for title, why in bad.items():
        assert why in pf.title_form(title), title
    for good in ("Utrum hoc nomen *Deus* sit nomen naturae", "De fide", "Caput XIV",
                 "The Monothelite Controversies", "De ente et essentia, cap. IV"):
        assert pf.title_form(good) == "", good
    m = two_sections(f"{P1}\n\n{P2}", f"{P3}\n\n{P4}")
    m["works"][0]["sections"][0].update(title="DE FIDE", title_translations={"en": "ON FAITH"})
    assert len(pf.gate_title_form(m)) == 2


def test_title_gates_read_an_edits_titles():
    """A live fix is held to the same titles: an edit's update_section and add_sections."""
    m = {"works": [{"slug": "w", "import_mode": "edit", "operations": [
        {"op": "update_section", "section_id": 7, "expected": {"title": "x"},
         "set": {"title": "Liber secundus. De attributis"}},
        {"op": "update_section", "section_id": 8, "expected": {"title": "x"}, "set": {"title": "DE FIDE"}},
        {"op": "add_sections", "parent_id": 1, "sections": [{"section_key": "c1", "section_type": "caput",
                                                             "title": "Caput I. De x"}]},
        {"op": "update_work", "expected": {"title": "x"}, "set": {"title": "IUS NATURAE GENERALE"}}]}]}
    assert [f.split(":")[0] for f in pf.gate_section_label(m)] == ["section 7", "c1"]
    assert [f.split(":")[0] for f in pf.gate_title_form(m)] == ["section 8", "w"]


def test_ledger_gate_proves_an_unread_spot_in_the_page_files(tmp_path):
    """A page row settling « ⟦...⟧ » names the reading that replaced it, found in the page."""
    import json as _json
    row = {"id": "r1", "unit": "pg-221", "category": "misreading", "quoted": "⟦...⟧", "issue": "unread",
           "verdict": "corrected", "rung": "scan", "evidence": "plate: « text. XXXIV »", "final": "text. XXXIV,"}
    led = tmp_path / "ledger.jsonl"
    m = {"works": [{"slug": "w", "sections": []}]}
    led.write_text(_json.dumps(row) + "\n")
    assert pf.gate_ledger(m, [led], {"pg-221": "III de Anima, text. XXXIV, comment."}) == []
    found = pf.gate_ledger(m, [led], {"pg-221": "III de Anima, text. ⟦...⟧, comment."})
    assert len(found) == 1 and "final reading not in pages" in found[0]


def test_residue_refuses_an_editorial_remark_in_brackets():
    rx = pf.RESIDUE["editorial remark"]
    for bad in ("^[⟦M⟧ S. Th. lect. II. [print faded].]", "Cap. IX [sigla lost at the foot].",
                "not dying natural... [truncated]", "[Print cut] ad tertium", "[tail faded]"):
        assert rx.search(bad), bad
    for good in ("^[Editor's note: the print is faded here; read *lect. II*.]", "[qu. XIX, art. 1]",
                 "they [them] said", "[al. XII]", "[x]", "the [notion of] being",
                 "[9. Editor's note: the print reads *defesse*.]"):
        assert not rx.search(good), good


def test_residue_finds_a_caret_left_by_a_removed_note():
    rx = pf.RESIDUE["stray caret"]
    for bad in ("Dicit enim Hieronymus^, super", "*quod omnis intelligentia*^ *scit", "ad angelo^ cuius",
                "o.] ^. Est", "De Trinitate ^, ait"):
        assert rx.search(bad), bad
    for good in ("Respondeo ad 1^m^. Augustinus", "Hieronymus^[α], super", "qu^a 2", "x^[1. Editor's note: y]"):
        assert not rx.search(good), good


def test_residue_finds_an_open_superscript_and_a_double_space():
    rx = pf.RESIDUE["open superscript"]
    for bad in ("in II^a II^ae, qu. I", "art. 1, qu^a 1;", "Ad probat. 3^a^m rationis", "IIª II^(ae),"):
        assert rx.search(bad), bad
    for good in ("Respondeo ad 1^m^. Augustinus", "Hieronymus^[α], super", "x^[1. Editor's note: y]", "IIª IIae, quª 1"):
        assert not rx.search(good), good
    rx = pf.RESIDUE["double space"]
    assert rx.search("vel quia  omnino") and rx.search("natura\t\tcomp")
    for good in ("vel quia omnino", "line end  \nnext", "  indented", "a\n\nb"):
        assert not rx.search(good), good


def test_a_diagram_in_a_code_fence_may_align_with_spaces():
    diagram = "Contraries:\n\n```\nPurpurea  <---->  Illiace\n```\n\nEt sic  patet."
    found = pf.gate_residue({"sections": [{"section_key": "s1", "texts": [{"language": "la", "content": diagram}]}]})
    assert len(found) == 1 and "1 × double space" in found[0] and "sic  patet" in found[0], found


def test_prose_gate_refuses_promises_and_inventories(tmp_path):
    """A summary that promises what comes next, or a description that inventories the platform, dates."""
    bad = manifest(en=None, summary="Tome VII, appended to the live Summa; translations follow.")
    bad["works"][0]["work"] = {"slug": "summa", "description": "Added tome by tome."}
    rep = pf.run(make_work(tmp_path, bad)[1], work_dir=tmp_path / "work")
    prose = rep["gates"]["prose"]["findings"]
    assert any("translations follow" in f for f in prose), prose
    assert any("tome by tome" in f for f in prose), prose
    good = manifest(en=None, summary="Quaestiones LXXI-CXIV of the Prima Secundae, from tomus VII.")
    good["works"][0]["work"] = {"slug": "summa", "description": "The Prima Secundae of the Summa."}
    rep = pf.run(make_work(tmp_path, good)[1], work_dir=tmp_path / "work")
    assert rep["gates"]["prose"]["passed"], rep["gates"]["prose"]["findings"]


def test_prose_gate_keeps_coverage_and_sources_out_of_descriptions():
    """Coverage and sources live in the sections and the source records; a description or bio that
    states them is wrong the day more is added. Edit batches (`update_work`) are read too."""
    stale = [
        "Proclus's Elements of Theology. Latin (propositions 1-65): Moerbeke's translation.",
        "Proclus's Elements of Theology, 211 propositions. Greek: the text of E. R. Dodds (Oxford 1933).",
        "The Summa; only the first part is here.",
        "The Summa, books I-III.",
        "We have three of his works.",
        "An original AI-assisted translation from the Greek.",
    ]
    for text in stale:
        edit = {"works": [{"slug": "w", "import_mode": "edit", "operations": [
            {"op": "update_work", "expected": {}, "set": {"description": text}}]}]}
        assert pf.gate_prose(edit), text
        assert pf.gate_prose({"authors": [{"name": "A", "bio": text}]}), text
    for text in ["Proclus's Elements of Theology, 211 propositions with proofs that derive the order of being from the One.",
                 "The Prima Secundae of the Summa, written between 1271 and 1272.",
                 "A commentary on the Sentences in four books."]:
        edit = {"works": [{"slug": "w", "import_mode": "edit", "operations": [
            {"op": "update_work", "expected": {}, "set": {"description": text}}]}]}
        assert not pf.gate_prose(edit), (text, pf.gate_prose(edit))
    # the batch summary may name its own range; only descriptions, bios and series blurbs may not
    assert not pf.gate_prose({"summary": "Propositions 66-211: Greek and English."})


def test_prose_gate_does_not_flag_a_quotation_or_a_composition_date():
    """"that we hold that faith" is Vincent of Lerins, and "(composed 1600)" is the work's own date."""
    for text in ['It is known for the maxim: "all possible care must be taken, that we hold that faith".',
                 "A treatise on the concord of free choice with efficacious grace (composed 1600)."]:
        assert not pf.gate_prose({"authors": [{"name": "A", "bio": text}]}), text
    assert pf.gate_prose({"authors": [{"name": "A", "bio": "We have two of his works."}]})


def test_prose_gate_refuses_a_source_record_that_names_a_range_of_parts():
    """A source key is reused by every later batch of the work, so its title cannot say "propositions 1-65"."""
    ours = {"source_key": "k", "rights_basis": "own_contribution",
            "title": "English translation of Proclus, Elements of Theology, propositions 1-65 (2026)"}
    assert any("propositions 1-65" in f for f in pf.gate_prose({"sources": [ours]}))
    ours["title"] = "English translation of Proclus, Elements of Theology (2026)"
    assert not pf.gate_prose({"sources": [ours]})
    third_party = {"source_key": "m", "rights_basis": "third_party_licensed", "title": "Meiner, vol. VI, books 3-4"}
    assert not pf.gate_prose({"sources": [third_party]})


def test_cli_reports_blind_reader_pairs_without_crashing(tmp_path):
    wd, path = make_work(tmp_path, manifest(la="Intellectum persicere dicunt.", en=None))
    lex = tmp_path / "lex.json"
    lex.write_text(corpus_lexicon({"perficere": 900, "intellectum": 9, "dicunt": 9}))
    run = wd / "tmp" / "blind"
    run.mkdir(parents=True)
    (run / "jobs.json").write_text("[]")
    (run / "readings.jsonl").write_text(json.dumps({"id": "s1", "unit": "pg-001", "edition": "persicere",
        "found": True, "word": "perficere", "printed_line": "Intellectum perficere dicunt", "confidence": "high", "model": "m"}) + "\n")
    result = CliRunner().invoke(pf.app, [str(path), "--lexicon", str(lex)])
    assert result.exit_code == 1, result.exception
    assert "site reader read 'persicere'" in result.output
    assert "perficere" in result.output
    assert "FAILED" in result.output


def test_misreading_screen_excludes_documented_print_error_but_not_prose(tmp_path):
    from exscriptor import preflight as pf
    import json
    wd, path = make_work(tmp_path, manifest(la="Creaturam^[1. Editor's note: the print reads craturam; read creaturam.] reliquit. Copori apparet.", en=None))
    lex = tmp_path / 'lex.json'
    lex.write_text(corpus_lexicon({'creaturam': 1000, 'corpori': 1000}))
    findings = pf.run(path, work_dir=wd, lexicon_path=lex)['gates']['misreadings']['findings']
    assert any(f.startswith('copori:') for f in findings)
    assert not any(f.startswith('craturam:') for f in findings)


def test_contextual_misreading_decision_requires_the_exact_unique_passage(tmp_path):
    wd, path = make_work(tmp_path, manifest(la="Nos canimus hymnum. Finis.", en=None))
    lex = tmp_path / "lex.json"
    lex.write_text(corpus_lexicon({"animus": 300, "nos": 20, "hymnum": 5, "finis": 2}))
    finding = next(x for x in pf.run(path, work_dir=wd, lexicon_path=lex)["gates"]["misreadings"]["findings"] if x.startswith("canimus:"))
    waiver = {"gate": "misreadings", "finding": finding,
              "reason": "First person plural verb takes the hymn as its object; animus cannot be the verb.",
              "context": "Nos canimus hymnum."}
    (wd / "preflight-waivers.json").write_text(json.dumps([waiver]))
    assert finding not in pf.run(path, work_dir=wd, lexicon_path=lex)["gates"]["misreadings"]["findings"]
    waiver["context"] = "A stale canimus passage."
    (wd / "preflight-waivers.json").write_text(json.dumps([waiver]))
    assert finding in pf.run(path, work_dir=wd, lexicon_path=lex)["gates"]["misreadings"]["findings"]
    waiver["context"] = "Nos canimus hymnum."
    waiver["reason"] = "looks fine"
    (wd / "preflight-waivers.json").write_text(json.dumps([waiver]))
    assert finding in pf.run(path, work_dir=wd, lexicon_path=lex)["gates"]["misreadings"]["findings"]


def test_seams_checks_the_source_a_translation_is_read_against():
    """A translation of a cut source mirrors the cut: the finding names the
    source (Banez 2026-11-27: 36 Latin paragraphs cut in September, found
    only when a Spanish batch mirrored them, and blamed on the Spanish)."""
    la = "Probatur, quia aliquid est\n\nquod movetur. Secundo probatur."
    es = "Se prueba, porque algo hay que se mueve. Se prueba en segundo lugar."
    m = {"works": [{"slug": "w", "sections": [{"section_key": "q1", "texts": [{"language": "es", "content": es}]}]}]}
    live = {"works": [{"slug": "w", "sections": [
        {"section_key": "q1", "texts": [{"language": "la", "content": la}]},
        {"section_key": "q2", "texts": [{"language": "la", "content": la}]}]}]}
    assert pf.gate_seams(m) == []
    found = pf.gate_seams(m, [live])
    assert found and all(f.startswith("q1 [la, source]") for f in found)  # q2 is not in the batch
    both = {"works": [{"slug": "w", "sections": [{"section_key": "q1", "texts": [
        {"language": "la", "content": la.replace("\n\n", " ")}, {"language": "es", "content": es}]}]}]}
    assert pf.gate_seams(both, [live]) == []  # the batch's own Latin replaces the source's


def test_preflight_facsimile_coverage_gate_catches_unfiled_middle_leaf(tmp_path):
    """Issue #1: preflight.run() reports an unfiled middle leaf under facsimile-coverage
    unless its edition page is blank."""
    m = manifest(en=None)
    m["works"][0]["facsimile"] = [
        {"filename": "pg-010.jpg", "section_path": "s1", "sequence": 0, "text_offset": 0, "sha256": "a" * 64},
        {"filename": "pg-012.jpg", "section_path": "s1", "sequence": 1, "text_offset": 5, "sha256": "b" * 64},
    ]
    wd, path = make_work(tmp_path, m)
    rep = pf.run(path, work_dir=wd)
    cov = rep["gates"]["facsimile-coverage"]
    assert not cov["passed"] and any("pg-011" in f for f in cov["findings"])
    (wd / "edition").mkdir(exist_ok=True)
    (wd / "edition" / "pg-011.md").write_text("<!-- blank -->\n")
    assert pf.run(path, work_dir=wd)["gates"]["facsimile-coverage"]["passed"]


def test_preflight_spot_check_gate_enforces_blind_verification(tmp_path):
    from exscriptor import spotcheck as sc

    wd, path = make_work(tmp_path, manifest(en=None))
    (wd / "edition").mkdir(exist_ok=True)
    (wd / "pages").mkdir(exist_ok=True)
    words = " ".join(f"verbum{chr(97 + i % 26)}{chr(97 + i // 26)}" for i in range(30))
    (wd / "edition" / "pg-001.md").write_text(words + ".\n<!-- notes: joins-next: para -->\n")
    (wd / "pages" / "pg-001.jpg").write_bytes(b"scan-1")

    # A batch that brings Latin is refused until a blind reader has checked it
    rep_no = pf.run(path, work_dir=wd)
    [finding] = rep_no["gates"]["spot-check"]["findings"]
    assert "exscriptor.spotcheck sample" in finding and "exscriptor.second_witness" in finding

    # Sample without blind readings -> still refused
    sm = spotcheck.sample(wd)
    assert not pf.run(path, work_dir=wd)["gates"]["spot-check"]["passed"]

    # Supply valid blind readings -> passes with empirical WER in info
    (wd / "spotcheck" / "readings.jsonl").write_text("".join(json.dumps({
        "id": t["id"], "image_sha256": t["image_sha256"],
        "reading": t["expected"], "reader": "blind-checker",
    }) + "\n" for t in sm["tasks"]))
    rep_ok = pf.run(path, work_dir=wd)
    assert rep_ok["gates"]["spot-check"]["passed"]
    assert "PASSED (0.00% WER" in rep_ok["info"]["spot-check"]


def test_preflight_spot_check_translation_gate_enforces_semantic_reviews(tmp_path):
    from exscriptor import spotcheck as sc

    m = manifest(
        la="Ad primum dicendum quod potentia non est actus, sed gratia efficax movet voluntatem suaviter ad finem ultimum.",
        en="To the first it must be said that potency is not act, but efficacious grace moves the will sweetly toward its ultimate end.",
    )
    wd, path = make_work(tmp_path, m)
    assert not pf.run(path, work_dir=wd)["gates"]["spot-check-translation"]["passed"]
    rec = sc.sample_translation(path, target="en", count=1)
    # Manifest sampled without reviews -> fails preflight spot-check-translation automatically
    assert not pf.run(path, work_dir=wd)["gates"]["spot-check-translation"]["passed"]

    t0 = rec["tasks"][0]
    (wd / "spotcheck" / "translation-en.reviews.jsonl").write_text(json.dumps({
        "id": t0["id"], "pair_sha256": t0["pair_sha256"], "critic": "critic-en",
        "verdict": "faithful", "negation_ok": True, "completeness_ok": True, "terminology_ok": True,
        "note": "Checked potency/act negation and efficacious grace clause; all terms faithful.",
    }) + "\n")
    rep_ok = pf.run(path, work_dir=wd)
    assert rep_ok["gates"]["spot-check-translation"]["passed"]
    assert rep_ok["info"]["spot-check-translation"]["en"] == "PASSED (0/1 defects)"


def test_paired_edit_requires_current_alignment_dispositions(tmp_path):
    """Inherited provenance leaves edit roles absent; unread pairs still block."""
    m = {"works": [{"slug": "work", "import_mode": "edit", "operations": [
        {"op": "put_text", "section_id": 12, "language": "la", "content": LA, "expected_text_id": 1},
        {"op": "put_text", "section_id": 12, "language": "en", "content": EN, "expected_text_id": 2},
    ]}]}
    pairs = al.pairs_by_section(m, "la", "en")
    report = tmp_path / "alignment.json"
    sections = al.screen(pairs)
    report.write_text(json.dumps({"target": "en", "source_language": "la", "sections": sections}))
    assert any("no disposition" in issue for issue in pf.gate_alignment(m, [report], []))
    assert any("no alignment report" in issue for issue in pf.gate_alignment(m, [], []))
    for entry in sections.values():
        for flag in entry["flags"]:
            flag["disposition"] = {"verdict": "aligned", "note": f"Block {flag['index']} matches both source and translation."}
    report.write_text(json.dumps({"target": "en", "source_language": "la", "sections": sections}))
    assert pf.gate_alignment(m, [report], []) == []


def test_alignment_gate_ignores_milestone_only_translation_edit():
    """Numbering a translation (Bekker milestones) changes no pair: nothing to read."""
    live_en = "The soul is the form of the body."
    m = {"works": [{"slug": "work", "import_mode": "edit", "operations": [
        {"op": "put_text", "section_id": 12, "language": "en", "content": "{{402a1}}The soul is the {{402a2}}form of the body.", "expected_text_id": 2},
    ]}]}
    source = {"works": [{"slug": "work", "sections": [{"section_key": "section-12", "texts": [
        {"language": "grc", "content": "Ἡ ψυχή."}, {"language": "en", "content": live_en},
    ]}]}]}
    assert pf.gate_alignment(m, [], [source], "grc") == []


def test_translation_only_edit_requires_source_and_alignment(tmp_path):
    m = {"works": [{"slug": "work", "import_mode": "edit", "operations": [
        {"op": "put_text", "section_id": 12, "language": "en", "content": EN, "expected_text_id": 2},
    ]}]}
    assert pf.gate_alignment(m, [], [])
    source = {"works": [{"slug": "work", "sections": [{"section_key": "section-12", "texts": [
        {"language": "la", "content": LA},
    ]}]}]}
    pairs = al.pairs_by_section(m, "la", "en", [source])
    sections = al.screen(pairs)
    for entry in sections.values():
        for flag in entry["flags"]:
            flag["disposition"] = {"verdict": "aligned", "note": f"Block {flag['index']} matches both source and translation."}
    report = tmp_path / "alignment.json"
    report.write_text(json.dumps({"target": "en", "source_language": "la", "sections": sections}))
    assert pf.gate_alignment(m, [report], [source]) == []
    assert pf.gate_alignment(m, [report], [])


def test_screen_trusts_only_forms_two_sources_attest(tmp_path):
    """One work's misread, once live, must not silence the screen for the next work
    (Billuart t4/t5, 2026-12-03: aravius for gravius passed a lexicon that held it once)."""
    wd, path = make_work(tmp_path, manifest(la="Hoc aravius est. Illud gravius.", en=None))
    lex = tmp_path / "lex.json"
    lex.write_text(json.dumps({"files": [], "forms": {"gravius": 900, "aravius": 1, "hoc": 9, "illud": 9, "est": 9},
                               "spread": {"gravius": 30, "aravius": 1, "hoc": 30, "illud": 30, "est": 30}}))
    findings = pf.run(path, work_dir=wd, lexicon_path=lex)["gates"]["misreadings"]["findings"]
    assert any(f.startswith("aravius:") for f in findings)


def test_a_lexicon_without_spread_cannot_screen_and_cannot_stage(tmp_path):
    wd, path = make_work(tmp_path, manifest(en=None))
    lex = tmp_path / "lex.json"
    lex.write_text(json.dumps({"files": [], "forms": {"est": 9}}))
    r = CliRunner().invoke(pf.app, [str(path), "--lexicon", str(lex)])
    assert r.exit_code == 0, r.output
    assert "rebuild it" in pf.verify(path)


def test_residue_catches_a_line_break_hyphen_never_rejoined():
    """Billuart t5: « intelli- gatur », « ver-* *santur », « vi-^[note]vorum » shipped as two words each."""
    for la in ("Quomodo intelli- gatur in ipso.", "diversis opinionibus ver-* *santur, Pontifices.",
               "Sacramentum vi-^[*ib. a. 6.*]vorum supponit.", "**V**Estes sacrae requisitae.",
               "Ecce venit dicitDominus exercituum."):
        found = pf.gate_residue(manifest(la=la, en=None))
        assert any(k in f for k in ("unjoined hyphen", "split drop cap", "capital inside a word") for f in found), la
    assert not pf.gate_residue(manifest(la="Quomodo intelligatur in ipso.^[1. Cf. q. 2.]", en=None))
    assert not pf.gate_residue(manifest(la="Ordinis praeter- et supernaturalis.", en=None))


def test_a_catchword_left_in_the_text_is_caught(tmp_path):
    """Billuart t5 pg-046: the reader noted « catchword: Pro- » and left « Pro- » as the last
    line, so the seam read « ProProbatur »."""
    work = tmp_path / "w"
    (work / "diplomatic").mkdir(parents=True)
    (work / "work.json").write_text('{"page_files": {"dir": "diplomatic"}}')
    (work / "diplomatic/pg-001.md").write_text("R. Negativè.\n\nPro-\n<!-- notes: catchword: Pro-; joins-next: hyphen -->")
    (work / "diplomatic/pg-002.md").write_text("Probatur: Implicat.\n<!-- notes: catchword: none -->")
    (work / "diplomatic/pg-003.md").write_text("ſuum actum,\n<!-- notes: catchword: actum, -->")
    (work / "diplomatic/pg-004.md").write_text("actum, qui ei.\n<!-- notes: catchword: none -->")
    found = pf.gate_catchword(work)
    assert [f.split(":")[0] for f in found] == ["pg-001", "pg-003"]
    (work / "diplomatic/pg-001.md").write_text("R. Negativè. Pro-\n<!-- notes: catchword: Probatur; joins-next: hyphen -->")
    (work / "diplomatic/pg-002.md").write_text("batur: Implicat.\n<!-- notes: catchword: none -->")
    assert [f.split(":")[0] for f in pf.gate_catchword(work)] == ["pg-003"]


def test_long_s_swap_trusts_only_forms_two_sources_attest(tmp_path):
    """A misread one live work carries (poftea, staged once) must not count as a word for the
    f/long-s swap screen either: it trusts the same vocabulary as the misreadings screen."""
    wd, path = make_work(tmp_path, manifest(la="Hoc est.", en=None))
    _swap_work(wd, "Et poftea venit.\n")
    lex = tmp_path / "lex.json"
    lex.write_text(json.dumps({"files": [], "forms": {"postea": 900, "poftea": 2, "hoc": 9, "est": 9},
                               "spread": {"postea": 30, "poftea": 1, "hoc": 30, "est": 30}}))
    findings = pf.run(path, work_dir=wd, lexicon_path=lex)["gates"]["long-s-swap"]["findings"]
    assert any("'poftea' is no word" in f for f in findings), findings


def test_scripts_a_work_dir_does_not_name_are_findings(tmp_path):
    from exscriptor.preflight import gate_scripts
    for name in ("build_structure.py", "fix_pages.py", "edition_rules.py"):
        (tmp_path / name).write_text("")
    assert gate_scripts(tmp_path) == []  # a legacy work (no work.json) keeps its scripts
    (tmp_path / "work.json").write_text(json.dumps({"structure_builder": "build_structure.py",
                                                     "scripts": {"edition_rules.py": "the print's ligatures; expand"}}))
    assert [f.split(":")[0] for f in gate_scripts(tmp_path)] == ["fix_pages.py"]


def test_a_named_script_may_not_be_the_reader(tmp_path):
    # Correctorium (2026-12-10): read_pages.py, named in work.json, read 432 pages past every page gate
    from exscriptor.preflight import gate_scripts
    (tmp_path / "read_pages.py").write_text("import urllib.request\nURL = 'https://generativelanguage.googleapis.com/v1beta'\n")
    (tmp_path / "fix_pages.py").write_text("p = here / 'diplomatic' / name\np.write_text(text)\n(here / 'diplomatic' / n).write_text(t)\n")
    (tmp_path / "edition_rules.py").write_text("def rules(text):\n    return text  # reads diplomatic, writes nothing; openrouter_transcribe.py made the drafts\n")
    (tmp_path / "work.json").write_text(json.dumps({"scripts": {n: "what it does" for n in ("read_pages.py", "fix_pages.py", "edition_rules.py")}}))
    found = gate_scripts(tmp_path)
    assert [f.split(":")[0] for f in found] == ["fix_pages.py", "read_pages.py"]
    assert "writes page files" in found[0] and "calls a model API" in found[1]


def test_a_work_that_drops_a_layer_declares_its_voices_and_keeps_to_them(tmp_path):
    from exscriptor.preflight import gate_voices
    pages = {"pg-001": "<<<A>>>\nARTICULUS I.\n\nThomas dicit.\n<<<END A>>>\n<<<B>>>\nHaec sunt verba eorum.\n<<<END B>>>",
             "pg-002": "<<<A>>>\nARTICULUS II.\n\nItem dicit. Ad hoc corruptor nihil dicit.\n<<<END A>>>"}
    (tmp_path / "work.json").write_text(json.dumps({"page_files": {"dir": "diplomatic"}}))
    assert gate_voices(tmp_path, pages) == []                      # one voice: nothing to declare
    (tmp_path / "work.json").write_text(json.dumps({"page_files": {}, "drop_layers": ["B"]}))
    assert gate_voices(tmp_path, pages) == []                      # a legacy work is not asked
    cfg = {"page_files": {"dir": "diplomatic"}, "drop_layers": ["B"]}
    (tmp_path / "work.json").write_text(json.dumps(cfg))
    assert "declares no voice rules" in gate_voices(tmp_path, pages)[0]
    assert gate_voices(tmp_path, {"pg-001": "Textus.\n<<<B>>>\nErrata.\n<<<END B>>>"}) == []   # matter kept out, not a voice
    cfg["voices"] = {"never": {"A": [r"\bcorruptor"]}, "unit": r"^ARTICULUS\b", "order": ["A", "B"]}
    (tmp_path / "work.json").write_text(json.dumps(cfg))
    found = gate_voices(tmp_path, pages)
    assert len(found) == 2 and "pg-002 [A]: « corruptor »" in found[0] and "its zones run A" in found[1]


def test_a_new_work_read_from_scans_answers_to_the_spot_check(tmp_path, monkeypatch):
    # Correctorium (2026-12-10): staged with no spot-check, and the gate said « not run » and passed
    monkeypatch.setattr(pf.validate, "gate_server_validate", lambda m, **k: ([], {"valid": True, "errors": 0, "warnings": 0, "screen_findings": 0}))
    wd, path = make_work(tmp_path, manifest(en=None))
    assert not pf.run(path, work_dir=wd)["gates"]["spot-check"]["passed"]      # asked, scans or none
    (wd / "work.json").write_text(json.dumps({"page_files": {"dir": "diplomatic"}}))
    (wd / "pages").mkdir()
    (wd / "pages" / "pg-001.jpg").write_bytes(b"scan")
    assert not pf.run(path, work_dir=wd)["gates"]["spot-check"]["passed"]


def test_an_edit_batch_answers_only_for_the_defects_it_adds(tmp_path, monkeypatch):
    """Scotus Academicus V and VII (2026-12-04): fixing a misread in a section that
    still held a ⟦…⟧ or a seam failed preflight, so 66 good fixes were held back."""
    wd = tmp_path / "work"
    (wd / "manifests").mkdir(parents=True)
    live = "Primum ⟦?⟧ argumentum tacit hoc."
    def edit(content):
        return {"title": "X", "summary": "Corrections.", "works": [{"slug": "w", "import_mode": "edit",
                "operations": [{"op": "put_text", "section_id": 12, "language": "la",
                                "content": content, "expected_text_id": 7}]}]}
    mp = wd / "manifests" / "fix-v1.json"
    monkeypatch.setattr(pf, "live_before", lambda m, api=None: {(12, "la"): live})
    mp.write_text(json.dumps(edit("Primum ⟦?⟧ argumentum facit hoc.")))
    rep = pf.run(mp, work_dir=wd)
    assert rep["gates"]["residue"]["passed"] and rep["gates"]["residue"]["preexisting"]
    assert rep["info"]["ratchet"]["preexisting"] == {"residue": 1}
    # a defect the batch adds still fails, beside the one it found
    mp.write_text(json.dumps(edit("Primum ⟦?⟧ argumentum ⟦??⟧ facit hoc.")))
    assert not pf.run(mp, work_dir=wd)["gates"]["residue"]["passed"]
    # without the live text (offline, or replaced since), the whole section answers
    monkeypatch.setattr(pf, "live_before", lambda m, api=None: {})
    mp.write_text(json.dumps(edit("Primum ⟦?⟧ argumentum facit hoc.")))
    assert not pf.run(mp, work_dir=wd)["gates"]["residue"]["passed"]


def test_before_manifest_excuses_only_texts_whose_live_version_was_read():
    m = {"works": [{"slug": "w", "import_mode": "edit", "operations": [
        {"op": "put_text", "section_id": 1, "language": "la", "content": "new", "expected_text_id": 5},
        {"op": "put_text", "section_id": 2, "language": "la", "content": "stale", "expected_text_id": 6},
        {"op": "update_section", "section_id": 1, "set": {"title": "T"}}]}]}
    bm = pf.before_manifest(m, {(1, "la"): "old"})
    assert bm["works"][0]["operations"] == [
        {"op": "put_text", "section_id": 1, "language": "la", "content": "old", "expected_text_id": 5}]


def test_measured_false_alarms_are_exempt():
    """Live audit 2026-12-05 (precision.md): each pattern was judged legitimate on the live text."""
    from exscriptor import seams
    # Greek opens sentences in lower case and ends a question with « ; »
    grc = "ἦ γάρ;\n\nκαὶ μάλα, ἔφη."
    assert seams.seam_violations(grc, language="grc") == []
    assert seams.seam_violations(grc, language="la")  # the Latin test is unchanged
    # a blockquote continuing the sentence before it
    assert seams.seam_violations("Sic enim inquit,\n\n> nemo promittat quod non habet.") == []
    # a note closed with a German quotation mark
    assert seams.note_violations("Text.^[Vgl. „Die Kirche.“]") == []
    # the print's own repeats: a Parallela list, a one-line bold heading
    rep = "*Parallela: I Sent., dist. 3, q. 1, a. 1; De Ver., q. 10, a. 7; Cont. Gent. III, 47; De Pot., q. 9, a. 9.*"
    m = {"works": [{"slug": "w", "sections": [
        {"section_key": f"a{i}", "texts": [{"language": "la", "content": f"Articulus {i}.\n\n{rep}"}]} for i in (1, 2)]}]}
    assert pf.gate_duplicates(m) == []
    # a Greek text or a one-block source has its own paragraphs; notes by the translator are not the print's
    assert pf.parity({"grc": "α.\n\nβ.", "en": "A."}) == []
    assert pf.parity({"la": "Unum.", "en": "One.\n\nTwo."}) == []
    assert pf.parity({"la": "Verba.", "en": "Words.^[Translator's note: a gloss.]"}) == []
    # assemble numbers a section's notes, the editor's among them (Billuart II, 2026-12-23)
    assert pf.parity({"la": "Verba.^[4. Editor's note: the print reads verbo; read verba.]", "en": "Words."}) == []
    # « in XXX Moral. »: a book number, not a placeholder
    assert not re.search(pf.XXX_PLACEHOLDER, "Gregorius in XXX *Moral.* docet.")
    # an Editor's note quotes the misread on purpose
    ed = {"works": [{"slug": "w", "sections": [{"section_key": "s", "texts": [{"language": "la",
          "content": "Verbum praedictum.^[Editor's note: the print reads *praeAictum*; read *praedictum*.]"}]}]}]}
    assert not any("capital inside a word" in f for f in pf.gate_residue(ed))


def test_the_digraph_ae_is_not_a_drop_cap():
    from exscriptor.expand import DROP_CAP_SMALL
    assert not DROP_CAP_SMALL.search("AEgyptiis datum est.")
    assert DROP_CAP_SMALL.search("DIco primo.")


def test_a_roman_chapter_with_its_verse_is_a_numeral():
    from exscriptor.orthography_screen import ROMAN_RE
    assert ROMAN_RE.match("IV³⁰")


def test_an_inverted_note_opener_is_residue():
    from exscriptor import preflight as pf
    m = {"works": [{"sections": [{"section_key": "s1", "texts": [
        {"language": "la", "content": "vt patet [^1 Aug. de Trin.] in fine.", "role": "transcription"}]}]}]}
    assert any("inverted note opener" in f for f in pf.gate_residue(m))
    m["works"][0]["sections"][0]["texts"][0]["content"] = "vt patet^[1 Aug. de Trin.] in fine."
    assert not any("inverted note opener" in f for f in pf.gate_residue(m))


def test_a_waiver_survives_a_regenerated_corpus_count():
    from exscriptor.preflight import waiver_key
    a = "cauſa: once in the batch, one letter from 'causa' (12905 in the corpus): a likely misreading"
    b = "cauſa: once in the batch, one letter from 'causa' (12,977 in the corpus): a likely misreading"
    assert waiver_key("misreadings", a) == waiver_key("misreadings", b)
    assert waiver_key("misreadings", a) != waiver_key("misreadings", a.replace("cauſa", "caufa"))


def test_every_unknown_word_needs_a_verdict_and_a_misread_one_fails(tmp_path):
    # Lexicon audit pass 3 (2026-12-06): 3,974 live nonwords no frequent neighbour exposed,
    # staged as late as 2026-12-01; readers excused print confusions as variant spellings.
    la = "Infirmus agrotare dicitur. Lindanus docet. Corpus coaretatur."
    wd, path = make_work(tmp_path, manifest(la=la, en=None))
    lex = tmp_path / "lex.json"
    data = json.loads(corpus_lexicon({"infirmus": 9, "dicitur": 9, "docet": 9, "corpus": 9,
                                      "aegrotare": 80, "coarctatur": 60}))
    data["verdicts"] = {"accepted": [], "rejected": {"coaretatur": "coarctatur"}}
    lex.write_text(json.dumps(data))
    found = {f.split(":")[0]: f for f in pf.run(path, work_dir=wd, lexicon_path=lex)["gates"]["unknown"]["findings"]}
    assert set(found) == {"agrotare", "lindanus", "coaretatur"}
    assert "'aegrotare' is a word" in found["agrotare"] and "judged a misread" in found["coaretatur"]
    # A genuine verdict settles a name; one a print confusion contradicts needs a reading on the scan.
    (wd / "lexicon-verdicts.tsv").write_text(
        "form\tverdict\tcorrection\tnote\nlindanus\tname\t\tLindanus, Bishop of Roermond\n"
        "agrotare\tgenuine\t\tvariant spelling\n")
    found = {f.split(":")[0]: f for f in pf.run(path, work_dir=wd, lexicon_path=lex)["gates"]["unknown"]["findings"]}
    assert set(found) == {"agrotare", "coaretatur"} and "read the site on the scan" in found["agrotare"]
    (wd / "lexicon-verdicts.tsv").write_text(
        "lindanus\tname\t\t\nagrotare\tgenuine\t\tscan: pg-12 prints agrotare, a printer's form\n"
        "coaretatur\tgenuine\t\tscan: pg-14 reads so\n")
    # The note is the judge's word (Correctorium, 2026-12-11: 1,573 « scan: » notes and no read):
    # a recorded read gives the form, or the leaf OCR has it.
    found = {f.split(":")[0]: f for f in pf.run(path, work_dir=wd, lexicon_path=lex)["gates"]["unknown"]["findings"]}
    assert set(found) == {"agrotare", "coaretatur"} and "no recorded read gives it" in found["agrotare"]
    (wd / "tmp").mkdir(exist_ok=True)
    (wd / "tmp" / "facsimile-ocr.json").write_text(json.dumps({"pg-012.jpg": "Infirmus agro-\ntare dicitur", "pg-014.jpg": "coaretatur"}))
    assert pf.run(path, work_dir=wd, lexicon_path=lex)["gates"]["unknown"]["passed"]


def test_unknown_words_in_an_editors_note_are_its_english(tmp_path):
    wd, path = make_work(tmp_path, manifest(la="Corpus docet.^[Editor's note: the print reads corpvs.]", en=None))
    lex = tmp_path / "lex.json"
    lex.write_text(json.dumps({**json.loads(corpus_lexicon({"corpus": 9, "docet": 9})),
                               "verdicts": {"accepted": [], "rejected": {}}}))
    assert pf.run(path, work_dir=wd, lexicon_path=lex)["gates"]["unknown"]["passed"]


def test_a_numbered_or_footnote_tail_editors_note_is_english_too(tmp_path):
    """Live works number their notes (``^[10. Editor's note: …]``) and a note inside a footnote is
    its bracketed tail: the print's form quoted there is no unknown word (Alvarez, 2026-12-06)."""
    la = ("Auxilium efficax^[10. Editor's note: the print reads afficax; read efficax.] "
          "docet.^[3. Corpus docet. [Editor's note: the print reads corpvs; read corpus.]]")
    wd, path = make_work(tmp_path, manifest(la=la, en=None))
    lex = tmp_path / "lex.json"
    lex.write_text(json.dumps({**json.loads(corpus_lexicon({"corpus": 9, "docet": 9, "auxilium": 9, "efficax": 9})),
                               "verdicts": {"accepted": [], "rejected": {}}}))
    gate = pf.run(path, work_dir=wd, lexicon_path=lex)["gates"]["unknown"]
    assert gate["passed"], gate


def test_latex_left_in_the_text_is_residue():
    assert pf.gate_residue(manifest(la=r"Primum $\mathrm{x}$ argumentum.\newpage", en=None))


def test_a_waiver_cannot_claim_pre_existing_the_ratchet_decides(tmp_path):
    """1,757 of 5,859 waivers in scriptorium said 'pre-existing in the live text': the ratchet
    measures that against the live text itself, so the claim waives nothing."""
    m = manifest(en=None)
    m["works"][0]["sections"][0]["texts"][0]["content"] = "Textus primus est.\n\nsed continuatio sequitur."
    wd, path = make_work(tmp_path, m)
    [finding] = pf.run(path, work_dir=wd)["gates"]["seams"]["findings"]
    (wd / "preflight-waivers.json").write_text(json.dumps(
        [{"gate": "seams", "finding": finding, "reason": "Pre-existing in the live text: unchanged"}]))
    rep = pf.run(path, work_dir=wd)
    assert not rep["gates"]["seams"]["passed"]
    assert rep["gates"]["seams"]["waiver_refused"] == {finding: "a pre-existing finding is the ratchet's to "
                                                                "measure against the live text, not a waiver's"}


def test_a_page_list_refresh_carries_the_live_gaps_without_owning_them():
    """An edit batch re-sends the live page list with shifted offsets: a leaf the live list never
    filed is the live work's gap (Salmanticenses I, 2026-12-06), unless the batch's list differs."""
    pages = [{"filename": f"pg-{n:03d}.jpg", "section_path": ["a"], "sequence": i, "text_offset": i}
             for i, n in enumerate((1, 2, 4, 5))]
    m = {"works": [{"slug": "w", "import_mode": "edit",
                    "operations": [{"op": "set_facsimile", "pages": pages}]}]}
    live = {p["filename"] for p in pages}
    gaps = pf.refreshed_coverage(m, set(), leaves=lambda slug: live)
    assert gaps and gaps == facsimile.coverage_errors(m["works"][0])
    assert pf.refreshed_coverage(m, set(), leaves=lambda slug: live | {"pg-003.jpg"}) == []


def test_a_numbered_editors_note_counts_for_an_escalated_reading():
    # Álvarez pg-070 (2026-12-06): the assembler numbers notes, ^[12. Editor's note: ...]
    from exscriptor.preflight import escalations_without_note
    final = "argumentum^[12. Editor's note: argumentum is restored where ink obscures the middle letters.]"
    row = {"id": "x", "unit": "pg-070", "verdict": "editorial-note", "escalate": True, "final": final}
    assert not escalations_without_note([row], {"pg-070": f"hoc {final} est"}, {})
    # Álvarez pg-560: the row's final is the note itself
    note = "Editor's note: the second numeral is obscured by ink; 86 is read from the argument."
    page = f"infra,^[⟦M⟧ *Diſp. 86.*]^[{note}] intelligendum"
    assert not escalations_without_note([dict(row, unit="pg-560", final=note)], {"pg-560": page}, {})


def test_note_numbers_that_count_alike_but_number_apart():
    # Lennerz thesis 21, batch 920: the English numbered each note one behind the Latin
    la = "sin»^[1047. Conc. Trid.] Lord»^[1048. Ibid.]"
    en = "sin”^[1046. Conc. Trid.] Lord”^[1047. Ibid.]"
    assert pf.parity({"la": la, "en": en}) == ["note numbers differ from note 1: en=1046, la=1047"]
    assert pf.parity({"la": la, "en": en.replace("1047.", "1048.").replace("1046.", "1047.")}) == []


def test_stub_blocks_and_greek_in_the_latin_slot():
    def sec(**t):
        return {"works": [{"sections": [{"section_key": "c1", "texts": [
            {"language": k, "content": v} for k, v in t.items()]}]}]}
    greek = "Σημεῖον δέ· καὶ γὰρ τὰς ἐνστάσεις οὕτω φέρομεν, ὡς κατὰ παντὸς ἐρωτώμενοι."
    # Aristotle Greek, 1106: the Bekker text staged in the Latin slot beside the Greek
    out = pf.gate_residue(sec(grc=greek, la=greek + " Quoniam autem impossibile est aliter se habere."))
    assert any("Greek sentence" in f and "[la]" in f for f in out)
    # Leonine Physics quotes its Greek lemma inside the Latin: no Greek text beside it
    assert pf.gate_residue(sec(la=greek + "\n\nSignum autem.")) == []
    # De caelo, 1107: a marginal number set as a block; a marked heading is a heading
    assert any("only a numeral" in f for f in pf.gate_residue(sec(grc="2\n\n" + greek)))
    assert pf.gate_residue(sec(la="**§. I.**\n\nSignum autem.")) == []


def test_a_pilcrow_left_in_the_text_is_residue():
    # Soto, batch 874: the print's ¶ staged as a character; house style rule 2 makes it a break
    m = {"works": [{"sections": [{"section_key": "c1", "texts": [
        {"language": "la", "content": "nec est ullum inconveniens.\n\n¶ Ex quo resolvitur."}]}]}]}
    assert any("pilcrow" in f for f in pf.gate_residue(m))


def test_milestones_are_not_text_to_the_gates_but_reach_the_platform(tmp_path, monkeypatch):
    """A Bekker milestone glued to its word (vetera-novis#689) is no lower-case
    start, no unknown word and no alignment change; the platform still gets it."""
    sent = []
    monkeypatch.setattr(pf.validate, "gate_server_validate",
                        lambda m, **k: (sent.append(m), ([], {"valid": True}))[1])
    la = "{{16a1}}Primum argumentum est hoc.^[1. Arist.]\n\n{{16a2}}Secundum sic {{16a3}}procedit."
    wd, path = make_work(tmp_path, manifest(la=la, en=None))
    rep = pf.run(path, work_dir=wd)
    assert rep["gates"]["seams"]["passed"], rep["gates"]["seams"]
    assert rep["gates"]["residue"]["passed"], rep["gates"]["residue"]
    assert "{{16a3}}procedit" in json.dumps(sent[0])
    assert al.without_milestones({"content": la, "title": "{{x}}"}) == {
        "content": "Primum argumentum est hoc.^[1. Arist.]\n\nSecundum sic procedit.", "title": "{{x}}"}


def test_scripture_gate_asks_for_a_link_and_names_the_command(tmp_path):
    from exscriptor import scripture
    m = manifest(la="Ut dicitur Rom. 5, 12.", en="As is said in Rom. 5:12.")
    wd, path = make_work(tmp_path, m)
    rep = pf.run(path, work_dir=wd)
    g = rep["gates"]["scripture"]
    assert not g["passed"] and len(g["findings"]) == 2, g
    assert g["fix"].startswith(f"python3 -m exscriptor.scripture link {path}")
    r = CliRunner().invoke(scripture.app, ["link", str(path)])
    assert r.exit_code == 0 and "2 Scripture citation(s) linked" in r.output, r.output
    rep = pf.run(path, work_dir=wd)
    assert rep["gates"]["scripture"]["passed"] and rep["gates"]["parity"]["passed"]
    # a citation the translation does not print is no finding: linking it would break parity
    wd, path = make_work(tmp_path, manifest(la="Ut dicitur Rom. 5, 12.", en="As is said."))
    assert pf.run(path, work_dir=wd)["gates"]["scripture"]["passed"]


def test_library_gate_asks_for_a_link_to_a_library_work(tmp_path):
    from exscriptor import scripture
    m = manifest(la="Ut docet S. Thomas 1. p. q. 19. art. 4, et Rom. 5, 12.", en="As St. Thomas teaches, I, q. 19, a. 4, and Rom. 5:12.")
    wd, path = make_work(tmp_path, m)
    rep = pf.run(path, work_dir=wd)
    g = rep["gates"]["library"]
    assert not g["passed"] and len(rep["gates"]["scripture"]["findings"]) == 2
    assert [f.split(": ", 1)[1] for f in g["findings"]] == [
        "unlinked '1. p. q. 19. art. 4' -> summa-theologiae:pars.I/quaestio.19/articulus.4",
        "unlinked 'I, q. 19, a. 4' -> summa-theologiae:pars.I/quaestio.19/articulus.4"]
    assert g["fix"].startswith(f"python3 -m exscriptor.scripture link {path}")
    r = CliRunner().invoke(scripture.app, ["link", str(path)])
    assert r.exit_code == 0 and "2 Scripture citation(s) linked, 2 of other library works" in r.output, r.output
    rep = pf.run(path, work_dir=wd)
    assert rep["gates"]["library"]["passed"] and rep["gates"]["scripture"]["passed"] and rep["gates"]["parity"]["passed"]


def test_scripture_gate_waives_one_finding_with_a_reason(tmp_path):
    wd, path = make_work(tmp_path, manifest(la="Gen. 1, 1 et Rom. 5, 12.", en=None))
    findings = pf.run(path, work_dir=wd)["gates"]["scripture"]["findings"]
    (wd / "preflight-waivers.json").write_text(json.dumps(
        [{"gate": "scripture", "finding": findings[0], "reason": "a person's name in this print, not Genesis"}]))
    g = pf.run(path, work_dir=wd)["gates"]["scripture"]
    assert [w["finding"] for w in g["waived"]] == findings[:1] and g["findings"] == findings[1:]


def test_scripture_gate_leaves_an_edit_the_citations_the_live_text_already_had(tmp_path, monkeypatch):
    wd = tmp_path / "work"
    (wd / "manifests").mkdir(parents=True)
    def edit(content):
        return {"title": "X", "summary": "Corrections.", "works": [{"slug": "w", "import_mode": "edit",
                "operations": [{"op": "put_text", "section_id": 12, "language": "la",
                                "content": content, "expected_text_id": 7}]}]}
    mp = wd / "manifests" / "fix-v1.json"
    monkeypatch.setattr(pf, "live_before", lambda m, api=None: {(12, "la"): "Ut Rom. 5, 12 dicit, tacit."})
    mp.write_text(json.dumps(edit("Ut Rom. 5, 12 dicit, facit.")))
    g = pf.run(mp, work_dir=wd)["gates"]["scripture"]
    assert g["passed"] and g["preexisting"]
    mp.write_text(json.dumps(edit("Ut Rom. 5, 12 dicit, facit; Gen. 1, 1.")))
    assert pf.run(mp, work_dir=wd)["gates"]["scripture"]["findings"] == ["section-12 [la]: unlinked 'Gen. 1, 1' -> genesis:1:1"]


def test_scripture_gate_reads_a_translation_against_its_live_source(tmp_path):
    live = {"slug": "w", "sections": [{"id": 2, "section_type": "quaestio",
                                       "texts": {"la": {"content": "Ut [[Rom. 5, 12|epistula-ad-romanos:5:12]]."}}}]}
    src = tmp_path / "live.json"
    src.write_text(json.dumps(live))
    m = {"works": [{"slug": "w", "import_mode": "append_texts", "sections": [
        {"section_key": "section-2", "texts": [text("en", "As Rom. 5:12.", "translation")]}]}]}
    assert pf.gate_scripture(m, [live]) == ["section-2 [en]: unlinked 'Rom. 5:12' -> epistula-ad-romanos:5:12"]
    live["sections"][0]["texts"]["la"]["content"] = "Ut Rom. 5, 12."  # plain live Latin: nothing to match
    assert pf.gate_scripture(m, [live]) == []


LINKED = ("[[I Cor. 13, 1-3|epistula-i-ad-corinthios:13:1-13:3]] et [[Rom. 5, 12|epistula-ad-romanos:5:12]] "
          "et [[Matth. 16, 18|matthaeus:16:18]] docent quod caritas omnium virtutum forma est.")


def test_source_order_reads_a_linked_citation_as_its_display():
    flow = ["DISPUTATIO III", P1, P2, "SECTIO II Utrum ens habeat passiones",
            scripture_plain(LINKED), P4]
    assert pf.gate_source_order(two_sections(f"{P1}\n\n{P2}", f"{LINKED}\n\n{P4}"), flow) == []


def test_facsimile_start_reads_a_linked_opening_as_its_display():
    # an apparatus paragraph that is all citations: read with its targets, the leaf looks foreign
    from exscriptor import scripture
    cited = "; ".join(f"Gen. {c}, 1" for c in range(1, 21)) + "."
    linked, found = scripture.link(cited, scripture.index())
    assert len(found) == 20
    m = two_sections(f"{P1}\n\n{P2}", f"{linked}\n\n{P4}")
    m["works"][0]["facsimile"] = [
        {"filename": "pg-1.jpg", "section_path": "d/s1", "sequence": 0, "page_label": "p. 1", "text_offset": 0},
        {"filename": "pg-2.jpg", "section_path": "d/s2", "sequence": 0, "page_label": "p. 2", "text_offset": 0}]
    ocr = {"pg-1.jpg": f"{P1} {P2}", "pg-2.jpg": f"Utrum ens habeat passiones {cited} {P4}"}
    assert pf.gate_facsimile_start(m, ocr) == []


def scripture_plain(text):
    from exscriptor import scripture
    return scripture.plain(text)


def test_scripture_fix_names_a_command_that_runs(tmp_path):
    wd, path = make_work(tmp_path, manifest(la="Rom. 5, 12.", en=None))
    plain = pf.scripture_fix(path, wd, manifest(en=None), [tmp_path / "live.json"])
    assert plain == f"python3 -m exscriptor.scripture link {path} --source {tmp_path / 'live.json'}, then preflight again"
    (wd / "BUILD.json").write_text(json.dumps({path.name: {"sha256": "x", "inputs": "y"}}))
    assert pf.scripture_fix(path, wd, manifest(en=None)) == f"python3 -m exscriptor.build {wd} --languages la --force"
    assert pf.scripture_fix(path, wd, manifest()) == f"python3 -m exscriptor.build {wd} --languages la,en --force"
    edit = {"works": [{"slug": "w", "import_mode": "edit", "operations": [
        {"op": "put_text", "section_id": 1, "language": "la", "content": "Rom. 5, 12.", "expected_text_id": 2},
        {"op": "set_facsimile", "pages": [{"filename": "p1.jpg", "text_offset": 0}]}]}]}
    assert pf.scripture_fix(tmp_path / "fix-v1.json", tmp_path, edit) == (
        "this manifest anchors page scans to its text, so linking in place would move them: "
        "the builder that wrote it must link before it anchors (exscriptor.scripture.link_manifest)")


def test_a_relation_at_the_top_of_work_json_is_refused_because_no_builder_reads_it(tmp_path):
    # Knapwell (2026-12-11): "relations" beside "manifest", not inside manifest.work; the work went live unrelated
    from exscriptor.preflight import misplaced_work_fields
    (tmp_path / "work.json").write_text(json.dumps({"manifest": {"work": {"relations": [{"relation_type": "commentary_on"}]}}}))
    assert misplaced_work_fields(tmp_path) == []
    (tmp_path / "work.json").write_text(json.dumps({"relations": [{"relation_type": "commentary_on"}], "manifest": {"work": {}}}))
    assert "manifest.work.relations" in misplaced_work_fields(tmp_path)[0]


def test_the_ratchet_counts_a_finding_whose_example_holds_an_apostrophe():
    """« 4 × unpaired_quotes near "…partes.' with no closing »…" »: repr quotes the example with " there, and the
    live text's five of the same kind were not recognised (Franzelin De Deo uno, 2026-12-13)."""
    live = "section-12439 [en]: 5 × unpaired_quotes near '…knows every truth.* « The divine essence…'"
    now = 'section-12439 [en]: 4 × unpaired_quotes near "…itas partes.\' with no closing »; read…"'
    assert pf._ratchet_key("text-screen", live) == ("section-12439 [en]: unpaired_quotes", 5)
    assert pf._ratchet_key("text-screen", now) == ("section-12439 [en]: unpaired_quotes", 4)


def test_the_ratchet_counts_a_lower_case_numeral_whatever_example_it_quotes():
    """The finding quotes its first match; a batch that capitalizes « cap. xiv » leaves « q. xlii » first, and the
    live text's six were not recognised (Ferrariensis on the Contra Gentiles IV, notes restored, 2026-12-14)."""
    tail = "; house style rule 1: `expand run` capitalizes them; `python3 -m exscriptor.house citations <files>` for a translation)"
    live = "section-8388 [la]: 6 × lower-case roman numeral in a citation ('cap. xiv'" + tail
    now = "section-8388 [la]: 2 × lower-case roman numeral in a citation ('q. xlii'" + tail
    assert pf._ratchet_key("residue", live)[0] == pf._ratchet_key("residue", now)[0]
    assert (pf._ratchet_key("residue", live)[1], pf._ratchet_key("residue", now)[1]) == (6, 2)


def test_parity_counts_links_not_every_doubled_bracket():
    """Bañez, Spanish: « [[Cayetano](/works/…)] » is a bracketed Markdown link, and was counted as a citation."""
    la = "Et probatur ex illo [[Luc. 10|lucas:caput.10]]: Qui vos audit."
    es = "Cf. Thomas de Vio [[Cayetano](/works/caietani)], q. 1. Y se demuestra por [[Lucas 10|lucas:caput.10]]."
    assert not [f for f in pf.parity({"la": la, "es": es}) if f.startswith("links")]
    assert [f for f in pf.parity({"la": la, "es": es.replace("[[Lucas 10|lucas:caput.10]]", "Lucas 10")})] == ["links differ: es=0, la=1"]


def test_parity_counts_no_footnote_definition_as_a_block():
    # Bernard, De gratia et libero arbitrio, with Watkin Williams's English: his notes are more than the Latin's
    la = "Primum.\n\nSecundum.\n\n[^1]: Rom. VIII, 26."
    en = "First.\n\nSecond.\n\n[^1]: Prevented.\n\n[^2]: Rom. viii. 26."
    assert not [f for f in pf.parity({"la": la, "en": en}) if f.startswith("blocks")]
    three = "Primum.\n\nSecundum.\n\nTertium.\n\n[^1]: Rom. VIII, 26."
    assert pf.parity({"la": three, "en": en})[0].startswith("blocks differ")  # a paragraph more still counts


def test_link_targets_refuses_a_link_its_words_contradict():
    """Hurtado, « Psalm. 8 » linked to Psalm 81, 6 (unlink-2, 2026-12-14): a link past the print's numeral."""
    m = {"works": [{"slug": "w", "sections": [{"section_key": "s", "texts": [
        {"language": "la", "content": "Obiicies [[Psalm. 8|psalmi:81:6]]. Et [[Psalm. 81|psalmi:caput.81]]."}]}]}]}
    found = pf.gate_link_targets(m)
    assert len(found) == 1 and "'Psalm. 8' -> psalmi:81:6, where the words read as psalmi:caput.8" in found[0], found
    assert "link-targets" in pf.RATCHET


def test_a_waiver_matches_its_finding_whatever_the_greek_accent_code_point():
    from exscriptor.preflight import waiver_key
    oxia = "x block 1: TAIL-TERMINAL: 'no sentence-terminal: \u1f73\u03ba \u03c4\u1ff6\u03bd'"
    tonos = oxia.replace("\u1f73", "\u03ad")
    assert waiver_key("seams", oxia) == waiver_key("seams", tonos)


def _bekker(lines):
    return " ".join(f"{{{{{l}}}}}w" for l in lines)


def _col(p, c, a, b):
    return [f"{p}{c}{n}" for n in range(a, b + 1)]


def test_continuity_finds_a_dropped_chapter_and_passes_column_turns():
    # HA IX: First1K's chapter « 49b » (632b14-633b8) dropped from the build, 2026-12-21
    whole = _col(632, "a", 1, 32) + _col(632, "b", 1, 33) + _col(633, "a", 1, 31) + _col(633, "b", 1, 30)
    lost = [r for r in whole if not ("632b14" <= r <= "632b33" or r.startswith("633a") or "633b1" <= r <= "633b8")]
    m = {"mode": "create", "works": [{"slug": "ha", "sections": [
        {"section_key": "c49", "texts": [{"language": "grc", "content": _bekker(whole[:40])}]},
        {"section_key": "c50", "texts": [{"language": "grc", "content": _bekker(whole[40:])}]}]}]}
    assert pf.gate_continuity(m) == []
    m["works"][0]["sections"][1]["texts"][0]["content"] = _bekker([r for r in lost if r in whole[40:]])
    m["works"][0]["sections"][0]["texts"][0]["content"] = _bekker([r for r in lost if r in whole[:40]])
    assert any("632b13 to 633b9" in f for f in pf.gate_continuity(m))


def test_a_run_reads_the_milestones_the_other_gates_do_not_see(tmp_path, monkeypatch):
    # the gate was handed the text already stripped of its milestones, and passed everything (Physics, 2026-12-23)
    gap, name = _bekker(["226b22", "226b23", "227a7", "227a8"]), "preflight-continuity.json"
    edit = {"schema_version": 1, "batch_slug": "x", "works": [{"slug": "x", "import_mode": "edit", "operations": [
        {"op": "put_text", "section_id": 12, "language": "la", "content": gap, "expected_text_id": 5}]}]}
    (tmp_path / "manifests").mkdir()
    path = tmp_path / "manifests" / name
    path.write_text(json.dumps(edit))
    gate = lambda: pf.run(path, work_dir=tmp_path, offline=False)["gates"]["continuity"]
    assert any("226b23 to 227a7" in f for f in gate()["findings"])
    monkeypatch.setattr(pf, "live_before", lambda m, api=None: {(12, "la"): gap})
    assert gate()["passed"] and gate()["preexisting"]  # the live text's own gap is no new defect


def test_continuity_allows_a_treatise_first_and_last_page():
    # Prior Analytics opens below its title in both columns (24a10, 24b10);
    # Peri hermeneias ends at 24b9, so its column a ends at 24a9
    opening = _col(24, "a", 10, 30) + _col(24, "b", 10, 33) + _col(25, "a", 1, 3)
    ending = _col(23, "b", 30, 33) + _col(24, "a", 1, 9) + _col(24, "b", 1, 9)
    for refs in (opening, ending):
        assert pf.reference_jumps(_bekker(refs)) == []


def test_continuity_reads_stephanus_and_sections_alone_outside_a_create():
    assert pf.reference_jumps("{{103a}} {{103b}} {{104a}} {{104b}} {{104c}} {{104d}} {{104e}} {{105a}}") == []
    assert pf.reference_jumps("{{104a}} {{104b}} {{104d}}") == [("104b", "104d")]
    # an edit batch carries chapters, not the work: no jump between them
    edit = {"mode": "edit", "works": [{"slug": "x", "sections": [
        {"section_key": "a", "texts": [{"language": "grc", "content": _bekker(_col(10, "a", 1, 5))}]},
        {"section_key": "b", "texts": [{"language": "grc", "content": _bekker(_col(20, "a", 1, 5))}]}]}]}
    assert pf.gate_continuity(edit) == []
    edit["works"][0]["sections"][0]["commented_locus"] = "x"
    edit["works"][0]["sections"][1]["texts"][0]["content"] = _bekker(["20a1", "20a9"])
    assert pf.gate_continuity(edit) == []


def test_reads_as_accepts_the_print_spelling_the_map_normalizes():
    from exscriptor import preflight as pf
    assert pf.reads_as("diffinirem", "definirem")
    assert not pf.reads_as("diffinirem", "definiret")
    assert pf.reads_as("mœret", "maeret")


def test_an_adjudication_on_the_print_outweighs_disagreeing_blind_reads(tmp_path):
    import json
    from exscriptor.preflight import adjudicated_forms, misreading_waived
    readings = {"meriturum": [("a", "meriturum"), ("b", "meruturum")]}
    assert not misreading_waived("meriturum", "blind read: meriturum", readings)
    row = {"form_flagged": "meriturum", "print_reading": "meriturum", "page_file_correct": True, "verdict": "print has the flagged form",
           "adjudicator": "opus", "evidence": "the zoom shows i in the second syllable and u in the third; the line is not ambiguous"}
    qa = tmp_path / "qa-reports"
    qa.mkdir()
    (qa / "adjudications.jsonl").write_text(json.dumps(row) + "\n")
    adj = adjudicated_forms(tmp_path)
    assert misreading_waived("meriturum", "blind read: meriturum", readings, adj)
    # an adjudication that reads another form, or says the page is wrong, settles nothing
    for bad in ({"print_reading": "meruturum"}, {"page_file_correct": False}, {"evidence": "looked fine"}, {"adjudicator": ""}):
        (qa / "adjudications.jsonl").write_text(json.dumps({**row, **bad}) + "\n")
        assert not adjudicated_forms(tmp_path)


def test_alignment_gate_reads_a_recut_original_against_the_live_translation():
    a, b, c = "α β γ δ ε ζ η θ.", "ι κ λ μ ν ξ ο π.", "ρ σ τ υ φ χ ψ ω."

    def doc(*texts):
        return {"works": [{"slug": "w", "sections": [{"section_key": "s1", "texts": [
            {"language": l, "role": r, "content": x} for l, r, x in texts]}]}]}
    live = doc(("grc", "transcription", f"{a}\n\n{b} {c}"), ("en", "translation", "One.\n\nTwo."))
    recut = doc(("grc", "transcription", f"{a} {b}\n\n{c}"))
    assert any("no alignment report" in p for p in pf.gate_alignment(recut, [], [live]))


def test_parity_names_a_note_that_left_its_block():
    """Lombard I-II, Cajetan De ente: the section's note count agreed and the pairs did not."""
    la = "Primum^[Ibid. c. 3.] verbum.\n\nSecundum verbum."
    en = "First word.\n\nSecond^[Ibid. c. 3.] word."
    assert any("footnotes move between blocks, first at block 1" in d for d in pf.parity({"la": la, "en": en}))
    assert not pf.parity({"la": la, "en": "First^[Ibid. c. 3.] word.\n\nSecond word."})


def test_a_paragraph_moved_into_another_section_keeps_its_allowance(tmp_path, monkeypatch):
    """A note restored to its own page carried its old finding into a new section, and
    preflight refused it (« sDWYZbPc », a run of Leonine sigla, 2026-12)."""
    wd = tmp_path / "work"
    (wd / "manifests").mkdir(parents=True)
    old = "Secundum hoc.\n\nPrimum ⟦?⟧ argumentum."
    monkeypatch.setattr(pf, "live_before", lambda m, api=None: {(1, "la"): old, (2, "la"): "Tertium."})
    mp = wd / "manifests" / "fix-v1.json"

    def run(*texts, extra=()):
        ops = [{"op": "put_text", "section_id": i, "language": "la", "content": c, "expected_text_id": i}
               for i, c in enumerate(texts, 1)]
        mp.write_text(json.dumps({"title": "X", "summary": "Corrections.", "works": [
            {"slug": "w", "import_mode": "edit", "operations": ops + list(extra)}]}))
        return pf.run(mp, work_dir=wd)["gates"]["residue"]

    assert run("Secundum hoc.", "Tertium.\n\nPrimum ⟦?⟧ argumentum.")["passed"]
    added = {"op": "add_sections", "sections": [{"section_key": "n", "slug": "n", "texts": [
        {"language": "la", "content": "Primum ⟦?⟧ argumentum."}]}]}
    assert run("Secundum hoc.", extra=[added])["passed"]
    # copied, not moved: the second one is new
    assert not run(old, "Tertium.\n\nPrimum ⟦?⟧ argumentum.")["passed"]
    # and a defect the move brings in is the batch's own
    assert not run("Secundum hoc.", "Tertium ⟦?⟧.\n\nPrimum ⟦?⟧ argumentum.")["passed"]


def test_a_deleted_sections_paragraph_moves_with_it(monkeypatch):
    from exscriptor import snapshot
    ops = [{"op": "delete_section", "section_id": 1, "expected_text_ids": [7]},
           {"op": "put_text", "section_id": 2, "language": "la", "content": "Tertium.\n\nPrimum.", "expected_text_id": 8}]
    m = {"works": [{"slug": "w", "operations": ops}]}
    monkeypatch.undo()  # the real live_before, on a stub platform
    monkeypatch.setattr(snapshot, "credential", lambda *a, **k: None)
    monkeypatch.setattr(snapshot, "get", lambda api, path: {"sections": [
        {"id": 1, "texts": {"la": {"id": 7, "content": "Primum."}}},
        {"id": 2, "texts": {"la": {"id": 8, "content": "Tertium."}}}]})
    before = pf.live_before(m)
    assert before == {(1, "la"): "Primum.", (2, "la"): "Tertium."}
    assert pf.moved_manifest(m, before)["works"][0]["operations"][0]["content"] == "Primum."


def test_print_reads_keeps_greek_accents():
    def doc(note):
        return {"works": [{"slug": "w", "original_language": "grc", "sections": [{"section_key": "s1", "texts": [
            {"language": "grc", "content": "βέλτιον^[Editor's note: " + note + "]"}]}]}]}
    assert pf.gate_print_reads(doc("the print reads βελτιον; read βέλτιον.")) == []
    assert pf.gate_print_reads(doc("the print reads βέλτιον; read βέλτιον."))  # oxia or tonos, the same word


def _reviews(wd, record, **defect):
    (wd / "spotcheck" / f"translation-{record['target']}.reviews.jsonl").write_text("".join(json.dumps({
        "id": t["id"], "pair_sha256": t["pair_sha256"], "critic": "critic-en", "verdict": "faithful",
        "negation_ok": True, "completeness_ok": True, "terminology_ok": True,
        "note": f"Compared every clause of pair {t['id']} with its source.", **defect,
    }) + "\n" for t in record["tasks"]))


def test_independent_reading_is_required_of_a_create_batch_and_cannot_be_waived(tmp_path):
    wd, path = make_work(tmp_path, manifest())
    rep = pf.run(path, work_dir=wd)
    assert not rep["gates"]["spot-check"]["passed"] and not rep["gates"]["spot-check-translation"]["passed"]
    assert f"sample-translation {path} --target en" in rep["gates"]["spot-check-translation"]["findings"][0]
    (wd / "preflight-waivers.json").write_text(json.dumps(
        [{"gate": g, "finding": f, "reason": "I read it, it is fine"}
         for g in ("spot-check", "spot-check-translation") for f in rep["gates"][g]["findings"]]))
    again = pf.run(path, work_dir=wd)["gates"]
    assert not again["spot-check"]["passed"] and not again["spot-check-translation"]["passed"]


def test_independent_reading_is_required_of_an_appended_translation(tmp_path):
    from exscriptor import spotcheck as sc

    m = manifest()
    m["works"][0]["import_mode"] = "append_texts"
    m["works"][0]["sections"][0]["texts"] = m["works"][0]["sections"][0]["texts"][1:]
    live = manifest(en=None)
    wd, path = make_work(tmp_path, m)
    src = tmp_path / "live.json"
    src.write_text(json.dumps(live))
    gates = pf.run(path, work_dir=wd, sources=[src])["gates"]
    assert gates["spot-check"]["passed"]                       # no original text is brought
    assert f"--source {src} --target en" in gates["spot-check-translation"]["findings"][0]
    _reviews(wd, sc.sample_translation(path, sources=[src]))
    assert pf.run(path, work_dir=wd, sources=[src])["gates"]["spot-check-translation"]["passed"]


def test_independent_reading_of_a_digital_source_is_its_settled_collation(tmp_path):
    from exscriptor import second_witness as sw

    m = manifest(en=None)
    m["sources"] = [{"source_key": "ed-1900", "metadata": {"digital_text": "a transcription"}}]
    wd, path = make_work(tmp_path, m)
    rep = pf.run(path, work_dir=wd)
    assert rep["gates"]["spot-check"]["passed"] and not rep["gates"]["witness"]["passed"]
    (wd / "preflight-waivers.json").write_text(json.dumps(
        [{"gate": "witness", "finding": rep["gates"]["witness"]["findings"][0], "reason": "no second copy"}]))
    assert not pf.run(path, work_dir=wd)["gates"]["witness"]["passed"]     # nothing else read it
    (wd / "collation").mkdir()
    (wd / "collation" / "x-v1.json").write_text(json.dumps(sw.report(m, LA)))
    rep = pf.run(path, work_dir=wd)
    assert rep["gates"]["witness"]["passed"] and rep["gates"]["spot-check"]["passed"]


def test_independent_reading_of_a_translation_that_reports_a_dropped_sentence_refuses_it(tmp_path):
    from exscriptor import spotcheck as sc

    la = ("Primum argumentum est hoc quod potentia non est actus in omnibus rebus creatis. "
          "Praeterea gratia movet voluntatem.")
    wd, path = make_work(tmp_path, manifest(la=la, en="The first argument is that potency is not act in all created things."))
    _reviews(wd, sc.sample_translation(path), verdict="defect", completeness_ok=False,
             defect_summary="the sentence on grace moving the will is missing")
    [finding] = pf.run(path, work_dir=wd)["gates"]["spot-check-translation"]["findings"]
    assert "grace moving the will is missing" in finding


def test_independent_reading_lets_a_published_translations_own_mistake_stand_but_never_ours(tmp_path):
    from exscriptor import spotcheck as sc

    def gate(basis, **row):
        m = manifest()
        m["sources"] = [{"source_key": "owen", "translator_name": "O. F. Owen", "rights_basis": "public_domain_life_70"}]
        m["works"][0]["sections"][0]["texts"][1] |= {"source_key": "owen", "rights_basis": basis}
        wd, path = make_work(tmp_path, m)
        _reviews(wd, sc.sample_translation(path), verdict="defect", terminology_ok=False,
                 defect_summary="act is rendered as habit", **row)
        return pf.run(path, work_dir=wd)["gates"]["spot-check-translation"]

    assert "look at its print" in gate("public_domain_life_70")["findings"][0]
    assert not gate("public_domain_life_70", as_printed="the print has it")["passed"]   # no page named
    assert gate("public_domain_life_70", as_printed="London 1853, p. 612")["passed"]
    assert not gate("own_contribution", as_printed="London 1853, p. 612")["passed"]


def test_a_page_turn_mark_left_by_the_reader_is_residue():
    from exscriptor.preflight import RESIDUE
    rx = RESIDUE["page-turn mark"]
    assert rx.search("est iudicium infalli-[continuat in p. 228] bile")
    assert rx.search("the supreme Pon-[continued on p. 231] tiff")
    assert not rx.search("ut dictum est^[Continuat hoc argumentum Caietanus.] supra")
    assert not rx.search("quod [continuatur] in rebus")


def test_a_live_works_page_list_is_one_request(monkeypatch):
    from exscriptor import snapshot
    asked = []
    monkeypatch.setattr(snapshot, "credential", lambda *a, **k: None)
    monkeypatch.setattr(snapshot, "get", lambda api, path: asked.append(path) or [
        {"section_id": 1, "image_path": "w/pg-001.jpg"}, {"section_id": 2, "image_path": "w/pg-002.jpg"}])
    assert pf.live_leaves("w") == {"pg-001.jpg", "pg-002.jpg"}
    assert asked == ["/api/works/w/scans"]


def test_a_new_work_without_scans_says_why(tmp_path):
    from exscriptor.preflight import unexplained_no_facsimile
    create, append = ({"works": [{"import_mode": m}]} for m in ("create", "append_texts"))
    (tmp_path / "work.json").write_text(json.dumps({"facsimile": False}))
    assert "facsimile_reason" in unexplained_no_facsimile(create, tmp_path)[0]
    assert unexplained_no_facsimile(append, tmp_path) == []
    (tmp_path / "work.json").write_text(json.dumps({"facsimile": False, "facsimile_reason": "apparatus in copyright"}))
    assert unexplained_no_facsimile(create, tmp_path) == []


def test_commentary_title_requires_commentary_on_relation():
    from exscriptor.preflight import unlinked_commentary
    bare = {"works": [{"import_mode": "create", "create": {"slug": "eusebius-ps", "title": "Commentarii in Psalmos (Tom. III)"}}]}
    assert "commentary_on" in unlinked_commentary(bare)[0]
    linked = {"works": [{"import_mode": "create", "create": {
        "slug": "eusebius-ps", "title": "Commentarii in Psalmos (Tom. III)",
        "relations": [{"relation_type": "commentary_on", "target_work_key": "psalmi"}]}}]}
    assert unlinked_commentary(linked) == []
    treatise = {"works": [{"import_mode": "create", "create": {"slug": "mariana", "title": "De rege et regis institutione"}}]}
    assert unlinked_commentary(treatise) == []
    edit = {"works": [{"import_mode": "edit", "create": {"slug": "eusebius-ps", "title": "Commentarii in Psalmos"}}]}
    assert unlinked_commentary(edit) == []
    assert unlinked_commentary({"works": [{"import_mode": "create", "create": {"slug": "s", "title": "Super Epistolam ad Ephesios"}}]})
    assert unlinked_commentary({"works": [{"import_mode": "create", "create": {"slug": "a", "title": "In Aristotelis Categorias commentarius"}}]})
