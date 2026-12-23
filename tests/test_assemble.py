import json

import pytest
from typer.testing import CliRunner

from exscriptor import assemble as asm


def page(n, body, notes=None):
    text = body + (f"\n\n<!-- notes: {notes} -->" if notes else "")
    return asm.Page(f"p{n:03d}", n, None, asm.ANY_COMMENT.sub("", text).strip(),
                    [notes] if notes else [], (asm.JOINS.search(notes).group(1)
                                                if notes and asm.JOINS.search(notes) else None))


def test_join_kinds():
    assert asm.join_kind("dupli-", "citer est.") == "hyphen"
    assert asm.join_kind("τὰ παρ-", "αγόμενα, καὶ") == "hyphen"
    assert asm.join_kind("et modo tetigimus,", "Proprium est materiae.") == "space"
    assert asm.join_kind("Finis est.", "sed contra.") == "space"
    # the print's 'etc.' closed the paragraph; its expansion 'et cetera' still does
    assert asm.join_kind("ergo, et cetera", "ARTICULUS IV.") == "para"
    assert asm.join_kind("ergo, et cetera", "sed contra.") == "space"
    assert asm.join_kind("Finis est.", "Sed contra.") == "para"
    assert asm.join_kind("cum praecisione", "**QUAESTIO II.**") == "para"
    assert asm.join_kind("ut dicitur^[3. Arist.]", "Sed contra.") == "space"
    # a page turn inside a citation or a saint's name (live in eight works, 2026-12-23)
    for tail, head in (("propositum Rom. IX.11; Eph.", "I. 11; 2. Tim. I. 9;"), ("(e. g. 1. Io.", "V. 7; Ps. CIX. 3.)"),
                       ("pervertit existimationem prudentiae*. Unde Dan.", "XIII^[⟦M⟧ Vers. 56.] dicitur:"),
                       ("nam habetur expresse 1.", "Joan. 3. *Hoc est mandatum"), ("ut docet Aristoteles in 1.", "Poster.^[1. c. 4.] et"),
                       ("quod Philosophus (6.", "*Metaphys.* initio et 11."),
                       ("ac proinde, si D.", "Thomas per numerum abstractum")):
        assert asm.join_kind(tail, head) == "space", tail
    # and where the full stop does end the paragraph
    for tail, head in (("Constit. de Fide cap. 2.", "*Corollarium 1.* Pro omni"), ("falsa. — l. c.", "3. Præterea, ad divinam"),
                       ("ut patet in processu librorum *Ethicorum*.", "III. In responsione ad primum"), ("Ita Eph.", "IV. In eodem articulo")):
        assert asm.join_kind(tail, head) == "para", tail


def test_page_marginal_asterisk_reference_is_not_inline_italics(tmp_path):
    path = tmp_path / "p001.md"
    path.write_text(
        "Textus^[⟦M⟧ *4 q. 6, ar. 3.] est.\n"
        "<!-- notes: footnotes: 0; margins: 1; joins-next: para -->",
        encoding="utf-8",
    )

    _, problems = asm.load_page(path, 1)

    assert not any("asterisk" in problem for problem in problems)


def test_page_spaced_marginal_asterisk_reference_is_not_inline_italics(tmp_path):
    path = tmp_path / "p001.md"
    path.write_text(
        "Textus^[⟦M⟧ * 2. Physic. text. 48.] est.\n"
        "<!-- notes: footnotes: 0; margins: 1; joins-next: para -->",
        encoding="utf-8",
    )

    _, problems = asm.load_page(path, 1)

    assert not any("asterisk" in problem for problem in problems)


def test_page_italic_marginal_citation_starting_with_a_number_is_balanced(tmp_path):
    path = tmp_path / "p001.md"
    path.write_text(
        "Textus^[⟦M⟧ *2. Cor. 5.*] est, et alia^[⟦M⟧ *4 q. 6, ar. 3.] dicit.\n"
        "<!-- notes: footnotes: 0; margins: 2; joins-next: para -->",
        encoding="utf-8",
    )

    _, problems = asm.load_page(path, 1)

    assert not any("asterisk" in problem for problem in problems), problems


def test_page_doubled_marginal_reference_mark_still_fails(tmp_path):
    path = tmp_path / "p001.md"
    path.write_text(
        "Textus *[*1] est.\n"
        "<!-- notes: footnotes: 0; margins: 1; joins-next: para -->",
        encoding="utf-8",
    )

    _, problems = asm.load_page(path, 1)

    assert any("stray asterisk" in problem for problem in problems)


def test_assembly_preserves_markdown_hard_breaks_and_cleans_other_trailing_whitespace():
    body = ("*Line one.*  \n*Line two.*\n\n"
            "*Stanza two, line one.*   \n*Stanza two, line two.*\n\n"
            "Prose with incidental space. \nProse with incidental tab.\t\nProse final line.")

    result = asm.assemble([page(1, body)])

    assert result.errors == []
    assert result.sections["assembled"] == (
        "*Line one.*  \n*Line two.*\n\n"
        "*Stanza two, line one.*   \n*Stanza two, line two.*\n\n"
        "Prose with incidental space.\nProse with incidental tab.\nProse final line."
    )


def test_lettered_list_marker_starts_a_paragraph():
    # a page that ends mid-list: the next item opens a new paragraph
    assert asm.join_kind("Ps. XXXIX. 7. sqq.", "γ) Sacerdotium Christi praedicitur") == "para"
    assert asm.join_kind("Io. X. 16.", "*b)* Hic unus pastor") == "para"
    assert asm.join_kind("et ideo", "b) nisi quod") == "para"
    # a lowercase word that merely starts with a letter is still a continuation
    assert asm.join_kind("et ideo", "bona voluntas") == "space"


def test_closing_guillemet_after_space_is_terminal():
    assert asm.join_kind("generale Concilium. »", "2°. De eadem") == "para"
    assert asm.join_kind("generale Concilium. »", "de eadem") == "space"


def test_bold_lowercase_page_continuation_joins_as_same_paragraph():
    first = "**Quod bona Dei voluntas per malas hominum voluntates impletur, " \
            "ut in passione Christi contigit, ubi quiddam factum est quod Deus**"
    second = "**bona et Iudaei mala voluntate voluerunt; voluerunt tamen et " \
             "aliquid quod Deus non voluit.**"
    text, _, errors = asm.join_pages([page(1, first), page(2, second)])
    assert text == first + " " + second
    assert errors == []
    assert asm.seams.seam_violations(text) == []
    assert asm.join_kind("Textus.", "**CAPUT II.**") == "para"


def test_hyphen_across_emphasis_and_declared_join_reported():
    text, report, errors = asm.join_pages([
        page(1, "Hoc est testimo-*", "joins-next: para"),
        page(2, "*nio verum. Finis."),
    ])
    assert text == "Hoc est testimonio verum. Finis."
    assert errors == []
    assert any("declared para, joined as hyphen" in r for r in report)


def test_italic_reopened_across_a_space_break_is_one_span():
    # Tome X of the Leonine: the page's foot closes the italic (« assument* »)
    # and the next page's head reopens it (« *pennas … »). Joined with a space,
    # the two markers produced « assument* *pennas »: two spans where the print
    # has one, and the reader screen refuses it.
    text, report, errors = asm.join_pages([
        page(1, "mutabunt fortitudinem: *assument*"),
        page(2, "*pennas sicut aquilae, current et non laborabunt.*"),
    ])
    assert text == "mutabunt fortitudinem: *assument pennas sicut aquilae, current et non laborabunt.*"
    assert errors == []
    # A finished sentence keeps its own span: two italics stay two.
    text, _, _ = asm.join_pages([
        page(1, "de causa. *Solutio prima.*"),
        page(2, "*Solutio secunda* incipit."),
    ])
    assert text == "de causa. *Solutio prima.*\n\n*Solutio secunda* incipit."


def test_footnote_continuation_fused_anywhere_on_next_page():
    text, report, errors = asm.join_pages([
        page(1, "Corpus primum.^[1. Nota incipit ⟦NOTE-CONTINUES⟧]"),
        page(2, "Sequitur textus.\n\n⟦CONTINUED-NOTE⟧ et finitur.\n\nAlius."),
    ])
    assert "^[1. Nota incipit et finitur.]" in text
    assert "⟦" not in text and errors == []
    assert text.count("\n\n") == 2  # 'Corpus..' / 'Sequitur..' / 'Alius.'


