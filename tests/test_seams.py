from exscriptor import seams


def test_emphasized_list_labels_are_not_lowercase_starts():
    # house style sets list labels in italics: "*a)* ..." is a list item, not a seam
    text = "Thesis dicit.\n\n*a)* primum punctum est.\n\n*b)* secundum punctum est."
    assert not [v for v in seams.seam_violations(text) if v[1] == "LOWER-START"]


def test_a_bracketed_enumerator_is_a_list_label():
    # Joachim's De lineis insecabilibus (Oxford 1908) opens his arguments "(ii) Again, ...", "(a) Since ...":
    # 28 false LOWER-START findings; a word in brackets that is not an enumerator is still a seam
    text = "Thesis.\n\n(ii) Again, if there is an Idea.\n\n(a) Since the Now.\n\n(12) Twelfth.\n\n(and so) on."
    found = [v for v in seams.seam_violations(text) if v[1] == "LOWER-START"]
    assert len(found) == 1


def test_letter_marker_with_asterisks_around_the_letter_is_a_list_item():
    # Franzelin's print sets the letter alone in italics: "*a*) Nihil ..." is a list item
    text = "Thesis dicit.\n\n*a*) Nihil omnino aliud.\n\n*b*) Alii ex Patribus."
    assert not [v for v in seams.seam_violations(text) if v[1] == "LOWER-START"]


def test_superscript_ordinal_label_is_not_a_lowercase_start():
    # Franzelin's thesis lists: "1ᵐ *Testimonium*" and "3ⁱᵒ. Deus" open with a capital after the label
    text = "Thesis dicit.\n\n1ᵐ *Testimonium* citatum.\n\n3ⁱᵒ. Deus non est bonum formale."
    assert not [v for v in seams.seam_violations(text) if v[1] == "LOWER-START"]


def test_feminine_ordinal_label_is_not_a_lowercase_start():
    # Merkelbach numbers the cardinal virtues "1ª et praecipua est *prudentia*",
    # "2ª est *iustitia*" …: a number with an ordinal mark is a list label.
    text = ("Ordo est naturalis.\n\n1ª et praecipua est *prudentia*.\n\n"
            "2ª est *iustitia*.\n\n3ª est *fortitudo*.\n\n4ª est *temperantia*.")
    assert not [v for v in seams.seam_violations(text) if v[1] == "LOWER-START"]


def test_masculine_ordinal_label_is_not_a_lowercase_start():
    text = "Ordo est naturalis.\n\n1º est *prudentia*.\n\n2º est *iustitia*."
    assert not [v for v in seams.seam_violations(text) if v[1] == "LOWER-START"]


def test_latin_us_ordinal_label_with_lowercase_body_is_not_a_lowercase_start():
    # Merkelbach numbers the acts of prudence '**1ᵘˢ** est *consiliari*',
    # '**2ᵘˢ** est de inventis *iudicare*': the label is bold, and the body
    # after it begins lowercase — still a list item, not a split paragraph.
    text = ("Tres sunt actus.\n\n**1ᵘˢ** est *consiliari* seu *deliberare*.\n\n"
            "**2ᵘˢ** est de inventis *iudicare*.\n\n**3ᵘˢ** est iudicata *praecipere*.")
    assert not [v for v in seams.seam_violations(text) if v[1] == "LOWER-START"]


def test_superscript_modifier_letter_label_is_not_a_lowercase_start():
    # the same shape in the spacing-modifier block (U+02E2 'ˢ')
    text = "Tres sunt.\n\n1ˢ est *consiliari*.\n\n2ˢ est *iudicare*."
    assert not [v for v in seams.seam_violations(text) if v[1] == "LOWER-START"]


def test_emphasized_greek_letter_label_is_not_a_lowercase_start():
    # Franzelin's print italicizes the Greek label: "*β*) Consequenter" opens a list item
    text = "Thesis dicit.\n\n*β*) Consequenter probatur.\n\n*γ*) Tertium."
    assert not [v for v in seams.seam_violations(text) if v[1] == "LOWER-START"]


def test_lowercase_continuation_still_flagged():
    text = "Et ideo sequitur\n\nsed continuatio."
    assert any(v[1] == "LOWER-START" for v in seams.seam_violations(text))


