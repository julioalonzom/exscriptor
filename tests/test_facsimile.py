import json

from exscriptor import facsimile as fx

S1 = ("Primum argumentum est hoc, quod omnes doctores tenent.^[1. Arist.] Secundum vero "
      "ex auctoritate sumitur, et sapientiam infusam habent prophetae quos legimus in scripturis sanctis.")
S2 = "Caput alterum incipit hic et de sensu spirituali disserit per multas paginas libri nostri."


def work(tmp_path, rows, pages):
    wd = tmp_path / "w"
    (wd / "edition").mkdir(parents=True)
    for name, text in pages.items():
        (wd / "edition" / name).write_text(text)
    (wd / "facsimile-manifest.json").write_text(json.dumps(rows))
    secs = [{"slug": slug, "texts": [{"language": "la", "role": "transcription", "content": c}]}
            for slug, c in (("s1", S1), ("s2", S2))]
    return wd, {"works": [{"sections": secs, "facsimile": rows}]}


def row(fn, path, off, seq=0):
    return {"filename": fn, "section_path": path, "sequence": seq, "text_offset": off}


PAGES = {
    "pg-1.md": "Primum argumentum est hoc, quod omnes doctores tenent.^[1. Arist.] Secundum vero ex auctoritate sumitur, et sapien-",
    # the leaf begins inside « sapientiam », its note numbered per page
    "pg-2.md": "tiam infusam habent prophetae quos legimus in scripturis sanctis.\n\n**CAPUT ALTERUM**\n\nCaput alterum incipit hic",
    "pg-3.md": "**CAPUT ALTERUM**\n\nCaput alterum incipit hic et de sensu spirituali disserit per multas paginas libri nostri.",
    "pg-4.md": "",  # blank leaf
}


def test_exact_offsets_pass_and_a_mid_word_leaf_is_located_inside_the_word(tmp_path):
    start2 = S1.index("tiam infusam")
    rows = [row("pg-1.jpg", "s1", 0), row("pg-2.jpg", "s1", start2, 1), row("pg-2.jpg", "s2", 0),
            row("pg-4.jpg", "s2", None, 1)]
    wd, m = work(tmp_path, rows, PAGES)
    assert fx.gate(m, wd) == []


def test_an_early_offset_and_a_misfiled_leaf_fail_and_fix_repairs_both(tmp_path):
    start2 = S1.index("tiam infusam")
    rows = [row("pg-1.jpg", "s1", 0), row("pg-2.jpg", "s1", start2 - 12, 1),
            row("pg-3.jpg", "s1", len(S1) - 5, 2),          # holds only s2's text
            row("pg-2.jpg", "s2", 0), row("pg-3.jpg", "s2", 0, 1)]
    wd, m = work(tmp_path, rows, PAGES)
    found = fx.gate(m, wd)
    assert len(found) == 2
    assert f"offset {start2 - 12}, the leaf opens at {start2}" in found[0]
    assert "not in this section" in found[1]
    rep = fx.fix(m, wd)
    assert rep["unresolved"] == [] and len(rep["moved"]) == 1 and len(rep["dropped_misfiled"]) == 1
    fixed = json.loads((wd / "facsimile-manifest.json").read_text())
    assert [(r["filename"], r["section_path"], r["text_offset"]) for r in fixed] == [
        ("pg-1.jpg", "s1", 0), ("pg-2.jpg", "s1", start2), ("pg-2.jpg", "s2", 0), ("pg-3.jpg", "s2", 0)]
    m["works"][0]["facsimile"] = fixed
    assert fx.gate(m, wd) == []


def test_a_late_offset_past_an_inline_note_is_found(tmp_path):
    pages = {"pg-1.md": "Primum argumentum est hoc, quod omnes doctores tenent.^[1. Arist. longa nota.] Secundum vero"}
    late = S1.index("Secundum")
    wd, m = work(tmp_path, [row("pg-1.jpg", "s1", 0), row("pg-1.jpg", "s1", late, 1)], pages)
    assert fx.gate(m, wd) == ["s1 pg-1.jpg: offset %d, the leaf opens at 0" % late]