def test_hyphenated_footnote_continuation_removes_print_linebreak():
    text, _, errors = asm.join_pages([
        page(1, "^[1. *Theologia* ‘Scho-⟦NOTE-CONTINUES⟧]"),
        page(2, "⟦CONTINUED-NOTE⟧larium’]."),
    ])
    assert errors == []
    assert "^[1. *Theologia* ‘Scholarium’].]" in text


def test_footnote_closed_on_both_halves_closes_once():
    text, _, errors = asm.join_pages([
        page(1, "Corpus.^[1. Nota incipit ⟦NOTE-CONTINUES⟧]. Post."),
        page(2, "⟦CONTINUED-NOTE⟧ et finitur.]\n\nAlius."),
    ])
    assert errors == []
    assert "^[1. Nota incipit et finitur.]. Post." in text
    assert "]]" not in text


def test_continuation_ending_in_a_bracketed_editors_note_keeps_the_notes_close():
    text, _, errors = asm.join_pages([
        page(1, "Corpus.^[1. Nota incipit ⟦NOTE-CONTINUES⟧]. Post."),
        page(2, "⟦CONTINUED-NOTE⟧ et finitur. [Editor's note: the print reads finitnr; read finitur.]\n\nAlius."),
    ])
    assert errors == []
    assert "^[1. Nota incipit et finitur. [Editor's note: the print reads finitnr; read finitur.]]. Post." in text


def test_unmatched_sentinels_are_errors():
    _, _, errors = asm.join_pages([page(1, "Nota ⟦NOTE-CONTINUES⟧]."), page(2, "Alia.")])
    assert errors
    _, _, errors = asm.join_pages([page(1, "Textus."), page(2, "⟦CONTINUED-NOTE⟧ x.")])
    assert errors


def test_seam_duplet_dropped_but_common_words_kept():
    text, report, _ = asm.join_pages([page(1, "post primam cari."), page(2, "cari. Nam materia.")],
                                     duplets=True)
    assert text.count("cari") == 1 and report
    text, _, _ = asm.join_pages([page(1, "dicit quod"), page(2, "quod est.")], duplets=True)
    assert text.count("quod") == 2


def test_drop_layers_hoists_edition_words():
    text = "Commentarium.\n<<<THOMAS>>>\nArticulus textus. Conclusio affirmativa.\n<<<END THOMAS>>>\nSequitur."
    kept, report, errors = asm.drop_layers(text, ("THOMAS",), (r"Conclusio\b[^.\n]*\.",))
    assert errors == []
    assert "Articulus textus" not in kept
    assert "Conclusio affirmativa." in kept
    assert kept.index("Conclusio") < kept.index("Sequitur")


STRUCTURE = {
    "headings": {"quaestio": r"^\*\*QUAESTIO\b", "articulus": r"^\*\*ARTICULUS\b"},
    "title_line": True,
    "pre": "prooemium",
    "sections": [
        {"key": "prooemium", "type": "prooemium"},
        {"key": "q1", "type": "quaestio"},
        {"key": "q1a1", "type": "articulus"},
        {"key": "q1a2", "type": "articulus"},
    ],
}


def test_split_by_structure_round_trips():
    text = ("Prooemium textus.\n\n**QUAESTIO I.**\n\n**De Deo.**\n\nIntroductio.\n\n"
            "**ARTICULUS I.**\n\nPrimus.\n\n**ARTICULUS II.**\n\nSecundus.\n")
    out, errors = asm.split_sections(text, STRUCTURE)
    assert errors == []
    assert out == {"prooemium": "Prooemium textus.", "q1": "Introductio.",
                   "q1a1": "Primus.", "q1a2": "Secundus."}


def test_title_line_does_not_swallow_a_child_heading():
    """A bold line after a heading is only that heading's title if it is not
    itself a section heading: a child heading must start its own section and
    the split must still round-trip."""
    text = ("**QUAESTIO I.**\n\n**ARTICULUS I.**\n\nPrimus.\n\n"
            "**ARTICULUS II.**\n\nSecundus.\n")
    structure = {
        "headings": {"quaestio": r"^\*\*QUAESTIO\b", "articulus": r"^\*\*ARTICULUS\b"},
        "title_line": True,
        "sections": [
            {"key": "q1", "type": "quaestio"},
            {"key": "q1a1", "type": "articulus"},
            {"key": "q1a2", "type": "articulus"},
        ],
    }
    out, errors = asm.split_sections(text, structure)
    assert errors == []
    assert out == {"q1": "", "q1a1": "Primus.", "q1a2": "Secundus."}


def test_title_line_gives_back_the_body_glued_to_it():
    """A page join can glue the next page's first paragraph onto a bold title's line
    (« **MATERIA ET SUBIECTUM…** 1. Quia liber… »): a heading block that ends a page,
    whose section's text begins on the next. The title ends at its closing « ** » and
    what follows it stays in the section as body."""
    text = ("**QUAESTIO I.**\n\n**De Deo.** Introductio.\n\n**ARTICULUS I.**\n\nPrimus.\n")
    out, errors = asm.split_sections(text, STRUCTURE)
    assert errors == []
    assert out == {"q1": "Introductio.", "q1a1": "Primus."}, out


def test_split_refuses_a_skipped_heading():
    text = "Pre.\n\n**QUAESTIO I.**\n\nA.\n\n**ARTICULUS I.**\n\nB.\n\n**QUAESTIO II.**\n\nC.\n"
    _, errors = asm.split_sections(text, STRUCTURE)
    assert errors  # QUAESTIO II has no entry left


def test_split_refuses_sections_inside_the_range_that_matched_no_heading():
    # One run over a composite structure: the later book's heading is not read
    # (wrong pattern, zone, ...), so its text would land in q1a1 silently.
    structure = {**STRUCTURE, "sections": [
        {"key": "prooemium", "type": "prooemium", "printed_start": 1, "printed_end": 1},
        {"key": "q1", "type": "quaestio", "printed_start": 2, "printed_end": 5},
        {"key": "q1a1", "type": "articulus", "printed_start": 2, "printed_end": 3},
        {"key": "q1a2", "type": "articulus", "printed_start": 4, "printed_end": 5},
    ]}
    text = "Pre.\n\n**QUAESTIO I.**\n\nA.\n\n**ARTICULUS I.**\n\nB.\n\nARTICVLVS II. C.\n"
    _, errors = asm.split_sections(text, structure, last_page=9)
    assert errors and "q1a2" in errors[0]
    # A growing prefix that stops before q1a2 ends is not refused.
    _, errors = asm.split_sections(text, structure, last_page=5)
    assert errors == []


def test_structure_range_checks_use_pdf_leaf_coordinates():
    structure = {
        "headings": {"caput": r"^\*\*CAPUT [IVX]+\."},
        "printed_to_pdf_offset": 53,
        "sections": [
            {"key": "c1", "type": "caput", "printed_end": 1},
            {"key": "c2", "type": "caput", "printed_end": 5},
        ],
    }
    text = "**CAPUT I.**\n\nPrimum capitulum."
    # Printed p. 5 ends on PDF leaf 58, after this partial range ends at 54.
    _, errors = asm.split_sections(text, structure, last_page=54)
    assert errors == []
    # Once the range extends past PDF leaf 58, the missing heading is a defect.
    _, errors = asm.split_sections(text, structure, last_page=59)
    assert errors and "c2" in errors[0]


def test_split_honours_a_per_section_node():
    # A level that is sometimes a leaf and sometimes a container (a quaestio
    # heading straight into its first Articulus) marks itself "node": true;
    # it emits no section, and does not need its type in node_types.
    structure = {
        "headings": {"quaestio": r"^\*\*QUAESTIO\b", "articulus": r"^\*\*ARTICULUS\b"},
        "sections": [
            {"key": "q1", "type": "quaestio", "node": True},
            {"key": "q1a1", "type": "articulus", "parent": "q1"},
            {"key": "q1a2", "type": "articulus", "parent": "q1"},
            {"key": "q2", "type": "quaestio"},
        ],
    }
    text = ("**QUAESTIO I.**\n\n**ARTICULUS I.**\n\nPrimus.\n\n**ARTICULUS II.**\n\nSecundus.\n\n"
            "**QUAESTIO II.**\n\nTertius.\n")
    out, errors = asm.split_sections(text, structure)
    assert errors == []
    assert out == {"q1a1": "Primus.", "q1a2": "Secundus.", "q2": "Tertius."}