def test_footnote_definition_block_is_not_prose():
    # A note-definition block is apparatus, not a paragraph of the argument:
    # its body may open with a lower-case lemma or a Greek term, and it must
    # not be reported as a lowercase start (Giles of Rome, Theoremata 11766).
    text = ("Dicitur quod esse participatum. [^5]\n"
            "\n"
            "[^5]:\ttí ἦν εἶναι. ARISTOTE, *Phys.* l. II, c. 4, n° 2.\n"
            "\n"
            "[^6]:\t*Met.* l. VII, c. 4.")
    assert not [v for v in seams.seam_violations(text) if v[1] == "LOWER-START"]
    from exscriptor.seams import paragraph_boundary_findings as f
    assert not [x for x in f(text) if x["kind"] == "LOWER-START"]
    # a real prose continuation is still caught
    assert any(v[1] == "LOWER-START" for v in seams.seam_violations("Et ideo sequitur\n\nsed continuatio."))


def test_etc_before_a_capital_closes_the_paragraph():
    from exscriptor.seams import paragraph_boundary_findings as f
    assert not f("Sic dicit, ergo etc.\n\nTertio sic. Aliud.")
    assert f("Sic dicit, ergo etc.\n\nquod aliud est.")  # continuation stays flagged


def test_terminal_before_a_spaced_closing_guillemet_closes_the_sentence():
    # house style prints "eversivas. »": the period, a space, then the guillemet
    from exscriptor.seams import seam_violations as v
    assert not [x for x in v("Ita dicit.\n\nSed Concilium eversivas. »") if x[1] == "TAIL-TERMINAL"]
    assert [x for x in v("Ita dicit.\n\nSed Concilium eversivas »") if x[1] == "TAIL-TERMINAL"]


def test_english_ordinal_label_is_not_a_lowercase_start():
    # Franzelin's English thesis lists: "1st *Testimony* adduced" and "*5th Testimony:*" open after a full sentence
    text = "Thesis dicit.\n\n1st *Testimony* adduced by Gonet.\n\n*5th Testimony:* « The Apostle sets forth.»"
    assert not [v for v in seams.seam_violations(text) if v[1] == "LOWER-START"]


def test_lowercase_word_without_a_leading_numeral_is_still_flagged():
    text = "Thesis dicit.\n\nst alone and continue the sentence."
    assert [v for v in seams.seam_violations(text) if v[1] == "LOWER-START"]


def test_cut_note_ending_in_comma_is_flagged():
    text = "Corpus docet.^[12. Cf. supra p. 460,]\n\nNext block starts here."
    assert any(v[1] == "NOTE-END" for v in seams.note_violations(text))


def test_complete_note_with_period_passes():
    text = "Corpus docet.^[12. Vide S. Th. 2. 2. q. 1. a. 1.]\n\nNext block."
    assert seams.note_violations(text) == []


def test_note_ending_in_greek_passes():
    text = "Dicit.^[3. recte vertitur δευτερωσις]\n\nNext."
    assert seams.note_violations(text) == []


def test_note_ending_in_hebrew_passes():
    text = "Dicit.^[4. אֱוִיל הַנָּבִיא]\n\nNext."
    assert seams.note_violations(text) == []


def test_note_with_nested_brackets_reads_to_the_close():
    text = "Elevat.^[5. Although [we are elevated] not otherwise.] Next."
    assert seams.note_violations(text) == []


def test_note_ending_inside_emphasis_passes():
    text = "Certus.^[6. Est assensus *simpliciter certus.*]\n\nNext."
    assert seams.note_violations(text) == []


def test_note_ending_in_pointed_hebrew_passes():
    text = "Dicit.^[4. אֱוִיל הַנָּבִיא מְשֻׁגָּע אִישׁ הָרוּחַ]\n\nNext."
    assert seams.note_violations(text) == []


def test_quotation_display_lines_are_not_lowercase_starts():
    # Merkelbach p. 97: the print sets the syllogism's premises as indented
    # lines each opening «, so the third premise begins lowercase mid-sentence.
    text = ("Quo posito sic efformant sibi conscientiam certam :\n\n"
            "« Quod, omnibus diligenter consideratis, non est prohibitum est licitum.\n\n"
            "« Atqui haec actio hic et nunc ponenda certo non est mihi prohibita :\n\n"
            "« certum enim est legem incertam non obligare ;\n\n"
            "« atqui, quamvis potius existimem hanc legem existere et nunc obligare, tamen id non existimo cum certitudine etiam late dicta.\n")
    assert seams.seam_violations(text) == []
    assert seams.paragraph_boundary_findings(text) == []