def test_a_margin_rubric_run_into_the_leaf_opening_does_not_hide_the_leaf(tmp_path):
    # the print's margin rubric sits in the section's text inside the leaf's first
    # line, so the 60-character probe crosses it; the leaf's first 30 characters still locate it
    s3 = ("Hoc argumentum incipit in pagina sequenti manifeste ostenditur. Rubrica intrusa hic.— "
          "Ex priori parte huius ortum habuit in multis locis.")
    wd = tmp_path / "w"
    (wd / "edition").mkdir(parents=True)
    (wd / "edition" / "pg-5.md").write_text(
        "argumentum incipit in pagina sequenti manifeste ostenditur. Ex priori parte huius ortum habuit in multis locis.")
    rows = [row("pg-5.jpg", "s3", s3.index("argumentum"), 1)]
    (wd / "facsimile-manifest.json").write_text(json.dumps(rows))
    m = {"works": [{"sections": [{"slug": "s3", "texts": [{"language": "la", "role": "transcription", "content": s3}]}],
                    "facsimile": rows}]}
    assert fx.gate(m, wd) == []


def test_facsimile_keys_by_full_section_path_not_flat_leaf_slug(tmp_path):
    """Two branches sharing a leaf slug (e.g. vindiciae-3/caput-2 and vindiciae-4/caput-2)
    must resolve to their own texts rather than colliding on the last segment (#19)."""
    wd = tmp_path / "w"
    (wd / "edition").mkdir(parents=True)
    (wd / "edition" / "pg-1.md").write_text(S1)
    (wd / "edition" / "pg-2.md").write_text(S2)
    sections = [
        {"section_key": "b3", "parent_key": None, "slug": "vindiciae-3", "texts": []},
        {"section_key": "b3-c2", "parent_key": "b3", "slug": "caput-2",
         "texts": [{"language": "la", "role": "transcription", "content": S1}]},
        {"section_key": "b4", "parent_key": None, "slug": "vindiciae-4", "texts": []},
        {"section_key": "b4-c2", "parent_key": "b4", "slug": "caput-2",
         "texts": [{"language": "la", "role": "transcription", "content": S2}]},
    ]
    rows = [
        row("pg-1.jpg", "vindiciae-3/caput-2", 0),
        row("pg-2.jpg", "vindiciae-4/caput-2", 0),
    ]
    m = {"works": [{"sections": sections, "facsimile": rows}]}
    assert fx.gate(m, wd) == []
    # Swapping leaves into the wrong branch's caput-2 is caught immediately.
    swapped = {"works": [{"sections": sections, "facsimile": [
        row("pg-1.jpg", "vindiciae-3/caput-2", 5),
        row("pg-2.jpg", "vindiciae-4/caput-2", 0),
    ]}]}
    assert fx.gate(swapped, wd) == ["vindiciae-3/caput-2 pg-1.jpg: offset 5, the leaf opens at 0"]


def test_validate_rows_catches_flat_slugs_textless_offsets_and_missing_sha256():
    """Exact Molina failure modes (pc-2026-12-01-1 and pc-2026-12-01-2)."""
    work = {
        "import_mode": "create",
        "original_language": "la",
        "sections": [
            {"section_key": "pars-1", "parent_key": None, "slug": "pars-1", "texts": []},
            {"section_key": "disp-1-1", "parent_key": "pars-1", "slug": "disp-1-1",
             "texts": [{"language": "la", "role": "transcription", "content": "Brevis textus."}]},
        ],
        "facsimile": [
            {"filename": "pg-019.jpg", "section_path": "pars-1", "sequence": 0, "text_offset": 0},
            {"filename": "pg-019.jpg", "section_path": "disp-1-1", "sequence": 0, "text_offset": 0},
        ],
    }
    errs = fx.validate_rows(work, require_sha256=True)
    assert any("facsimile section path does not exist: disp-1-1" in e for e in errs)
    assert any("facsimile pars-1 has no la text for text_offset 0" in e for e in errs)
    assert any("without sha256" in e for e in errs)
    # Fixed rows pass cleanly.
    work["facsimile"] = [
        {"filename": "pg-019.jpg", "section_path": "pars-1/disp-1-1", "sequence": 0,
         "text_offset": 0, "sha256": "a" * 64},
    ]
    assert fx.validate_rows(work, require_sha256=True) == []


