import os

from exscriptor.check_markers import check_page

ZONED = """<<<AUTHOR>>>
text [*1] and [*2]
<<<AUTHOR-MARGINALIA>>>
*1 a note
*2 another
<<<AUTHOR-APPARATUS>>>
1) apparatus
"""


def test_clean_page():
    assert check_page(ZONED, "pg-001") == []


def test_missing_marginalia():
    bad = ZONED.replace("*2 another\n", "")
    issues = check_page(bad, "pg-002")
    assert any("has no marginalia line" in i for i in issues)


from exscriptor.check_markers import comment_issues


def test_balanced_comment_layer_is_clean():
    assert comment_issues("body text\n\n<!-- notes: marginals: x | flags: none -->\n", "p1") == []


def test_unterminated_comment_is_flagged():
    issues = comment_issues("body text\n\n<!-- notes: marginals: x | band geometry: y\n", "p491")
    assert any("unbalanced HTML comment" in i for i in issues)
    assert any("leaked into the body" in i for i in issues)


def test_leaked_note_vocabulary_is_flagged():
    issues = comment_issues("body text | marginals (dropped): none\n", "p2")
    assert any("vocabulary" in i for i in issues)


from exscriptor.check_markers import markup_issues


def test_balanced_italics_are_clean():
    assert markup_issues("text *italic* more *italic* end\n", "p1") == []


def test_unbalanced_italic_flagged():
    issues = markup_issues("text *opens and never closes\n", "p663")
    assert any("unbalanced italic markers" in i for i in issues)


def test_bold_heading_markers_do_not_count_as_italics():
    assert markup_issues("**§ II.**\n\ntext *a* and *b*\n", "p2") == []


def test_bold_numbered_rubric_is_not_mistaken_for_italic_markup():
    assert markup_issues("**1. Rubric.**\n", "p2", apparatus_keys=True) == []


def test_numeric_italic_title_is_not_mistaken_for_an_apparatus_key():
    text = "In libro *83 Quaestionum*³ and [*3] marginal key\n*4 note\n"
    assert markup_issues(text, "p2", apparatus_keys=True) == []


def test_forbidden_triple_asterisk_heading():
    issues = markup_issues("***Resolutio dubii, quoad secundam partem.***\n", "p729")
    assert any("forbidden heading form" in i for i in issues)


def test_canonical_bold_italic_heading_is_clean():
    assert markup_issues("**§ II. *Resolutio dubii, quoad secundam partem*.**\n", "p729") == []


def test_odd_asterisks_on_one_line_flagged():
    issues = markup_issues("text *opens and never closes\n", "p663")
    assert any("unbalanced italic markers on one line" in i for i in issues)


def test_cross_page_span_closed_at_foot_is_clean():
    # the run's convention: close at the page foot, re-open at the next head
    assert markup_issues("*Nec propterea nego ullam maximam ex sen-*\n", "p148") == []


def test_bold_italic_subtitle_heading_is_clean():
    assert markup_issues("***Diluuntur argumenta initio adducta*.**\n", "p576") == []


def test_italic_run_opening_on_a_paragraph_number_is_not_stripped():
    # page-file convention: the italic run may open on the paragraph number
    assert markup_issues("*9 Ad primam respondet P. Herice, 1. part. tract. 1.*\n", "p494") == []


def test_apparatus_keys_ignored_when_asked():
    zoned = "<<<AUTHOR>>>\ntext [*1] and [*2]\n<<<AUTHOR-MARGINALIA>>>\n*1 a note\n*2 another\n"
    assert markup_issues(zoned, "p1", apparatus_keys=True) == []


from exscriptor.check_markers import wrap_issues


def test_hard_wrapped_page_flagged():
    page = "\n\n".join([
        "Probatur primo, quia sicut aliquid est",
        "in genere causæ, ita est",
        "in genere effectus, et",
        "hoc patet ex dictis.",
    ]) + "\n"
    assert wrap_issues(page, "p474")


def test_paragraph_per_line_is_clean():
    page = ("Probatur primo, quia sicut aliquid est in genere causæ, ita est in genere effectus, et hoc patet ex dictis.\n\n"
            "Secundo arguitur contra hanc sententiam, quia repugnat perfectioni divinæ, ut supra ostensum est.\n\n"
            "Tertio, quia sequeretur Deum non esse primam causam omnium rerum, quod est absurdum.\n")
    assert wrap_issues(page, "p500") == []


def test_single_seam_break_is_tolerated():
    page = "text that continues onto\n\nmore of the same paragraph here, and then it closes.\n"
    assert wrap_issues(page, "p1") == []


def test_lettered_items_are_not_hard_wrapping():
    # The print's own lettered items: the sentence before the first runs on
    # ('…ideo'), and each item opens on its label, not on a prose word.
    page = ("\n\n".join([
        "casibus, non agit voluntas conformiter ad naturam rationis, nec ideo",
        "a) opinio aliquando vocatur *dubium late dictum*^[2. Cfr. S. Alphonsus.],",
        "b) immoratio intellectus in considerandis rationibus minus gravibus ; unde",
        "c) solent moralistae loqui de opinione *magis*, *aeque*, et *minus probabili*^[3. Cfr. n. 71.].",
    ]) + "\n")
    assert wrap_issues(page, "pg-066") == []


def test_ordinal_lettered_items_are_not_hard_wrapping():
    page = ("\n\n".join([
        "et ideo distinguuntur gradus secundum rationes, ita ut",
        "1ᵘˢ est *consiliari*, et",
        "2ᵘˢ est *iubere*, et",
        "3ᵗⁱᵘˢ est *executionem* peragere.",
    ]) + "\n")
    assert wrap_issues(page, "pg-034") == []


def test_template_comment_keys_are_house_form_but_strangers_are_not():
    page = ("body\n\n<!-- opens: tis; joins-next: space -->\n"
            "<!-- formatting: running head omitted. -->\n<!-- catchword: ciui -->\n")
    assert comment_issues(page, "p1") == []
    assert any("not in house form" in i for i in comment_issues("body <!-- supersedes previous -->", "p2"))


def test_asterisk_note_mark_is_not_an_italic_marker():
    assert markup_issues("text *a* end.^[* The note.]\n", "p713") == []
    assert markup_issues("*Thesis.*^[*. Note with *b*.]\n", "p713") == []


def test_page_refuses_nested_and_cut_notes():
    from exscriptor.check_markers import markup_issues
    ok = ("Verba^[1. censeas. [Editor's note: the print reads *Quiquid*; read *Quidquid*.]] et "
          "habet^[2. sese habet ap-⟦NOTE-CONTINUES⟧]\n")
    assert markup_issues(ok, "p") == []
    nested = "Verba^[1. censeas^[Editor's note: x.] vero.]\n"
    assert "nested inline note" in " ".join(markup_issues(nested, "p"))
    assert "note ends mid-word" in " ".join(markup_issues("habet^[2. sese habet ap-]\n", "p"))


def test_wrap_issues_closing_curly_quote_ends_a_sentence():
    # a block that closes on a curly quote is a finished sentence, so the next
    # block opening lower-case (a verse quotation, then the author's "et dicit")
    # is no hard wrap: three such pairs must not trip the gate
    page = "Dicit Boethius:\n\n“A\nb\nc,”\n\net loquitur de creatore.\n\n“d,”\n\net alia.\n\n“e,”\n\net alia.\n"
    assert wrap_issues(page, "pg-137") == []