def test_a_quoted_word_is_still_a_lowercase_start():
    text = ("Haec quidem dicta sunt.\n\n"
            "\"novam\" rem attulit Origenes, ut aiunt.\n")
    k = [v[1] for v in seams.seam_violations(text)]
    assert "LOWER-START" in k


def test_closing_dash_keeps_sentence_terminal_but_not_an_unfinished_clause():
    for text, unfinished in [
        ('Sententia completa. —', False),
        ('Clausula nondum completa —', True),
        ('Exemplum sequitur e. g. —', True),
    ]:
        findings = seams.seam_violations(text)
        assert any(kind == 'TAIL-TERMINAL' for _, kind, _ in findings) is unfinished


def test_markdown_table_is_not_prose_at_section_end():
    text = 'Figura sequitur.\n\n| A | B |\n|---|---|\n| albus | niger |'
    assert seams.seam_violations(text) == []


def test_malformed_table_does_not_hide_incomplete_prose():
    text = 'Figura sequitur.\n\n| A | B |\nunfinished clause'
    assert seams.seam_violations(text)


def test_parent_transitional_lead_in_ending_with_comma_or_colon_passes():
    lead_comma = "Differt poena damnatorum a purgatorii poena. His praemissis,"
    lead_colon = "Sequuntur quaestiones:"
    # Without children a comma is an unfinished tail; a colon leads into the next section, child or not
    # (20 of 20 live colon tails read were such lead-ins).
    assert any(kind == "TAIL-TERMINAL" for _, kind, _ in seams.seam_violations(lead_comma))
    assert seams.seam_violations(lead_colon) == []
    # With children, transitional lead-ins ending in ',' or ':' pass, while a bare cut still fails.
    assert seams.seam_violations(lead_comma, has_children=True) == []
    assert seams.seam_violations(lead_colon, has_children=True) == []
    assert any(kind == "TAIL-TERMINAL" for _, kind, _ in seams.seam_violations("His praemissis", has_children=True))


def test_markdown_table_with_lowercase_cells_is_not_lowercase_prose():
    text = 'Figura sequitur.\n\n| a | b |\n|---|---|\n| c | d |\n\nConclusio sequitur.'
    assert seams.seam_violations(text) == []


def test_strict_boundary_screen_ignores_complete_table_only():
    table = '| a | b |\n|---|---|\n| c | d |'
    assert seams.paragraph_boundary_findings('Exemplum.\n\n' + table) == []
    assert seams.paragraph_boundary_findings('Exemplum.\n\n| a | b |\nunfinished')


def test_table_does_not_hide_cut_prose_before_it():
    table = '| A | B |\n|---|---|\n| x | y |'
    assert any(v[1] == 'PAIR-SEAM' for v in seams.seam_violations('The principal causes the\n\n' + table))
    assert seams.seam_violations('The figures are:\n\n' + table) == []


def test_reply_labels_and_italic_lemma_starts_are_not_seams():
    # scholastic print: `ad b) …` replies and `*lemma* est …` term glosses
    text = ("Responsio.\n\nad b) dist.: supponit instructionem.\n\n"
            "*providentia* est ratio ordinandorum; vide supra\n\n*gubernatio* est exsecutio ordinis.")
    assert not seams.seam_violations(text)


def test_bare_citation_start_is_not_a_lowercase_seam():
    text = "Responsio (*S. Theol.* 1 q. 19 a. 6 ad 1).\n\n1 q. 23 de praedestinatione haec fere habet: nihil."
    assert not seams.seam_violations(text)


def test_bold_subnumbered_scholium_label_is_not_a_lowercase_start():
    text = ("Antecedens constat.\n\n"
            "**241 a. Scholium 2.** Ex altera parte *Ahrens* opponit.\n\n"
            "**241 b. Scholium 3.** Nos interim pro certo habemus.")
    assert not [v for v in seams.seam_violations(text) if v[1] == "LOWER-START"]


def test_every_greek_apparatus_key_is_a_list_label():
    """The Leonine apparatus runs past ε (ζ, η, … and doubled αα): each note is its own line."""
    from exscriptor.seams import is_list_label
    for label in ("ζ) *tamen*", "η) Om. AC", "ω) x", "αα) y"):
        assert is_list_label(label), label