def test_split_keeps_body_glued_onto_bold_heading():
    # A page join can glue body text onto a bold heading's line
    # ("**Cap. XXII. ...** lationes ..."). The glued body must stay in
    # the section, not vanish with the heading line.
    structure = {
        "headings": {"caput": r"^\*\*Cap\. [IVXLCDM]+\."},
        "sections": [
            {"key": "c1", "type": "caput"},
            {"key": "c2", "type": "caput"},
        ],
    }
    text = "**Cap. I. De fide.** Glued corpus that must survive.\n\n**Cap. II.** Aliud.\n"
    out, errors = asm.split_sections(text, structure)
    assert errors == []
    assert out["c1"] == "Glued corpus that must survive."
    assert out["c2"] == "Aliud."


def test_a_bold_heading_closing_on_an_italic_title_leaves_no_star():
    # « **ARTICULUS III. *Quae sit…*** »: the line closes on « *** » (italic, then bold).
    structure = {"headings": {"articulus": r"^\*\*ARTICULUS\s+[IVX]+\.(?:\s+.*)?\*\*$"},
                 "title_line": True,
                 "sections": [{"key": "a1", "type": "articulus"}, {"key": "a2", "type": "articulus"}]}
    text = ("**ARTICULUS I. *Quae sit materia.***\n\nRitus ordinandi hic est.\n\n"
            "**ARTICULUS II.**\n\n**De forma *Ordinis.***\n\nForma est.\n")
    out, errors = asm.split_sections(text, structure)
    assert errors == []
    assert out == {"a1": "Ritus ordinandi hic est.", "a2": "Forma est."}, out


def test_title_line_takes_the_line_under_the_heading_only_when_it_is_the_sections_title():
    structure = {"headings": {"sectio": r"^\*\*SECTIO\s+[IVX]+\.\*\*$"}, "title_line": True,
                 "sections": [{"key": "s1", "type": "sectio", "title": "Utrum moribundus sit absolvendus?"},
                              {"key": "s2", "type": "sectio", "title": "Quomodo absolvendus?"},
                              {"key": "s3", "type": "sectio", "title": "De forma"}]}
    text = ("**SECTIO I.**\n\n*Utrum moribundus sit absolvendus?*\n\nDico.\n\n"
            "**SECTIO II.**\n\n*Dico 1°.* Absolute.\n\n"
            "**SECTIO III.**\n\nDe Forma.\n\nForma est.\n")
    out, errors = asm.split_sections(text, structure)
    assert errors == []
    assert out == {"s1": "Dico.", "s2": "*Dico 1°.* Absolute.", "s3": "Forma est."}, out


def test_invariants_catch_residue_and_seams():
    errs = asm.invariants("s", "Textus ⟦?⟧ est.\n\nsed continuatio.")
    assert any("sentinel" in e for e in errs) and any("LOWER-START" in e for e in errs)


def test_a_greek_text_may_start_lowercase_and_end_on_the_high_stop():
    # Proclus in Dodds's text (2026-12-06): a Greek sentence is not capitalized
    body = "εἰ γὰρ μηδαμῇ μετέχοι, ἔσται πλῆθος· ἀλλ’ ἔστιν ἕν."
    assert any("LOWER-START" in e for e in asm.invariants("s", body))
    assert asm.invariants("s", body, language="grc") == []


def test_renumber_footnotes_one_pass():
    assert asm.renumber_footnotes("a^[7. x] b^[Editor's note: y] c^[2. z]") == \
        "a^[1. x] b^[2. Editor's note: y] c^[3. z]"


def test_a_note_that_is_only_a_numeral_keeps_it():
    # « Isaiae liii^[12.] » is verse 12, not a serial: Leonine XI went live with verse 8.
    assert asm.renumber_footnotes("a^[7. x] Isaiae liii^[12.] b^[5. y]") == "a^[1. x] Isaiae liii^[12.] b^[2. y]"


def write(tmp_path, n, body):
    (tmp_path / f"p{n:03d}.md").write_text(body, encoding="utf-8")


def test_cli_refuses_missing_page_and_writes_on_success(tmp_path):
    write(tmp_path, 1, "Prooemium textus.\n\n**QUAESTIO I.**\n\n**De Deo.**\n\nIntroductio,")
    write(tmp_path, 3, "et finis.\n")
    (tmp_path / "s.json").write_text(json.dumps(STRUCTURE))
    args = ["--pages", str(tmp_path / "p{n:03d}.md"), "--structure", str(tmp_path / "s.json"),
            "--out-dir", str(tmp_path / "out")]
    r = CliRunner().invoke(asm.app, args + ["--range", "1-3"])
    assert r.exit_code == 1 and "missing page 2" in r.output
    write(tmp_path, 2, "argumentum longum<!-- notes: joins-next: space -->\n")
    r = CliRunner().invoke(asm.app, args + ["--range", "1-3"])
    assert r.exit_code == 0, r.output
    assert (tmp_path / "out/q1.md").read_text() == "Introductio, argumentum longum et finis.\n"
    rec = json.loads((tmp_path / "out/ASSEMBLY.json").read_text())
    assert [p["name"] for p in rec["pages"]] == ["p001", "p002", "p003"]


def test_cli_skips_declared_excluded_pages_and_records_them(tmp_path):
    write(tmp_path, 1, "Textus primus.")
    write(tmp_path, 3, "Textus ultimus.")
    args = ["--pages", str(tmp_path / "p{n:03d}.md"), "--out-dir", str(tmp_path / "out"),
            "--range", "1-3", "--skip-range", "2"]

    r = CliRunner().invoke(asm.app, args)

    assert r.exit_code == 0, r.output
    rec = json.loads((tmp_path / "out/ASSEMBLY.json").read_text())
    assert [p["name"] for p in rec["pages"]] == ["p001", "p003"]
    assert rec["skipped_pages"] == [2]


def test_sentence_may_end_inside_emphasis():
    from exscriptor import seams
    assert seams.seam_violations("*Datum Salmanticae, Anno Domini 1585.*") == []


def test_apparatus_blocks_are_not_prose_seams():
    from exscriptor import seams
    text = "Body sentence.\n\n^[6. *omnis usus* trp. OP.]\n\nNext sentence."
    assert seams.seam_violations(text) == []
    assert seams.paragraph_boundary_findings(text) == []


def test_page_foot_notes_wait_for_the_continued_paragraph():
    text, report, errors = asm.join_pages([
        page(1, "Primum caput. Dicit autem quod non\n\n^[1. Aug., *De Trin.*]\n\n^[2. Ps. 1, 1.]"),
        page(2, "erunt dii alii. Finis.\n\n**2.** Alia res."),
    ])
    assert errors == []
    assert text == ("Primum caput. Dicit autem quod non erunt dii alii. Finis."
                    "\n\n^[1. Aug., *De Trin.*]\n\n^[2. Ps. 1, 1.]\n\n**2.** Alia res.")
    assert any("page-foot notes held" in r for r in report)


def test_page_foot_notes_stay_put_when_the_next_page_starts_a_paragraph():
    text, _, errors = asm.join_pages([
        page(1, "Primum caput finitur.\n\n^[1. Aug.]"),
        page(2, "Sed contra est."),
    ])
    assert errors == []
    assert text == "Primum caput finitur.\n\n^[1. Aug.]\n\nSed contra est."


def test_page_foot_notes_hold_across_a_hyphen():
    text, _, _ = asm.join_pages([
        page(1, "dupli-\n\n^[1. Aug.]"),
        page(2, "citer est.\n\nAlia."),
    ])
    assert text == "dupliciter est.\n\n^[1. Aug.]\n\nAlia."


def test_fused_note_and_body_block_is_not_held():
    # A trailing block that fuses a margin note with body prose must stay
    # put: holding it past the next page would move body text out of order.
    text, report, errors = asm.join_pages([
        page(1, "Principium.\n\n^[1. Ad primum.] Ad primum dicitur quod non"),
        page(2, "procedit consequentia. Finis."),
    ])
    assert errors == []
    assert text == ("Principium.\n\n^[1. Ad primum.] Ad primum dicitur quod non "
                    "procedit consequentia. Finis.")
    assert not any("page-foot notes held" in r for r in report)