def test_coverage_errors_catches_unfiled_middle_leaf_unless_declared_blank():
    """Issue #1: every leaf between first and last filed leaf must have a row or be declared blank."""
    work = {
        "facsimile": [
            {"filename": "pg-010.jpg", "section_path": "s1", "sequence": 0, "text_offset": 0},
            {"filename": "pg-012.jpg", "section_path": "s1", "sequence": 1, "text_offset": 50},
        ]
    }
    errs = fx.coverage_errors(work)
    assert len(errs) == 1 and "pg-011" in errs[0]
    assert fx.coverage_errors(work, blank={"pg-011"}) == []
    assert fx.coverage_errors(work, blank={"leaf-0011"}) == []  # page files and scans differ in prefix


def test_align_pages_joins_two_column_ocr_in_order_and_reports_unplaced_leaves(tmp_path):
    """Issues #1, #4, #15: public aligner handles two-column <stem>-c1/-c2 OCR in column order,
    writes full hierarchical section_paths, and explicitly reports unplaced text leaves."""
    from typer.testing import CliRunner
    s1_a = "Primum argumentum de natura principiorum in philosophia naturali docetur aperte ab Aristotele "
    s1_b = "Secunda columna eiusdem paginae explicat causas motus et generationis omnium corporum."
    s2_a = "Caput alterum de anima rationali et intellectu agente disserit per multas quaestiones."
    m = {
        "works": [{
            "slug": "w",
            "original_language": "la",
            "sections": [
                {"section_key": "p1", "parent_key": None, "slug": "pars-1", "texts": []},
                {"section_key": "c1", "parent_key": "p1", "slug": "caput-1",
                 "texts": [{"language": "la", "role": "transcription", "content": s1_a + s1_b}]},
                {"section_key": "c2", "parent_key": "p1", "slug": "caput-2",
                 "texts": [{"language": "la", "role": "transcription", "content": s2_a}]},
            ],
        }]
    }
    ocr = {
        "pg-001-c1": s1_a,
        "pg-001-c2": s1_b,
        "pg-002-c1": s2_a,
        "pg-002-c2": "Finis huius capitis.",
        "pg-003-c1": "Index alphabeticus omnium rerum quae in hoc volumine continentur a littera prima usque ad ultimam.",
    }
    mp = tmp_path / "manifests" / "w-v1.json"
    mp.parent.mkdir(parents=True)
    mp.write_text(json.dumps(m))
    ocr_p = tmp_path / "tmp" / "facsimile-ocr.json"
    ocr_p.parent.mkdir(parents=True)
    ocr_p.write_text(json.dumps(ocr))
    r = CliRunner().invoke(fx.app, [str(mp), "--align", str(ocr_p), "--page-offset", "0"])
    assert r.exit_code == 0, r.output
    assert "INSPECT (1 unplaced" in r.output and "pg-003.jpg" in r.output
    entries = json.loads((tmp_path / "facsimile-manifest.json").read_text())
    assert [(e["filename"], e["section_path"], e["page_label"], e["text_offset"]) for e in entries] == [
        ("pg-001.jpg", "pars-1/caput-1", "p. 1", 0),
        ("pg-002.jpg", "pars-1/caput-2", "p. 2", 0),
    ]