def test_a_block_ending_on_a_hanging_conjunction_is_a_seam_even_before_a_capital():
    # Bañez Ia q. 12 (1934 print): the reader broke at the column change.
    cut = ('Et ita in 3. p. q. 1. art. 1. ex bonitate Dei infert, quod\n\n'
           'Mysterium Incarnationis non est dissonum naturae, nec repugnat ei.')
    assert [v[1] for v in seams.seam_violations(cut)] == ['PAIR-SEAM']
    printed = ('Pro decisione huius difficultatis sit\n\n**PRIMA CONCLUSIO.**\n\n'
               'Deus est.')
    assert seams.seam_violations(printed) == []


def test_italic_run_in_summary_is_not_a_lowercase_seam():
    # Molina's margin summaries become italic run-in openers: `*impugnatur*.— Opinio …`
    text = ("Prima sententia dicit.\n\n"
            "*impugnatur*.— Opinio haec satis impugnata est disputationibus.\n\n"
            "*etiam materialiter*.— Credo iam nobiscum consentiet Deum.")
    assert not [v for v in seams.seam_violations(text) if v[1] == "LOWER-START"]


def test_short_attribution_under_a_bold_name_is_not_a_lowercase_seam():
    # the dedication signature: **LUDOVICUS MOLINA** then `e Societate Iesu.`
    text = ("**LUDOVICUS MOLINA**\n\ne Societate Iesu.\n\n"
            "Si nullae rationes aliae suppeterent cur hoc tibi opus nuncuparem.")
    assert not [v for v in seams.seam_violations(text) if v[1] == "LOWER-START"]


def test_lowercase_continuation_after_a_long_block_is_still_flagged():
    # the attribution exemption needs a bold name just before and a short block
    text = ("Thesis dicit quod multa.\n\nsed ideo non est verum quod dicitur hic longe.")
    assert [v[1] for v in seams.seam_violations(text)] == ["LOWER-START"]


def test_an_english_premise_opening_with_a_curly_quote_is_not_a_seam():
    """The translation of a «-opened premise opens with “: the same printed boundary."""
    text = "“Whatever is commanded, is lawful:\n\n“but this is forbidden;\n\n“therefore it is not lawful.”"
    assert not [v for v in seams.seam_violations(text) if v[1] in ("LOWER-START", "NONTERMINAL-END")]


def test_a_margin_label_or_a_citation_ends_a_note_but_a_comma_does_not():
    """Torquemada sets the print's margin labels as notes (2,147 waivers); citation notes end
    on their number. Both are complete; a note cut on a comma is not."""
    assert seams.note_violations("Prologus incipit.^[Divisio summae] Et sequitur textus.") == []
    assert seams.note_violations("Ut dicitur.^[*S. Thom.* I q. 2, art. 2] Et sequitur.") == []
    assert seams.note_violations("Ut dicitur.^[Cf. Pa VII, 100b] Et sequitur.") == []
    cut = "Ut dicitur.^[Hoc autem esse tribuendum gratiae, negavit Faustus,] Et sequitur."
    assert [v[1] for v in seams.note_violations(cut)] == ["NOTE-END"]


def test_et_cetera_ends_a_quotation_without_a_full_stop():
    """The edition prints 'etc.' and expand writes 'et cetera' (its unambiguous
    expansion); a block ending there is mid-quotation, not mid-sentence, exactly as
    with 'etc.' — else every expanded quotation raised a TAIL-TERMINAL finding."""
    v = seams.seam_violations
    assert not [x for x in v("Sacrificium Deo spiritus, et cetera") if x[1] == "TAIL-TERMINAL"]
    assert not [x for x in v("*Sacrificium Deo spiritus, et caetera*") if x[1] == "TAIL-TERMINAL"]
    assert [x for x in v("Sacrificium Deo spiritus, et cetera dicit") if x[1] == "TAIL-TERMINAL"]


def test_a_citation_link_closing_a_note_is_not_a_seam():
    # scripture links are `<display|target>` inside the text; the target is
    # apparatus, so the block still ends where the note ends (Bernard, live
    # text, scripture-links batch 2026-12-10)
    linked = ("*Non quod sufficientes simus cogitare aliquid a nobis, sed sufficientia "
              "nostra ex Deo est*.^[[II Cor. III, 5.]|epistula-ii-ad-corinthios:3:5]]")
    assert [v for v in seams.seam_violations(linked) if v[1] == "TAIL-TERMINAL"] == []
    assert seams.note_violations(linked) == []