def test_opens_comment_declaration_is_harvested(tmp_path):
    p = tmp_path / "p1.md"
    p.write_text("Texto.\n\n<!-- opens: x; joins-next: space -->\n<!-- formatting: ok -->\n", encoding="utf-8")
    pg, problems = asm.load_page(p, 1)
    assert problems == [] and pg.declared == "space" and pg.body == "Texto."


def test_implicit_first_child_takes_the_text_after_its_parents_heading():
    structure = {
        "headings": {"distinctio": r"^\*\*DISTINCTIO\b", "caput": r"^\*\*Cap\."},
        "implicit_first": {"distinctio": "caput"},
        "sections": [
            {"key": "d1", "type": "distinctio", "parent": None},
            {"key": "d1c1", "type": "caput", "parent": "d1"},
            {"key": "d1c2", "type": "caput", "parent": "d1"},
            {"key": "d2", "type": "distinctio", "parent": None},
            {"key": "d2c1", "type": "caput", "parent": "d2"},
        ],
    }
    text = ("**DISTINCTIO I**\n\nPrimum caput.\n\n**Cap. 2 (5).**\n\nSecundum caput.\n\n"
            "**DISTINCTIO II**\n\n**Cap. 1 (6).**\n\nTertium caput.")
    out, errors = asm.split_sections(text, structure)
    assert errors == []
    assert out == {"d1c1": "Primum caput.", "d1c2": "Secundum caput.", "d2c1": "Tertium caput."}


def test_node_types_may_have_no_text_of_their_own():
    structure = {
        "headings": {"liber": r"^# LIBER\b", "caput": r"^\*\*Cap\."},
        "node_types": ["liber"],
        "sections": [
            {"key": "l1", "type": "liber", "parent": None},
            {"key": "l1c1", "type": "caput", "parent": "l1"},
            {"key": "l2", "type": "liber", "parent": None},
            {"key": "l2c1", "type": "caput", "parent": "l2"},
        ],
    }
    text = "# LIBER I\n\n**Cap. 1.**\n\nPrimum.\n\n# LIBER II\n\n**Cap. 1.**\n\nSecundum."
    out, errors = asm.split_sections(text, structure)
    assert errors == [] and out == {"l1c1": "Primum.", "l2c1": "Secundum."}
    structure.pop("node_types")
    out, _ = asm.split_sections(text, structure)
    assert out["l1"] == ""  # undeclared: the empty node survives and invariants() reports it


def test_a_section_without_a_heading_is_skipped_not_refused():
    structure = {
        "headings": {"articulus": r"^\*\*ARTICVLVS\b"},
        "sections": [{"key": f"a{n}", "type": "articulus"} for n in (1, 2, 3, 4)],
    }
    text = "**ARTICVLVS I.**\n\nPrimum.\n\n**ARTICVLVS II. & III.**\n\nSecundum.\n\n**ARTICVLVS IIII.**\n\nQuartum."
    out, _ = asm.split_sections(text, structure)
    assert out["a3"] == "Quartum."  # undeclared: matched by order, article 4's text lands on article 3
    structure["sections"][2].update(node=True, no_heading=True)
    out, errors = asm.split_sections(text, structure, last_page=9)
    assert errors == [] and out == {"a1": "Primum.", "a2": "Secundum.", "a4": "Quartum."}


def test_a_range_that_ends_inside_a_section_is_not_an_open_tail():
    """Reading a work wave by wave assembles a growing prefix: the last
    section then stops mid-sentence because its later pages are unread, not
    because the print stops there. The structure's printed_end tells them
    apart, so the wave check passes while the section is still incomplete."""
    structure = {
        "headings": {"caput": r"^\*\*CAPUT [IVX]+\."},
        "sections": [
            {"key": "c1", "type": "caput", "parent": None, "printed_start": 1, "printed_end": 4},
            {"key": "c2", "type": "caput", "parent": None, "printed_start": 5, "printed_end": 9},
        ],
    }
    pages = [page(1, "**CAPUT I.**\n\nPrimum capitulum"), page(2, "et medium capituli")]
    # the range stops at page 2 and the structure says c1 runs on to page 4:
    # the open tail is the range's edge, not a print defect
    part = asm.assemble(pages, structure=structure)
    assert part.errors == []
    assert part.truncated_tail == "c1"
    # the same pages, when the structure says the section ends at page 2,
    # must still end a sentence — the check is not weakened
    structure["sections"][0]["printed_end"] = 2
    closed = asm.assemble(pages, structure=structure)
    assert [e for e in closed.errors if "TAIL-TERMINAL" in e]
    assert closed.truncated_tail is None
    # a page that hands its paragraph on (joins-next: space) is the range's
    # edge even when the structure's printed_end agrees with the last page
    handoff = [page(1, "**CAPUT I.**\n\nPrimum capitulum"),
               page(2, "et medium capituli", "joins-next: space")]
    carried = asm.assemble(handoff, structure=structure)
    assert carried.errors == []
    assert carried.truncated_tail == "c1"


def test_multiple_italic_page_foot_notes_preserve_new_paragraph():
    text, report, errors = asm.join_pages([
        page(1, "Complete paragraph.\n\n^[1. *Aug. XIV.*]\n\n^[2. *Aug. XV.*]", "joins-next: para"),
        page(2, "New paragraph."),
    ])
    assert not errors
    assert text.endswith("^[2. *Aug. XV.*]\n\nNew paragraph.")
    assert not any("declared para, joined as space" in r for r in report)


def test_terminal_stop_inside_italics_preserves_page_paragraph():
    text, report, errors = asm.join_pages([
        page(1, "*Complete quotation.*", "joins-next: para"),
        page(2, "*An italic heading.*\n\nNew paragraph."),
    ])
    assert not errors
    assert text.startswith("*Complete quotation.*\n\n*An italic heading.*")
    assert not any("declared para, joined as space" in r for r in report)


def test_unnumbered_author_citations_keep_book_numbers():
    text = "a^[1. Reg. 23.] b^[4. Reg. 13.] c^[1. Cor. 4.] d^[35. Editor's note: typo.]"
    assert asm.renumber_footnotes(text, numbered_author_notes=False) == (
        "a^[1. Reg. 23.] b^[4. Reg. 13.] c^[1. Cor. 4.] d^[1. Editor's note: typo.]"
    )


def test_assembly_preserves_unnumbered_author_citations(tmp_path):
    write(tmp_path, 1, "Textus^[1. Reg. 23.] est.^[7. Editor's note: typo.]\n")
    page, errors = asm.load_page(tmp_path / "p001.md", 1)
    assert not errors
    result = asm.assemble([page], numbered_author_notes=False)
    assert not result.errors
    assert result.sections["assembled"] == "Textus^[1. Reg. 23.] est.^[1. Editor's note: typo.]"


def test_marginal_tag_is_dropped_and_note_kept():
    result = asm.assemble([page(1, "Qui dicebatur Possessor.^[⟦M⟧ *Habetur in bibliotheca.*] Et Gelasius dixit.")])
    body = result.sections["assembled"]
    assert "⟦M⟧" not in body and "Habetur in bibliotheca" in body
    assert not [e for e in result.errors if "sentinel" in e]


@pytest.mark.parametrize("name", ["Thomae", "Aug."])
def test_saint_initial_continues_across_page_boundary(name):
    first = "Hanc sententiam docet S."
    second = name + " in libro citato."
    text, report, errors = asm.join_pages([page(1, first), page(2, second)])
    assert text == first + " " + second
    assert errors == []
    assert asm.join_kind(first, "**II.** Alia sententia.") == "para"
    assert asm.join_kind("Finis est.", "Thomae sententia sequitur.") == "para"


def test_drop_layers_joins_across_dropped_zone():
    text = ("symbola\n<<<PLATES>>>\nplate words\n<<<END PLATES>>>\necclesiastica antiquitatis."
            "\n\nNovus. \n<<<PLATES>>>\nx\n<<<END PLATES>>>\n\nAlter.")
    kept, report, errors = asm.drop_layers(text, ("PLATES",))
    assert errors == []
    assert "<<<" not in kept
    assert "symbola ecclesiastica antiquitatis." in kept
    assert "Novus.\n\nAlter." in kept
    assert any("joined across dropped PLATES" in r for r in report)