def test_a_section_filed_a_leaf_early_is_reseated_on_the_leaf_with_its_opening(tmp_path):
    pages = {"pg-1.md": PAGES["pg-1.md"], "pg-2.md": "tiam infusam habent prophetae quos legimus in scripturis sanctis.",
             "pg-3.md": PAGES["pg-3.md"]}
    start2 = S1.index("tiam infusam")
    rows = [row("pg-1.jpg", "s1", 0), row("pg-2.jpg", "s1", start2, 1),
            row("pg-2.jpg", "s2", 0), row("pg-3.jpg", "s2", 0, 1)]     # s2 opens on pg-3, not pg-2
    wd, m = work(tmp_path, rows, pages)
    assert fx.opens_on(S2, PAGES["pg-2.md"])            # heading at the foot: the first words suffice
    assert not fx.opens_on(S2, pages["pg-2.md"]) and fx.opens_on(S2, pages["pg-3.md"])
    rep = fx.fix(m, wd)
    assert rep["reseated_early"] == [{"filename": "pg-2.jpg", "section_path": "s2"}]
    fixed = json.loads((wd / "facsimile-manifest.json").read_text())
    assert [(r["filename"], r["section_path"], r["sequence"]) for r in fixed if r["section_path"] == "s2"] == [
        ("pg-3.jpg", "s2", 0)]
    # a leaf filed only under the late section is never dropped (its page would go unfiled)
    rows = [row("pg-2.jpg", "s2", 0), row("pg-3.jpg", "s2", 0, 1)]
    wd2, m2 = work(tmp_path / "b", rows, pages)
    assert fx.fix(m2, wd2)["reseated_early"] == []


def test_a_section_whose_opening_leaf_was_filed_only_under_the_previous_one_gains_a_row(tmp_path):
    start2 = S1.index("tiam infusam")
    s2_on_3 = S2.index("et de sensu")
    pages = {**PAGES, "pg-3.md": "et de sensu spirituali disserit per multas paginas libri nostri."}
    rows = [row("pg-1.jpg", "s1", 0), row("pg-2.jpg", "s1", start2, 1), row("pg-3.jpg", "s2", s2_on_3)]
    for r in rows:
        r["page_label"] = "p. " + r["filename"][3]
    wd, m = work(tmp_path, rows, pages)
    rep = fx.fix(m, wd)
    assert rep["reseated_early"] == [{"filename": "pg-2.jpg", "section_path": "s2", "added": True}]
    fixed = json.loads((wd / "facsimile-manifest.json").read_text())
    assert [(r["filename"], r["section_path"], r["sequence"], r["text_offset"], r["page_label"]) for r in fixed] == [
        ("pg-1.jpg", "s1", 0, 0, "p. 1"), ("pg-2.jpg", "s1", 1, start2, "p. 2"),
        ("pg-2.jpg", "s2", 0, 0, "p. 2"), ("pg-3.jpg", "s2", 1, s2_on_3, "p. 3")]


def test_an_edit_batch_relists_images_the_custos_stored():
    """Scotus Academicus VIII, 2026-12-04: its leaves are stored as pg-011.jpg, with no hash."""
    page = {"filename": "pg-011.jpg", "section_path": "a", "sequence": 0, "text_offset": 0}
    edit = {"import_mode": "edit", "slug": "w", "operations": [{"op": "set_facsimile", "pages": [page]}]}
    assert fx.validate_rows(edit, require_sha256=True) == []
    create = {"import_mode": "create", "slug": "w", "sections": [{"section_key": "a", "texts": [
        {"language": "la", "content": "x"}]}], "facsimile": [page]}
    assert any("without sha256" in e for e in fx.validate_rows(create, require_sha256=True))


def test_leaf_window_drops_the_printed_index_leaves():
    from exscriptor.facsimile import leaf_window
    ocr = {"pg-010.jpg": "a", "pg-011.jpg": "b", "pg-252.jpg": "c", "pg-253.jpg": "index"}
    assert sorted(leaf_window(ocr, 11, 252)) == ["pg-011.jpg", "pg-252.jpg"]
    assert leaf_window(ocr, None, None) is ocr