def test_a_bracketed_citation_link_reads_as_its_display():
    # a printed bracket joins the link: [[[Rom. 4]|epistula-ad-romanos:caput.4]]
    linked = "Patet ex eo quod dicit Apostolus.^[[[Rom. 4]|epistula-ad-romanos:caput.4]]"
    assert seams.note_violations(linked) == []


def test_a_reference_number_milestone_is_not_a_lowercase_start():
    text = "{{89b23}}Quaestiones sunt aequales numero. {{89b24}}Scimus.\n\n{{89b33}}Hoc autem si est, dico."
    assert seams.seam_violations(text, language="la") == []
    assert seams.seam_violations("{{89b23}}quaestiones sunt.", language="la")  # a real lower-case start still is one


def _kinds(text):
    return {k for _, k, _ in seams.seam_violations(text)}


def test_a_letter_and_period_label_is_a_list_item():
    assert not _kinds("Sequuntur duo.\n\nδ. die Verurteilung der Lehre ist zu nennen.")
    assert not _kinds("Two follow.\n\n2°) consisting in a mean with respect to us.")
    assert not _kinds("Two follow.\n\nc. A principal agent acts of necessity here.")
    assert _kinds("Sicut patet ex dictis, et\n\nc. 4 idem docet apertius.")


def test_verse_lines_are_not_cut_paragraphs():
    verse = ("A river runs to meet the sea,\n\nand none may turn it from its way,\n\n"
             "so runs the hour that carries me\n\ntoward the closing of the day.")
    assert not _kinds(verse)


def test_prose_may_run_on_after_a_set_off_quotation():
    assert not _kinds("As the psalm has it in the place cited above:\n\n"
                      "> Blessed is the man who has not walked in that way.\n\n"
                      "and so the Prophet teaches us to keep our distance from it.")
    assert not _kinds("He wrote of the rule in these words, saying that\n\n"
                      "> Whoever would enter here must first be silent and listen.")


def test_a_note_definition_is_not_the_next_paragraph():
    assert not _kinds("The council met in that year.[^p9-1]\n\n[^p9-1]: cf. the acts, t. x. p. 690.")


def test_a_lead_in_to_a_labelled_conclusion_is_the_prints():
    assert not _kinds("**Second conclusion.** This is of faith, and\n\n**Proof first.** By many texts of Scripture.")


def test_a_reference_line_or_a_title_is_not_a_cut_tail():
    for text in ("(*On the Soul, q. 2*)", "**QUESTION XVII.**\n\nDe Falsitate", "All is said.\n\n†",
                 "INDEX . . . . . . 167", "COMMENTARY", "As was shown above in chapter LV",
                 'As the Apostle says: "We preach not ourselves." [2 Cor. 4:5]',
                 "Text.\n\n[^1]:\tSo the manuscript reads against the editions",
                 "All is read and approved.\n\nBrother James of Ware", "This is answered below. Whence let it be",
                 'As he says: "greater than every mind"^[De Trin. l. 2.]'):
        assert "TAIL-TERMINAL" not in _kinds(text), text
    assert "TAIL-TERMINAL" in _kinds("These help the dead, though they avail as much as the^[Sap. 11.]")
    assert "TAIL-TERMINAL" in _kinds("The whole of it is apt to be increased by that from which")


def test_an_apparatus_line_without_a_full_stop_is_a_complete_note():
    for note in ("Apparatus: 7 ipsius P, om. M", "Prudentius, *Psychomachia*", "in the preceding number"):
        assert seams.note_violations(f"Text.^[{note}] And more text.") == [], note
    # the sentence's own comma, after a citation's number
    assert seams.note_violations("He says so^[Greg. l. 4 epist. 31,] and again elsewhere.") == []


def test_a_note_left_open_is_cut():
    for text in ("Text.^[An inference is drawn from the articles of faith, and not yet by conse-] More.",
                 "Text.^[He died as abbot in the German city of] More.",
                 "Text.^[24 catholicum] caro factum BCX.] More.",
                 "Text.^[" + "The doctor seems to admit that the heavens could remain, and so on " * 2
                 + "by way of generation], after Augustine."):
        assert [k for _, k, _ in seams.note_violations(text)] == ["NOTE-END"], text


def test_a_word_cut_after_an_italic_line_is_still_a_seam():
    assert _kinds("*Such a conclusion may by the eccle-*\n\n*siastical voice be defined*, or at least be held.")