def test_drop_layers_hyphen_joins_across_dropped_zone():
    text = "prin-\n<<<PLATES>>>\nx\n<<<END PLATES>>>\ncipium"
    kept, _, errors = asm.drop_layers(text, ("PLATES",))
    assert errors == []
    assert kept.replace("\n", " ").strip() == "principium"


def test_join_pages_keeps_zone_markers_on_own_lines():
    pages = [page(1, "symbola"), page(2, "<<<PLATES>>>\nx\n<<<END PLATES>>>"), page(3, "ecclesiastica.")]
    text, _, errors = asm.join_pages(pages)
    assert errors == []
    assert "<<<PLATES>>>\n" in text
    kept, _, errors = asm.drop_layers(text, ("PLATES",))
    assert errors == [] and "<<<" not in kept
    assert "symbola ecclesiastica." in kept


def scan_join_case(tmp_path, left="Finis est.", right="Addunt tamen aliquid."):
    write(tmp_path, 1, left + "\n\n<!-- notes: joins-next: space -->")
    write(tmp_path, 2, right)
    pages = [asm.load_page(tmp_path / f"p{n:03d}.md", n)[0] for n in (1, 2)]
    decisions = {"p001->p002": {
        "join": "space", "left_sha256": pages[0].sha256,
        "right_sha256": pages[1].sha256,
        "evidence": "Scan shows flush-left continuation; the next paragraph is indented.",
    }}
    path = tmp_path / "joins.json"
    args = ["--pages", str(tmp_path / "p{n:03d}.md"), "--range", "1-2",
            "--out-dir", str(tmp_path / "out"), "--join-decisions", str(path)]
    return args, path, decisions


def scan_unprinted_hyphen_case(tmp_path, left="**CAPUT I.**\n\nNo", right="tandum est."):
    write(tmp_path, 1, left + "\n\n<!-- notes: joins-next: hyphen -->")
    write(tmp_path, 2, right)
    pages = [asm.load_page(tmp_path / f"p{n:03d}.md", n)[0] for n in (1, 2)]
    decisions = {"p001->p002": {
        "join": "hyphen", "printed_hyphen": False,
        "left_sha256": pages[0].sha256, "right_sha256": pages[1].sha256,
        "evidence": "The print has adjacent word fragments without a hyphen.",
    }}
    path = tmp_path / "joins.json"
    args = ["--pages", str(tmp_path / "p{n:03d}.md"), "--range", "1-2",
            "--out-dir", str(tmp_path / "out"), "--join-decisions", str(path)]
    return args, path, decisions


def test_scan_adjudicated_join_concatenates_fragments_without_printed_hyphen(tmp_path):
    args, path, decisions = scan_unprinted_hyphen_case(tmp_path)
    path.write_text(json.dumps(decisions))
    result = CliRunner().invoke(asm.app, args)
    assert result.exit_code == 0, result.output
    assert (tmp_path / "out/assembled.md").read_text() == "**CAPUT I.**\n\nNotandum est.\n"
    record = json.loads((tmp_path / "out/ASSEMBLY.json").read_text())
    assert record["join_decisions"] == decisions


def test_unprinted_hyphen_join_concatenates_lowercase_word_fragments():
    pages = [
        asm.Page("p001", 1, None, "no", declared="hyphen", sha256="left"),
        asm.Page("p002", 2, None, "tandum est.", sha256="right"),
    ]
    decisions = {"p001->p002": {
        "join": "hyphen", "printed_hyphen": False,
        "left_sha256": "left", "right_sha256": "right",
        "evidence": "The adjudicated page boundary has adjacent word fragments.",
    }}
    text, _, errors = asm.join_pages(pages, join_decisions=decisions)
    assert errors == []
    assert text == "notandum est."


@pytest.mark.parametrize(("left", "right", "expected"), [
    ("**CAPUT I.**\n\n*No*", "*tandum* est.", "**CAPUT I.**\n\n*Notandum* est.\n"),
    ("**CAPUT I.**\n\n**No**", "**tandum** est.", "**CAPUT I.**\n\n**Notandum** est.\n"),
])
def test_unprinted_hyphen_join_preserves_emphasis_across_page_break(
        tmp_path, left, right, expected):
    args, path, decisions = scan_unprinted_hyphen_case(tmp_path, left, right)
    path.write_text(json.dumps(decisions))
    result = CliRunner().invoke(asm.app, args)
    assert result.exit_code == 0, result.output
    assert (tmp_path / "out/assembled.md").read_text() == expected


def test_unprinted_hyphen_join_still_requires_hashes_and_evidence(tmp_path):
    args, path, decisions = scan_unprinted_hyphen_case(tmp_path)
    decisions["p001->p002"]["left_sha256"] = "stale"
    path.write_text(json.dumps(decisions))
    result = CliRunner().invoke(asm.app, args)
    assert result.exit_code == 1 and "stale join decision page hash" in result.output
    assert not (tmp_path / "out").exists()

    args, path, decisions = scan_unprinted_hyphen_case(tmp_path)
    decisions["p001->p002"]["evidence"] = " "
    path.write_text(json.dumps(decisions))
    result = CliRunner().invoke(asm.app, args)
    assert result.exit_code == 1 and "join decision needs evidence" in result.output
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize(("join", "printed_hyphen", "reason"), [
    ("hyphen", "false", "printed_hyphen must be a boolean"),
    ("space", False, "printed_hyphen is only valid for a hyphen join"),
    ("para", False, "printed_hyphen is only valid for a hyphen join"),
])
def test_invalid_printed_hyphen_decision_refuses(tmp_path, join, printed_hyphen, reason):
    args, path, decisions = scan_unprinted_hyphen_case(tmp_path)
    decisions["p001->p002"].update(join=join, printed_hyphen=printed_hyphen)
    path.write_text(json.dumps(decisions))
    result = CliRunner().invoke(asm.app, args)
    assert result.exit_code == 1, result.output
    assert reason in result.output
    assert not (tmp_path / "out").exists()


def test_unprinted_hyphen_decision_cannot_hide_a_printed_hyphen(tmp_path):
    args, path, decisions = scan_unprinted_hyphen_case(tmp_path, "**CAPUT I.**\n\nNo-", "tandum est.")
    path.write_text(json.dumps(decisions))
    result = CliRunner().invoke(asm.app, args)
    assert result.exit_code == 1, result.output
    assert "printed_hyphen false conflicts with printed trailing hyphen" in result.output
    assert not (tmp_path / "out").exists()


def test_hyphen_join_without_flag_still_requires_printed_hyphen(tmp_path):
    args, path, decisions = scan_unprinted_hyphen_case(tmp_path)
    decisions["p001->p002"].pop("printed_hyphen")
    path.write_text(json.dumps(decisions))
    result = CliRunner().invoke(asm.app, args)
    assert result.exit_code == 1, result.output
    assert "hyphen join requires a printed trailing hyphen" in result.output
    assert not (tmp_path / "out").exists()


def test_hyphen_join_decision_without_printed_hyphen_flag_keeps_legacy_rule(tmp_path):
    args, path, decisions = scan_unprinted_hyphen_case(tmp_path, "**CAPUT I.**\n\nNo-", "tandum est.")
    decisions["p001->p002"].pop("printed_hyphen")
    path.write_text(json.dumps(decisions))
    result = CliRunner().invoke(asm.app, args)
    assert result.exit_code == 0, result.output
    assert (tmp_path / "out/assembled.md").read_text() == "**CAPUT I.**\n\nNotandum est.\n"


def test_scan_adjudicated_join_preserves_printed_paragraph(tmp_path):
    args, path, decisions = scan_join_case(tmp_path)
    path.write_text(json.dumps(decisions))
    result = CliRunner().invoke(asm.app, args)
    assert result.exit_code == 0, result.output
    assert (tmp_path / "out/assembled.md").read_text() == "Finis est. Addunt tamen aliquid.\n"
    record = json.loads((tmp_path / "out/ASSEMBLY.json").read_text())
    assert record["join_decisions"] == decisions


@pytest.mark.parametrize("field,value,reason", [
    ("left_sha256", "stale", "hash"),
    ("right_sha256", "stale", "hash"),
    ("join", "unknown", "join"),
    ("evidence", "", "evidence"),
    ("decision", None, "invalid join decision"),
])
def test_invalid_scan_join_refuses_to_write(tmp_path, field, value, reason):
    args, path, decisions = scan_join_case(tmp_path)
    if field == "decision":
        decisions["p001->p002"] = value
    else:
        decisions["p001->p002"][field] = value
    path.write_text(json.dumps(decisions))
    result = CliRunner().invoke(asm.app, args)
    assert result.exit_code == 1, result.output
    assert reason in result.output.lower()
    assert not (tmp_path / "out").exists()