def test_a_leaf_opening_on_a_linked_citation_is_found_where_its_display_begins():
    """The page file prints « Rom. 5, 12 »; the section links it (exscriptor.scripture)."""
    section = "Primum dictum.\n\nUt [[Rom. 5, 12|epistula-ad-romanos:5:12]] docet, peccatum in mundum intravit per unum hominem."
    page = "Ut Rom. 5, 12 docet, peccatum in mundum intravit per unum hominem."
    assert fx.locate(section, page) == section.index("Ut ")
    words = [w for w, _ in fx._tokenize_with_offsets(section)]
    assert "epistula" not in words and "romanos" not in words


def test_a_leaf_opens_at_this_works_first_words_when_the_assembly_drops_the_other_voice(tmp_path):
    """Two works printed on the same pages: the leaf opens with the other work's text,
    which this work's assembly drops, so its offset is where this work's text begins."""
    start2 = S1.index("Secundum vero")
    pages = {"pg-1.md": "<<<OURS>>>\nPrimum argumentum est hoc, quod omnes doctores tenent.^[1. Arist.]\n<<<END OURS>>>",
             "pg-2.md": "<<<THEIRS>>>\nAd articulum primum respondetur quod non.\n<<<END THEIRS>>>\n\n"
                        "<<<OURS>>>\nSecundum vero ex auctoritate sumitur, et sapientiam infusam habent\n<<<END OURS>>>"}
    rows = [row("pg-1.jpg", "s1", 0), row("pg-2.jpg", "s1", start2, 1)]
    wd, m = work(tmp_path, rows, pages)
    (wd / "assembled").mkdir()
    (wd / "assembled" / "ASSEMBLY.json").write_text(json.dumps({"drop_layers": ["THEIRS"]}))
    assert fx.gate(m, wd) == []


def test_a_leaf_opening_on_a_short_paragraph_is_found_past_a_heading_the_edition_set():
    section = "1. Prima pars de qua loquimur satis longa est. Haec Thomas.\n\n### Improbatio opinionis\n\n2. Haec positio derogat omnipotentiae divinae quia licet accidens dependeat a subiecto."
    page = "Haec Thomas.\n\nHaec positio derogat omnipotentiae divinae quia licet accidens dependeat a subiecto.\n"
    assert fx.locate(section, page) == section.index("Haec Thomas.")
    page = "Haec Thomas. Haec positio derogat omnipotentiae divinae quia licet accidens dependeat a subiecto.\n"
    assert fx.locate(section, page) == section.index("Haec Thomas.")  # the edition parted the leaf's first paragraph
    assert fx.locate(section, "Haec Thomas.\n\nAliud prorsus sequitur in hac pagina quod sectio non habet.\n") is None


def test_a_section_opens_on_its_leaf_past_a_subheading_and_number_the_edition_set():
    # Correctorium (2026-12-11): the Latin follows the translator's paragraphs, so a section opens
    # « ### Opinio fratris Thomae / 1. Item, quaestione 89… » where the leaf has « Item quaestione 89… »
    section = "### Opinio fratris Thomae\n\n1. Item, quaestione 89, articulo 2 in responsione quaestionis, dicit quod anima separata"
    page = "ARTICULUS XXXVII.\n\nQuod anima separata seipsam intelligit.\n\nItem, quaestione 89, articulo 2 in responsione quae-"
    assert fx.opens_on(section, page)
    assert not fx.opens_on(section, "Alia pagina de alia re omnino, quae nihil habet commune cum hoc articulo.")