def test_unadjudicated_declared_join_mismatch_refuses_in_decision_mode(tmp_path):
    args, path, _ = scan_join_case(tmp_path)
    path.write_text("{}")
    result = CliRunner().invoke(asm.app, [*args, "--strict-declared-joins"])
    assert result.exit_code == 1, result.output
    assert "adjudication required" in result.output
    assert not (tmp_path / "out").exists()


def test_join_decisions_override_one_boundary_without_refusing_untouched_pages(tmp_path):
    # Page 1->2 has a scan-adjudicated override; page 2->3 has a noisy reader-declared
    # joins-next that disagrees with mechanical inference and must not block the build.
    p1 = tmp_path / "p001.md"
    p2 = tmp_path / "p002.md"
    p3 = tmp_path / "p003.md"
    p1.write_text("Finis est.\n<!-- notes: joins-next: space -->\n", encoding="utf-8")
    p2.write_text("Addunt tamen aliquid.\n<!-- notes: joins-next: space -->\n", encoding="utf-8")
    p3.write_text("Alia sententia.\n<!-- notes: joins-next: para -->\n", encoding="utf-8")
    pages = [asm.load_page(p, i)[0] for i, p in enumerate((p1, p2, p3), 1)]
    decisions = {"p001->p002": {
        "join": "space", "left_sha256": pages[0].sha256, "right_sha256": pages[1].sha256,
        "evidence": "Scan shows flush-left continuation on p002.",
    }}
    path = tmp_path / "joins.json"
    path.write_text(json.dumps(decisions))
    args = ["--pages", str(tmp_path / "p{n:03d}.md"), "--range", "1-3",
            "--out-dir", str(tmp_path / "out"), "--join-decisions", str(path)]
    result = CliRunner().invoke(asm.app, args)
    assert result.exit_code == 0, result.output
    assert (tmp_path / "out/assembled.md").read_text() == "Finis est. Addunt tamen aliquid.\n\nAlia sententia.\n"


def test_adjudicated_continuation_holds_page_foot_notes(tmp_path):
    args, path, decisions = scan_join_case(tmp_path, "Textus.\n\n^[Nota.]", "Continuatio.")
    path.write_text(json.dumps(decisions))
    result = CliRunner().invoke(asm.app, args)
    assert result.exit_code == 0, result.output
    assert (tmp_path / "out/assembled.md").read_text() == "Textus. Continuatio.\n\n^[Nota.]\n"


@pytest.mark.parametrize("value", [None, [], "not an object"])
def test_join_decision_file_requires_object(tmp_path, value):
    args, path, _ = scan_join_case(tmp_path)
    path.write_text(json.dumps(value))
    result = CliRunner().invoke(asm.app, args)
    assert result.exit_code == 1, result.output
    assert "must be an object" in result.output
    assert not (tmp_path / "out").exists()


def test_unknown_decision_boundary_refuses(tmp_path):
    args, path, decisions = scan_join_case(tmp_path)
    decisions["p001->p003"] = decisions.pop("p001->p002")
    path.write_text(json.dumps(decisions))
    result = CliRunner().invoke(asm.app, args)
    assert result.exit_code == 1, result.output
    assert "unknown join decision boundary" in result.output
    assert not (tmp_path / "out").exists()


def test_adjudicated_hyphen_continuation_holds_page_foot_notes(tmp_path):
    args, path, decisions = scan_join_case(tmp_path, "Textus in-\n\n^[Nota.]", "cipit.")
    left = tmp_path / "p001.md"
    left.write_text(left.read_text().replace("joins-next: space", "joins-next: hyphen"))
    decisions["p001->p002"].update(join="hyphen", left_sha256=asm.load_page(left, 1)[0].sha256)
    path.write_text(json.dumps(decisions))
    result = CliRunner().invoke(asm.app, args)
    assert result.exit_code == 0, result.output
    assert (tmp_path / "out/assembled.md").read_text() == "Textus incipit.\n\n^[Nota.]\n"


@pytest.mark.parametrize('rubric', ['Summa rei.', '*Summa rei.*'])
def test_paragraph_rubric_becomes_italic_run_in_after_numeral(rubric):
    result = asm.assemble([page(1, f'**12.** Corpus^[⟦M⟧⟦R⟧ {rubric}] est.^[7. Nota.]')])
    assert result.errors == []
    assert result.sections['assembled'] == '**12.** *Summa rei*.— Corpus est.^[1. Nota.]'


def test_rubric_on_later_page_moves_to_joined_paragraph_start():
    result = asm.assemble([page(1, 'Corpus incipit et'),
                           page(2, 'sequitur^[⟦M⟧⟦R⟧ Summa] usque ad finem.')])
    assert result.errors == []
    assert result.sections['assembled'] == '*Summa*.— Corpus incipit et sequitur usque ad finem.'


def test_rubric_moves_after_section_splitting_and_preserves_other_notes():
    result = asm.assemble([page(1, '**CAPUT I.** Corpus^[⟦M⟧⟦R⟧ Summa.] est.^[⟦M⟧ Aug. lib. 1.]^[9. Nota.]')],
                          structure={'headings': {'cap': r'^\*\*CAPUT'},
                                     'sections': [{'key': 'c1', 'type': 'cap'}]})
    assert result.errors == []
    assert result.sections['c1'] == '*Summa*.— Corpus est.^[Aug. lib. 1.]^[1. Nota.]'


@pytest.mark.parametrize('body', [
    'Corpus^[⟦M⟧⟦R⟧ ] est.',
    "Corpus^[⟦M⟧⟦R⟧ Summa^[Editor's note: sic.]] est.",
    'Corpus^[⟦M⟧⟦R⟧ Summa est.',
    'Corpus^[⟦M⟧⟦R⟧ *Summa] est.',
    'Corpus^[⟦M⟧ Citation ⟦R⟧ Summa] est.',
    'Corpus^[1. Nota^[⟦M⟧⟦R⟧ Summa]] est.',
])
def test_ambiguous_or_malformed_rubric_refuses(body):
    result = asm.assemble([page(1, body)])
    assert any('rubric' in error for error in result.errors)


def test_rubric_preserves_roman_paragraph_numeral():
    result = asm.assemble([page(1, '**XII.** Corpus^[⟦M⟧⟦R⟧ Summa.] est.')])
    assert result.errors == []
    assert result.sections['assembled'] == '**XII.** *Summa*.— Corpus est.'


@pytest.mark.parametrize('numbered', [True, False])
def test_rubrics_preserve_footnote_sequence_across_sections(numbered):
    result = asm.assemble([page(1, '**CAPUT I.**\n\nCorpus^[⟦M⟧⟦R⟧ Summa] est.^[8. Editor\'s note: sic.]'
                                  '\n\n**CAPUT II.**\n\nAliud^[⟦M⟧⟦R⟧ Alia] est.^[9. Editor\'s note: sic.]')],
                          structure={'headings': {'cap': r'^\*\*CAPUT'},
                                     'sections': [{'key': 'c1', 'type': 'cap'}, {'key': 'c2', 'type': 'cap'}]},
                          numbered_author_notes=numbered)
    assert result.errors == []
    assert result.sections == {'c1': "*Summa*.— Corpus est.^[1. Editor's note: sic.]",
                               'c2': "*Alia*.— Aliud est.^[2. Editor's note: sic.]"}


@pytest.mark.parametrize('numbered', [True, False])
def test_footnotes_start_again_in_the_second_work(numbered):
    note = "^[8. Editor's note: sic.]"
    result = asm.assemble([page(1, '\n\n'.join(f'**CAPUT {n}.**\n\nCorpus{note} est.' for n in ('I', 'II', 'III')))],
                          structure={'headings': {'cap': r'^\*\*CAPUT'},
                                     'sections': [{'key': 'a1', 'type': 'cap', 'work': 'a'}, {'key': 'a2', 'type': 'cap', 'work': 'a'},
                                                  {'key': 'b1', 'type': 'cap', 'work': 'b'}]},
                          numbered_author_notes=numbered)
    assert result.errors == []
    assert result.sections == {k: f"Corpus^[{n}. Editor's note: sic.] est." for k, n in (('a1', 1), ('a2', 2), ('b1', 1))}