def test_reseat_early_survives_a_previous_leaf_emptied_by_an_earlier_section(tmp_path):
    # s1's stale first row on pg-1 is dropped (its opening is on pg-2); s2 then starts mid pg-2
    # and looks at the leaf before it, which no longer has a row: no crash, no row added.
    pages = {"pg-1.md": "Nihil hic de ea re dicitur, sed alia res tractatur multis verbis longis.", "pg-2.md": S1}
    rows = [row("pg-1.jpg", "s1", 0), row("pg-2.jpg", "s1", 0, 1), row("pg-2.jpg", "s2", 10)]
    wd, m = work(tmp_path, rows, pages)
    kept = [dict(r) for r in rows]
    out = fx._reseat_early(m, wd, "la", kept, {"pg-1.jpg": 2, "pg-2.jpg": 2})
    assert out == [{"filename": "pg-1.jpg", "section_path": "s1"}]
    assert [(r["filename"], r["section_path"]) for r in kept] == [("pg-2.jpg", "s1"), ("pg-2.jpg", "s2")]


def test_every_leaf_is_filed_from_the_page_files_without_ocr(tmp_path):
    # Salmanticenses III: the OCR aligner lost leaves whose print is mostly a layer the edition drops
    pages = {"pg-1.md": "<<<THOMAS>>>\nQuaeritur utrum doctores aliquid aliud teneant.\n<<<END THOMAS>>>\n\n" + PAGES["pg-1.md"],
             "pg-2.md": PAGES["pg-2.md"], "pg-3.md": PAGES["pg-3.md"].replace("**CAPUT ALTERUM**\n\n", ""), "pg-4.md": ""}
    wd, m = work(tmp_path, [], pages)
    (wd / "assembled").mkdir()
    (wd / "assembled" / "ASSEMBLY.json").write_text(json.dumps({"drop_layers": ["THOMAS"]}))
    rep = fx.align_from_pages(m, wd)
    assert rep["unplaced"] == []
    assert [(r["filename"], r["section_path"], r["sequence"], r["text_offset"]) for r in rep["entries"]] == [
        ("pg-1.jpg", "s1", 0, 0), ("pg-2.jpg", "s1", 1, S1.index("infusam")),
        ("pg-2.jpg", "s2", 0, 0), ("pg-3.jpg", "s2", 1, 0)]
    (wd / "facsimile-manifest.json").write_text(json.dumps(rep["entries"]))
    m["works"][0]["facsimile"] = rep["entries"]
    fx.fix(m, wd)                               # the word cut by the page turn: its exact offset
    m["works"][0]["facsimile"] = json.loads((wd / "facsimile-manifest.json").read_text())
    assert m["works"][0]["facsimile"][1]["text_offset"] == S1.index("tiam infusam")
    assert fx.gate(m, wd) == []


def test_align_pages_supports_greek_script():
    s1 = ("Ἐπειδὴ πηγῆς ἐθέλομεν ἀπολαύειν ἀγαθῶν σπουδὴ παρὰ ἡμῖν τῆς "
          "Ἀριστοτέλους φιλοσοφίας ἀντέχεσθαι καὶ φωτεινὴν διάνοιαν ποδηγούσης "
          "εἰς τὴν τῶν ζητουμένων ἀκρίβειαν φέρε πρὸς κατόρθωσιν τοῦ ποθουμένου.")
    m = {"works": [{"sections": [{"slug": "sec-01", "texts": [{"language": "grc", "content": s1}]}]}]}
    ocr = {
        "pg-001.jpg": "Ἐπειδὴ πηγῆς ἐθέλομεν ἀπολαύειν ἀγαθῶν σπουδὴ παρὰ ἡμῖν τῆς Ἀριστοτέλους φιλοσοφίας ἀντέχεσθαι",
        "pg-002.jpg": "καὶ φωτεινὴν διάνοιαν ποδηγούσης εἰς τὴν τῶν ζητουμένων ἀκρίβειαν φέρε πρὸς κατόρθωσιν τοῦ ποθουμένου.",
    }
    rep = fx.align_pages(m, ocr, language="grc", page_offset=0, min_words=5)
    assert rep["unplaced"] == []
    assert [r["filename"] for r in rep["entries"]] == ["pg-001.jpg", "pg-002.jpg"]
    assert rep["entries"][0]["text_offset"] == 0
    assert rep["entries"][1]["text_offset"] == s1.index("καὶ φωτεινὴν")