def test_numeral_anchored_note_stays_before_run_in_rubric():
    result = asm.assemble([page(1, '**12.**^[8. Nota.] Corpus^[⟦M⟧⟦R⟧ Summa.] est.')])
    assert result.errors == []
    assert result.sections['assembled'] == '**12.**^[1. Nota.] *Summa*.— Corpus est.'


def test_editorial_note_cannot_be_a_rubric():
    result = asm.assemble([page(1, "Corpus^[⟦M⟧⟦R⟧ Editor's note: Summa.] est.")])
    assert any('rubric' in error for error in result.errors)


@pytest.mark.parametrize('second', ['Summa.', 'Alia ratio.'])
def test_multiple_rubrics_preserve_each_summary_in_print_order(second):
    result = asm.assemble([page(1, f'**12.** Corpus^[⟦M⟧⟦R⟧ Summa.] est^[⟦M⟧⟦R⟧ {second}].^[7. Nota.]')])
    assert result.errors == []
    assert result.sections['assembled'] == f'**12.** *Summa*.— *{second[:-1]}*.— Corpus est.^[1. Nota.]'


def test_complementary_rubrics_on_joined_pages_stay_in_print_order():
    result = asm.assemble([page(1, '**III.** Corpus^[⟦M⟧⟦R⟧ Prima ratio.] incipit et'),
                           page(2, 'sequitur^[⟦M⟧⟦R⟧ Secunda ratio.] usque ad finem.')])
    assert result.errors == []
    assert result.sections['assembled'] == '**III.** *Prima ratio*.— *Secunda ratio*.— Corpus incipit et sequitur usque ad finem.'


def test_explicit_editor_note_travels_with_rubric_not_with_body_anchor():
    result = asm.assemble([page(1, "**II.** Corpus^[⟦M⟧⟦R⟧ S. Aug. doctrina H. S. Prospero commendata.]^[⟦R-NOTE⟧ Editor's note: the print has H. before S. Prospero.] est.^[7. Nota.]")])
    assert result.errors == []
    assert result.sections['assembled'] == "**II.** *S. Aug. doctrina H. S. Prospero commendata*^[1. Editor's note: the print has H. before S. Prospero.].— Corpus est.^[2. Nota.]"


def test_each_rubric_keeps_its_own_explicit_editor_note_in_order():
    result = asm.assemble([page(1, "Corpus^[⟦M⟧⟦R⟧ Prima.]^[⟦R-NOTE⟧ 8. Editor's note: primum.] et^[⟦M⟧⟦R⟧ Secunda.]^[⟦R-NOTE⟧ Editor's note: secundum.] finis.")])
    assert result.errors == []
    assert result.sections['assembled'] == "*Prima*^[1. Editor's note: primum.].— *Secunda*^[2. Editor's note: secundum.].— Corpus et finis."


def test_adjacent_editor_note_without_attachment_marker_keeps_body_anchor():
    result = asm.assemble([page(1, "Corpus^[⟦M⟧⟦R⟧ Summa.]^[Editor's note: corpus.] est.")])
    assert result.errors == []
    assert result.sections['assembled'] == "*Summa*.— Corpus^[1. Editor's note: corpus.] est."


@pytest.mark.parametrize('body', [
    "Corpus^[⟦R-NOTE⟧ Editor's note: sic.] est.",
    "Corpus^[⟦M⟧⟦R⟧ Summa.] ^[⟦R-NOTE⟧ Editor's note: sic.] est.",
    "Corpus^[⟦M⟧⟦R⟧ Summa.]^[⟦R-NOTE⟧ Citation.] est.",
    "Corpus^[⟦M⟧⟦R⟧ Summa.]^[⟦R-NOTE⟧ Editor's note: sic. est.",
])
def test_misplaced_or_malformed_rubric_attachment_refuses(body):
    result = asm.assemble([page(1, body)])
    assert any('rubric' in error for error in result.errors)


@pytest.mark.parametrize(('left', 'right', 'expected'), [
    ('spiri-^[⟦M⟧ Ezech. 11.]', 'tum novum.', 'spiritum^[⟦M⟧ Ezech. 11.] novum.'),
    ('*spiri-*^[⟦M⟧ *Ezech. 11.*]', '*tum novum.*', '*spiritum^[⟦M⟧ *Ezech. 11.*] novum.*'),
    ('**testi-**^[A [display|target].]^[B.]', '**monium**, deinde.', '**testimonium^[A [display|target].]^[B.]**, deinde.'),
])
def test_hyphen_with_inline_notes_anchors_notes_after_completed_word(left, right, expected):
    text, _, errors = asm.join_pages([page(1, left), page(2, right)])
    assert errors == []
    assert text == expected


def test_inline_note_hyphen_obeys_hash_bound_decision():
    left = asm.Page('p001', 1, None, '*ver-*^[Citation.]', declared='hyphen', sha256='left')
    right = asm.Page('p002', 2, None, '*bum.*', sha256='right')
    decision = {'join': 'hyphen', 'left_sha256': 'left', 'right_sha256': 'right', 'evidence': 'Printed split word.'}
    text, _, errors = asm.join_pages([left, right], join_decisions={'p001->p002': decision})
    assert errors == []
    assert text == '*verbum^[Citation.].*'
    decision['printed_hyphen'] = False
    _, _, errors = asm.join_pages([left, right], join_decisions={'p001->p002': decision})
    assert any('conflicts with printed trailing hyphen' in e for e in errors)


def test_inline_notes_without_hyphen_keep_their_existing_anchor():
    text, _, errors = asm.join_pages([page(1, 'Verbum^[Citation.]'), page(2, 'sequitur.')])
    assert errors == []
    assert text == 'Verbum^[Citation.] sequitur.'


def test_inline_note_join_does_not_split_a_combining_abbreviation_mark():
    text, _, errors = asm.join_pages([page(1, 'no-^[Citation.]'), page(2, 'ta\u0304dum est.')])
    assert errors == []
    assert text == 'nota\u0304dum^[Citation.] est.'


def test_invariants_refuse_a_nested_note():
    errs = asm.invariants("s", "Verba^[1. censeas^[2. Editor's note: x.] vero.] sunt.")
    assert any("nested inline note" in e for e in errs)


def test_declared_non_prose_tail_preserves_imprint_without_weakening_prose():
    structure = {
        "headings": {"section": r"^\*\*(?:TITLE|BODY|INDEX)\.\*\*$"},
        "sections": [
            {"key": "front", "type": "section", "non_prose": True},
            {"key": "body", "type": "section"},
            {"key": "contents", "type": "section", "non_prose": True},
        ],
    }
    text = "**TITLE.**\n\nMCMXX\n\n**BODY.**\n\nTextus integer.\n\n**INDEX.**\n\nElenchus rerum quae hic continentur"
    result = asm.assemble([page(1, text)], structure=structure)
    assert result.errors == []
    assert result.sections["front"] == "MCMXX"
    assert result.sections["contents"] == "Elenchus rerum quae hic continentur"
    assert any("non-prose" in line for line in result.report)
    broken = asm.assemble([page(1, text.replace("Textus integer.", "Textus integer"))], structure=structure)
    assert any("body: seam TAIL-TERMINAL" in e for e in broken.errors)
    structure["sections"][2].pop("non_prose")
    undeclared = asm.assemble([page(1, text)], structure=structure)
    assert any("contents: seam TAIL-TERMINAL" in e for e in undeclared.errors)


@pytest.mark.parametrize("body, expected", [
    ("Caput prim-", "TAIL-TERMINAL"),
    ("Textus.^[1. Nota", "inline note"),
    ("Textus ⟦?⟧", "sentinel"),
    ("lowercase entry", "LOWER-START"),
])
def test_non_prose_declaration_keeps_other_defect_gates(body, expected):
    structure = {"pre": "front", "headings": {"front": r"(?!)"},
                 "sections": [{"key": "front", "type": "front", "non_prose": True}]}
    result = asm.assemble([page(1, body)], structure=structure)
    assert any(expected in e for e in result.errors)


def test_non_prose_declaration_requires_boolean():
    structure = {"pre": "front", "headings": {"front": r"(?!)"},
                 "sections": [{"key": "front", "type": "front", "non_prose": "false"}]}
    with pytest.raises(asm.AssemblyError, match="non_prose.*boolean"):
        asm.assemble([page(1, "Imprint 1900")], structure=structure)


def test_parent_colon_may_introduce_the_next_section():
    structure = {
        'headings': {'chapter': r'^\*\*CAPUT', 'part': r'^\*\*PARS'},
        'sections': [
            {'key': 'parent', 'type': 'chapter', 'parent': None},
            {'key': 'child', 'type': 'part', 'parent': 'parent'},
        ],
    }
    pages = [page(1, '**CAPUT I.**\n\nSequuntur quaestiones:\n\n**PARS I.**\n\nResponsio completa.')]
    result = asm.assemble(pages, structure=structure)
    assert result.errors == []
    assert result.sections['parent'] == 'Sequuntur quaestiones:'


def test_invalid_joins_next_declaration_is_refused(tmp_path):
    p = tmp_path / "pg-001.md"
    p.write_text("<!-- notes: joins-next: bogus -->\n\nTextus.\n")
    _, problems = asm.load_page(p, 1)
    assert any("invalid joins-next value 'bogus'" in e for e in problems)


def test_node_only_parent_section_is_not_refused_as_empty():
    structure = {
        "headings": {"quaestio": r"^\*\*QUAESTIO", "articulus": r"^\*\*ARTICULUS"},
        "sections": [
            {"key": "q71", "type": "quaestio", "parent": None},
            {"key": "q71a1", "type": "articulus", "parent": "q71"},
        ],
    }
    pages = [page(1, "**QUAESTIO LXXI**\n\n**ARTICULUS I**\n\nRespondeo dicendum est.")]
    result = asm.assemble(pages, structure=structure)
    assert result.errors == []


def test_drop_layers_unwraps_the_kept_zone():
    """Two works on one page (Leonine: St Thomas and Cajetan). Dropping one yields
    the other with its own zone markers gone and its text joined across the gap."""
    text = ("<<<THOMAS>>>\nRespondeo dicendum quod\n<<<END THOMAS>>>\n<<<CAIETANUS>>>\nIn articulo.\n"
            "<<<END CAIETANUS>>>\n<<<THOMAS>>>\nangelus intelligit.\n<<<END THOMAS>>>")
    kept, _, errors = asm.drop_layers(text, ("CAIETANUS",))
    assert errors == [] and "<<<" not in kept
    assert "Respondeo dicendum quod angelus intelligit." in kept
    other, _, errors = asm.drop_layers(text, ("THOMAS",))
    assert errors == [] and other.strip() == "In articulo."


def test_assemble_record_option_writes_custom_assembly_record_name(tmp_path):
    """Multi-work directories (e.g. Leonine Thomas + Cajetan) write separate ASSEMBLY-<who>.json files."""
    from typer.testing import CliRunner
    (tmp_path / "diplomatic").mkdir()
    (tmp_path / "diplomatic" / "pg-001.md").write_text(
        "Respondeo dicendum est.\n<!-- notes: joins-next: para -->\n", encoding="utf-8"
    )
    out_dir = tmp_path / "assembled"
    r = CliRunner().invoke(asm.app, [
        "--pages", str(tmp_path / "diplomatic" / "pg-{n:03d}.md"),
        "--range", "1-1",
        "--out-dir", str(out_dir),
        "--record", "ASSEMBLY-thomas.json",
    ])
    assert r.exit_code == 0, r.output
    assert (out_dir / "ASSEMBLY-thomas.json").is_file()
    assert not (out_dir / "ASSEMBLY.json").exists()


def test_drop_layers_joins_the_kept_zone_across_a_page_break():
    """A sentence of St Thomas cut at a page foot, with Cajetan between the halves."""
    text = ("<<<THOMAS>>>\nmedium inter potentiam et\n<<<END THOMAS>>>\n\n<<<CAIETANUS>>>\nIV. Circa.\n"
            "<<<END CAIETANUS>>>\n\n<<<THOMAS>>>\nactum. Si ergo.\n<<<END THOMAS>>>")
    kept, _, errors = asm.drop_layers(text, ("CAIETANUS",))
    assert errors == [] and kept.strip() == "medium inter potentiam et actum. Si ergo."


def test_italic_closed_after_a_page_hyphen_ends_with_the_word():
    # Billuart IV: the foot closes the italic after the hyphen and the next page does not reopen it;
    # the join dropped the closer and left the span open (a stray star on the review page).
    text, _, errors = asm.join_pages([
        page(1, "Verba *ſacramen-*", "joins-next: hyphen"),
        page(2, "talia ſunt. Finis."),
    ])
    assert text == "Verba *ſacramentalia* ſunt. Finis."
    assert errors == []


def test_a_seam_waived_for_preflight_is_waived_for_the_assembler(tmp_path, capsys):
    # Billuart VI: « De his ordine disputaturus, sit » runs into « ARTICULUS V. »: the print's own
    err = "a-4: seam TAIL-TERMINAL at block 9: 'no sentence-terminal: disputaturus, sit'"
    finding = asm.seam_finding(err)
    assert finding == "a-4 [la] block 10: TAIL-TERMINAL: 'no sentence-terminal: disputaturus, sit'"
    w = tmp_path / "preflight-waivers.json"
    w.write_text(json.dumps([{"gate": "seams", "finding": finding, "reason": ""}]))
    assert asm._waive_seams([err, "other"], w) == [err, "other"]  # a waiver needs its reason
    w.write_text(json.dumps([{"gate": "seams", "finding": finding, "reason": "the print runs it into the heading"}]))
    assert asm._waive_seams([err, "other"], w) == ["other"]
    # a title line removed above it shifts the block: the waiver still holds
    assert asm._waive_seams([err.replace("block 9", "block 8")], w) == []


def test_a_margin_note_keeps_its_leading_numeral(tmp_path):
    write(tmp_path, 1, "**QUAESTIO I.**\n\n**De Deo.**\n\nUt Isaiae liii^[⟦M⟧ 12. Cf. infra.] dicitur^[3. Nota.] et finis.\n")
    (tmp_path / "s.json").write_text(json.dumps(STRUCTURE))
    r = CliRunner().invoke(asm.app, ["--pages", str(tmp_path / "p{n:03d}.md"), "--structure",
                                     str(tmp_path / "s.json"), "--out-dir", str(tmp_path / "out"), "--range", "1-1"])
    assert r.exit_code == 0, r.output
    assert "liii^[12. Cf. infra.] dicitur^[1. Nota.]" in (tmp_path / "out/q1.md").read_text()


def test_join_decision_reaches_a_paragraph_under_the_kept_zones_markers():
    """One work of two on the page: its paragraph runs over the page turn after a full stop."""
    left = asm.Page('p001', 1, None, '<<<A>>>\nPrima pars finita est.\n<<<END A>>>', sha256='left')
    right = asm.Page('p002', 2, None, '<<<A>>>\nSecunda sequitur.\n<<<END A>>>\n\n<<<B>>>\nAliena.\n<<<END B>>>', sha256='right')
    decision = {'join': 'space', 'left_sha256': 'left', 'right_sha256': 'right', 'evidence': 'Flush left on the scan.'}
    text, _, errors = asm.join_pages([left, right])
    assert asm.drop_layers(text, ('B',))[0].strip() == 'Prima pars finita est.\n\nSecunda sequitur.'
    text, _, errors = asm.join_pages([left, right], join_decisions={'p001->p002': decision})
    assert errors == []
    kept, _, errors = asm.drop_layers(text, ('B',))
    assert errors == [] and kept.strip() == 'Prima pars finita est. Secunda sequitur.'
    assert asm.drop_layers(text, ())[2]  # with no layer dropped the decision cannot land: refused, not lost


def test_a_title_line_the_spelling_list_changed_is_still_the_title():
    # Correctorium art. 110 (2026-12-11): structure.json kept the print's « coeli », the edition
    # spells « caeli », and the title stayed in the body as its first paragraph.
    structure = {"headings": {"articulus": r"^\*\*ARTICULUS\b"}, "title_line": True,
                 "sections": [{"key": "a1", "type": "articulus", "title": "Quod motus coeli est a principio intellectivo"}]}
    out, errors = asm.split_sections("**ARTICULUS I.**\n\nQuod motus caeli est a principio intellectivo.\n\nItem dicit.\n", structure)
    assert errors == [] and out == {"a1": "Item dicit."}
