from exscriptor import citations as C
from exscriptor import scripture


def found(text):
    return [(c.display, c.target) for c in C.find(text)]


def test_a_citation_of_the_summa_links_to_its_article_in_the_forms_the_prints_use():
    article = "summa-theologiae:pars.I/quaestio.19/articulus.4"
    for text, display in (
        ("ut docet Sanctus Thomas 1. p. quaest. 19. art. 4. ad 4.", "1. p. quaest. 19. art. 4"),
        ("ut patet prima parte, quaestione 19, articulo 4", "prima parte, quaestione 19, articulo 4"),
        ("as St. Thomas teaches in Summa theologiae I, q. 19, a. 4, ad 2", "Summa theologiae I, q. 19, a. 4"),
        ("ex D. Thom., I, q. 19, a. 4", "I, q. 19, a. 4"),
        ("as in the First Part (Q. 19, A. 4)", "First Part (Q. 19, A. 4"),
    ):
        assert found(text) == [(display, article)], text
    assert found("*S. Thom.*, S. theol. 1, 2, q. 27, a. 1 ad 3") == [
        ("S. theol. 1, 2, q. 27, a. 1", "summa-theologiae-prima-secundae:pars.i-ii/quaestio.27/articulus.1")]
    assert [t for _, t in found("ut exponit idem Angelicus Doctor 2. 2. quaest. 171. art. 2. et S. Doctor 1. p. q. 3. a. 1")] == [
        "summa-theologiae-secunda-secundae:pars.ii-ii/quaestio.171/articulus.2",
        "summa-theologiae:pars.I/quaestio.3/articulus.1"]
    assert found("Hanc tangit 2. 2. q. 23. art. 1. et 3. p. q. 1. a. 2") == [
        ("2. 2. q. 23. art. 1", "summa-theologiae-secunda-secundae:pars.ii-ii/quaestio.23/articulus.1"),
        ("3. p. q. 1. a. 2", "summa-theologiae-tertia-pars:pars.iii/quaestio.1/articulus.2")]
    # a question without its article, and an article the outline does not hold
    assert found("ut supra^[Part. I, qu. LXXV, art. 2; qu. LXXVI, ar. 1.] dictum est") == [
        ("Part. I, qu. LXXV, art. 2", "summa-theologiae:pars.I/quaestio.75/articulus.2"),
        ("qu. LXXVI, ar. 1", "summa-theologiae:pars.I/quaestio.76/articulus.1")]
    assert found("de quo 1. p. q. 19.") == [("1. p. q. 19", "summa-theologiae:pars.I/quaestio.19")]
    assert found("ut 1. p. q. 19. art. 99. dicitur") == []


def test_the_rest_of_one_citation_keeps_its_part():
    assert [t for _, t in found("S. Th. I-II, q. 6, a. 7; q. 73, a. 6; III, q. 19, a. 1, ad 3; et q. 2. de Verit. a. 1")] == [
        "summa-theologiae-prima-secundae:pars.i-ii/quaestio.6/articulus.7",
        "summa-theologiae-prima-secundae:pars.i-ii/quaestio.73/articulus.6",
        "summa-theologiae-tertia-pars:pars.iii/quaestio.19/articulus.1"]


def test_another_authors_reference_is_not_a_link_to_the_text_he_comments_on():
    for text in (
        "Ita Caietanus 1. p. q. 14. a. 13. et 1. 2. q. 10. a. 2.",  # his commentary, on both articles
        "D. Thomae, Valentia disp. 1. quaest. 1. Caspens. tract. 15. sect. 1. Morand. tract. unico in 2. 2. quaest. 1. Scotus 3.",
        "Mag. Bañez in 1. p. q. 76. art. 4. dub. 2.",
        "cf. Phil. nat. 1. p. q. 3. art. 2.",  # another work's first part
        "S. Bonaventura in 1. dist. 40. q. 1. art. 2. ait",  # the Sentences
        "S. Thomas in 4. dist. 1. q. 3. a. 2.",
        "Eadem docet in 1. dist. 17. p. 1. quaest. 2. ad 3.",  # the distinction's first part
        "ut S. Doctor in 4. dist. 3. p. 1. quaest. 2.",  # Bonaventure, in a Franciscan's book
        "S. Thomas, maxime in 2. distinctione 1. quaestione 1.",
        "Quodlibet I, q. 3, a. 2, and Scotus on I, q. 3, a. 2",
        "in prima parte qui dicit",  # « qui » is no question
        "Commentator 3. de Anima comm. 5",  # Averroes
        "D. Thomas 3. de Anima lect. 7",  # his lectures on it
        "Hilarius lib. 9. de Trinit. cap. 3",  # Hilary's De Trinitate, not Augustine's
        "ut dicitur 9. de Trinit. cap. 3",  # nobody named: the title is shared
        "Ferrar. 3. contra Gent. c. 51",
        "Thus, as Cajetan aptly notes in Posterior Analytics I, chapter 12, the science",  # named last in the clause
        "ut Rubio^[85. 1. de Generat. et Corrupt., tract. de Rarefactione.] docet",  # the note hangs from its anchor
        "ut inquit Bannez explicans, 1 de Generat., cap. 5, quaest. 3",  # Aristotle's text has no questions
        "Averroes, in the book *de Sensu*^[*III de Anima*, comment. XV.]",
        "Anselm. in Proslog. 1, c. 20, ubi",  # not chapter 1
        "Haec quaestio tractari solet a philosophis in I Phys., ubi generatim disputant",  # the schools' commentaries
        "Marsilio, In I, q. 7, a. 7; et aliis philosophis, In II de Anima, cum quibus ibi agendum est",
        "The expositors of Aristotle more frequently hold this, on *Physics* I, in the place cited",
        "Ita sentiunt multi expositores Arist., in I Phys., text. 16, ubi",
        "So think many expositors of Aristotle, on *Physics* I, text 16, where",
        "afferunt expositores, tam in hunc locum quam in illum, et super I lib. Poster., c. 2, et",
        "Vicomercatus, in fine VIII Phys., et ibidem Toletus",
        "as Walter Burley seems to hold, *Ethics* II, c. 1; and some Thomists",
        "Buridan., q. 12, qui hanc sententiam insinuat in q. ult. eiusdem lib. VI Ethicorum.",
        "et est receptissima sententia inter recentiores, cum III Phys., tum V et IX",
        "Ita sentiunt Caiet. et multi Thomistae, 1 p., q. 16, art. 2; et Ferrar.",  # the Thomists are not Thomas
        "So think Cajetan and many Thomists, I p., q. 16, a. 2;",
        "contra 2 conclus.; Conradus expresse ac late, I-II, q. 79, a. 2, et Soto",  # Koellin on the Prima Secundae
        "Conrad, however, I-II, q. 1, a. 1, says that the end",
        "VI. Physical motion is sometimes",  # a heading's numeral and an English word
        "Aug. Lib. 1. de anima, et eius origine c. 1",  # Augustine's De anima et eius origine
        "for the Philosopher On the Soul 2[3].11 gives",  # the translator corrects the numeral: which book is not settled
    ):
        assert found(text) == [], text


def test_a_work_cited_by_title_links_to_its_book_and_chapter():
    # a run of references hangs from one name, a Scripture citation among them
    text = "Augustinus in Psal. 32, lib. 13. de Trinit. cap. 8. et 19. de Civit. Dei cap. 13, et 10. Confess. c. 6"
    assert [(c.display, c.target) for c in scripture.find_links(text, scripture.index())] == [
        ("in Psal. 32", "psalmi:caput.32"), ("lib. 13. de Trinit. cap. 8", "de-trinitate:liber.13"),
        ("19. de Civit. Dei cap. 13", "de-civitate-dei:liber.19/caput.13"),
        ("10. Confess. c. 6", "confessiones:liber.10/caput.6")]
    assert found("City of God 19.13, and, as Augustine says in On the Trinity 9.11, the mind") == [
        ("City of God 19.13", "de-civitate-dei:liber.19/caput.13"), ("On the Trinity 9.11", "de-trinitate:liber.9")]
    assert found("3. contra Gent. cap. 25; Contra Gentiles III, 25; C. G. I, c. 3") == [
        ("3. contra Gent. cap. 25", "summa-contra-gentiles-liber-tertius:liber.3/capitulum.25"),
        ("Contra Gentiles III, 25", "summa-contra-gentiles-liber-tertius:liber.3/capitulum.25"),
        ("C. G. I, c. 3", "summa-contra-gentiles-liber-primus:liber.1/capitulum.3")]
    assert found("sicut dicit Dionysius, primo capitulo de divinis nominibus, et Anselmus Monolog. cap. 33") == [
        ("primo capitulo de divinis nominibus", "divine-names:caput.1"), ("Monolog. cap. 33", "monologion:caput.33")]


def test_a_text_whose_chapters_are_not_the_outlines_links_to_the_book_alone():
    # William de la Mare and his translator: one chapter numbering each, the same book
    done = scripture.link_section({"la": "ut dicit Augustinus XIII de Trinitate, capitulo 16, omnes",
                                   "en": "as Augustine says, On the Trinity 13.2, all"}, scripture.index())
    assert done["la"][0] == "ut dicit Augustinus [[XIII de Trinitate, capitulo 16|de-trinitate:liber.13]], omnes"
    assert done["en"][0] == "as Augustine says, [[On the Trinity 13.2|de-trinitate:liber.13]], all"


def test_a_note_hangs_from_the_word_it_is_anchored_to():
    assert found("dicit enim Dionysius^[De Div. Nom., cap. IV. - S. Th. lect. 9.] quod") == [
        ("De Div. Nom., cap. IV", "divine-names:caput.4")]
    assert found("sicut supra^[Ia IIae, qu. LV, art. 3, arg. Sed contra.] dictum est") == [
        ("Ia IIae, qu. LV, art. 3", "summa-theologiae-prima-secundae:pars.i-ii/quaestio.55/articulus.3")]
    assert found("Anselm says in Monologion 54 and Proslog. c. 2") == [
        ("Monologion 54", "monologion:caput.54"), ("Proslog. c. 2", "proslogion:caput.2")]


def test_aristotle_links_to_the_book_alone():
    # the old prints' chapters and text numbers are not the outline's chapters
    assert found("ut dicitur in III de Anima, text. 20, et Arist. 8. Physic. cap. 4, et tertio de Caelo") == [
        ("III de Anima", "aristotle-de-anima:liber.iii"), ("8. Physic. cap. 4", "aristotelis-physica:liber.8"),
        ("tertio de Caelo", "aristotelis-de-caelo:liber.3")]


def test_the_builders_link_a_citation_every_language_prints():
    done = scripture.link_section({
        "la": "Ut docet S. Thomas 1. p. q. 19. art. 4, et Rom. 5, 12; vide 1. 2. q. 6. a. 1.",
        "en": "As St. Thomas teaches in I, q. 19, a. 4, and Rom. 5:12."}, scripture.index())
    assert done["la"][0] == ("Ut docet S. Thomas [[1. p. q. 19. art. 4|summa-theologiae:pars.I/quaestio.19/articulus.4]], "
                             "et [[Rom. 5, 12|epistula-ad-romanos:5:12]]; vide 1. 2. q. 6. a. 1.")
    assert done["en"][0] == ("As St. Thomas teaches in [[I, q. 19, a. 4|summa-theologiae:pars.I/quaestio.19/articulus.4]], "
                             "and [[Rom. 5:12|epistula-ad-romanos:5:12]].")
    # linked once, a text gains nothing more
    assert scripture.pending({"la": done["la"][0], "en": done["en"][0]}) == {}


def test_every_work_of_the_table_is_in_the_packaged_index():
    assert set(C.slugs()) <= set(C.index())
    assert C._numbers("pars.i-ii/quaestio.3/articulus.2") == (3, 2) and C._numbers("liber.iii/caput.4") == (3, 4)
    assert C._numbers("pars.I/prologus.1") is None


def test_a_question_disputed_in_an_article_is_that_article():
    assert [t for _, t in found("as St. Thomas holds; and it is also commonly disputed in 3. p. q. 19. art. 4. and elsewhere")] == [
        "summa-theologiae-tertia-pars:pars.iii/quaestio.19/articulus.4"]


def test_a_note_number_before_a_title_is_not_its_book():
    # an apparatus: « 25 *recte posse* trp. LMRTV.  1 *Confessiones*, I, c. 12, n. 19 (PL 32, 669) »
    assert found("1 *Confessiones*, I, c. 12, n. 19 (PL 32, 669)") == [
        ("*Confessiones*, I, c. 12", "confessiones:liber.1/caput.12")]
    assert found("3 August., 2 *De Trinitate*, XV, c. 1 (PL 42, 1057)") == [("*De Trinitate*, XV, c. 1", "de-trinitate:liber.15")]
    assert found("ut Aristoteles docet 3 *de Anima*, text. 18") == [("3 *de Anima*", "aristotle-de-anima:liber.iii")]


def test_thomas_named_after_his_commentators_is_still_his_text():
    assert [t for _, t in found("quae ibi notat Caietan.; item ex eodem D. Thoma, I part., quaest. 93, art. 1, ad ult.")] == [
        "summa-theologiae:pars.I/quaestio.93/articulus.1"]
    assert [t for _, t in found("ut Thomistae docent cum D. Thoma, I, q. 3, a. 4, dicente")] == [
        "summa-theologiae:pars.I/quaestio.3/articulus.4"]


def test_aristotle_named_after_the_schools_is_still_his_text():
    assert found("ut philosophis placet cum Aristotele, II Phys., c. 3, dicente") == [("II Phys., c. 3", "aristotelis-physica:liber.2")]


def test_a_title_set_alone_in_italics_is_linked_with_its_asterisks():
    assert found("as Aristotle taught in *Physics* V, c. 4, that") == [("*Physics* V, c. 4", "aristotelis-physica:liber.5")]
    assert found("St. Thomas, *Summa theologiae* I, q. 14, a. 4, says") == [
        ("*Summa theologiae* I, q. 14, a. 4", "summa-theologiae:pars.I/quaestio.14/articulus.4")]
    assert found("Anselm, *Monologion* c. 57, holds") == [("*Monologion* c. 57", "monologion:caput.57")]
    assert found("Aristotle, *Physics II, c. 3*, says") == [("Physics II, c. 3", "aristotelis-physica:liber.2")]  # one run
    assert not found("For Toletus, *Physics* VIII, q. 3, concl. 2, thinks")  # his questions on the Physics
    # the forms a translation writes where the Latin has « a. 1 et 2 », « I p. », « II cont. Gent. »
    assert found("the doctrine of St. Thomas, I-II, q. 52, aa. 1 and 2, and") == [
        ("I-II, q. 52, aa. 1", "summa-theologiae-prima-secundae:pars.i-ii/quaestio.52/articulus.1")]
    assert found("the opinion of St. Thomas, Part I, q. 13, a. 7, and *Contra Gentiles* II, c. 12; and") == [
        ("Part I, q. 13, a. 7", "summa-theologiae:pars.I/quaestio.13/articulus.7"),
        ("*Contra Gentiles* II, c. 12", "summa-contra-gentiles-liber-secundus:liber.2/capitulum.12")]
    assert [t for _, t in found("D. Thomae, I p., q. 13, art. 7, et II cont. Gent., cap. 12; et idem")] == [
        "summa-theologiae:pars.I/quaestio.13/articulus.7", "summa-contra-gentiles-liber-secundus:liber.2/capitulum.12"]
    assert not found("Scotus, Part I, q. 2, holds")
    # so a translation that italicizes the title no longer leaves the Latin plain
    done = scripture.link_section({"la": "dixit Aristoteles, V Phys., c. 4, ad unitatem motus",
                                   "en": "Aristotle said, *Physics* V, c. 4, that for the unity of motion"}, scripture.index())
    assert [len(added) for _, added, _ in done.values()] == [1, 1]


def test_a_link_after_a_note_that_opens_on_a_bracket_keeps_the_display():
    text = "proprietas entis]^[[haec autem... entis], 1605 *add*.] et D. Thom., I, q. 11, a. 2 ad 4, sentit"
    linked, added, _ = scripture.link_section({"la": text}, scripture.index())["la"]
    assert [c.target for c in added] == ["summa-theologiae:pars.I/quaestio.11/articulus.2"]
    assert scripture.plain(linked) == text
    assert scripture._linked_targets(linked) == ["summa-theologiae:pars.I/quaestio.11/articulus.2"]
    assert not scripture.pending({"la": linked})  # the gate sees it linked, and asks for nothing


def test_the_last_of_several_numbers_before_a_title_is_not_its_book():
    assert found("S. Augustini tum locis aliis, tum l. VIII. c. 3. n. 4. 5. de Trin. Postquam") == []
    assert found("ut Augustinus 5. de Trin. c. 2 docet")[0][1] == "de-trinitate:liber.5"


def test_two_bare_numerals_before_a_named_chapter_are_not_book_and_chapter():
    """« Contra Gent. 1. 3. c. 140 » is book 3, chapter 140, with « l. » read as « 1. »: it was linked to
    book 1, chapter 3 (Meyer, wave 3 of the citation links, 2026-12-13)."""
    assert C.find("S. Thom., Contra Gent. 1. 3. c. 140.") == []
    assert C.find("S. Thom., Contra Gentes 1. 1, c. 68.") == []
    assert [c.target.split(":")[1] for c in C.find("S. Thom., Contra Gent. 3. 140. Item c. 141 dicit")] == ["liber.3/capitulum.140"]
    assert [c.target.split(":")[1] for c in C.find("S. Thom., Contra Gent. l. 3. c. 140.")] == ["liber.3/capitulum.140"]


def test_a_citation_hangs_from_the_same_word_before_and_after_its_neighbour_is_linked():
    """Supplementum, q. 70: the note's « Part. I, qu. XCIII » hangs from « Philosophus » and stays plain. With
    « I de Anima » linked, it hung from the link's target and the gate asked for a link the linker never makes."""
    plain = "Unde dicit Philosophus, in I *de Anima*^[Cf. Part. I, qu. XCIII, art. 7, ad 2, 3.], quod, *hoc corrupto*"
    linked = plain.replace("I *de Anima*", "[[I *de Anima*|aristotle-de-anima:liber.i]]")
    assert [c.target for c in scripture.find_links(plain, scripture.index())] == ["aristotle-de-anima:liber.i"]
    assert scripture.find_links(linked, scripture.index()) == []
    # and the rest of a citation whose first part is linked is still found, where it stands in the text
    chain = "S. Thomas [[1. 2. q. 73. a. 9|summa-theologiae-prima-secundae:pars.i-ii/quaestio.73/articulus.9]]. et 2. 2. q. 61. a. 2. ad 3."
    (found,) = scripture.find_links(chain, scripture.index())
    assert (chain[found.start:found.end], found.target) == ("2. 2. q. 61. a. 2", "summa-theologiae-secunda-secundae:pars.ii-ii/quaestio.61/articulus.2")


def test_an_abbreviated_article_is_not_article_one():
    """Cano: « (in I part. quaest. 1, arti. 8, ad secundum) » was linked to article 1, the « i » of « arti. »."""
    (found,) = C.find("Et quidem Divus Thomas (in I part. quaest. 1, arti. 8, ad secundum), restricte", C.index())
    assert (found.display, found.target) == ("I part. quaest. 1, arti. 8", "summa-theologiae:pars.I/quaestio.1/articulus.8")


def test_a_book_before_the_title_and_a_chapter_after_it_is_not_that_book():
    """Berthold of Moosburg: « Augustinus VIII *De civitate Dei* 7 cap. » is book VIII, chapter 7, and was linked
    to book 7."""
    assert C.find("secundum quod recitat Augustinus VIII *De civitate Dei* 7 cap., qui vult", C.index()) == []
    assert [c.target for c in C.find("ut dicit Augustinus *De civitate Dei* 7, qui vult", C.index())] == ["de-civitate-dei:liber.7"]


def test_a_distinction_with_a_capital_is_still_the_sentences():
    """Wave 6, Cornoldi: « L. III. Dist. III. qu. 1, art. 1, quaestiuncula 2ª » was linked to the Tertia Pars."""
    text = ("liberaretur (In III. P. quaest. 27, art. 2).» Sed de argumentis hactenus.\n\n**37.** Ut autem pateat germana "
            "Aquinatis sententia, expedit ea quae habentur L. III. Dist. III. qu. 1, art. 1, quaestiuncula 2ª exhibere")
    assert [c.display for c in C.find(text, C.index())] == ["III. P. quaest. 27, art. 2"]


def test_the_eudemian_ethics_in_the_prints_spellings_is_no_nicomachean_link():
    # Suárez writes « lib. 7 Ethic. ad Eudonum »: not the Nicomachean Ethics
    assert found("licet aliter in hoc sentiat lib. 7 Ethic. ad Eudonum, cap. 18.") == []
    assert found("Aristoteles 7 Ethic. ad Eudomum c. 2") == []


def test_the_short_titles_the_prints_use_link():
    # the Summa's « XIV *de Civ. Dei* », Franzelin's « Civ. Dei l. XII. c. 18 » and « contr. gent. l. III. c. 163 »
    assert found("Augustinus dicit, XIV *de Civ. Dei*, quod") == [("XIV *de Civ. Dei*", "de-civitate-dei:liber.14")]
    assert found("Aug. Civ. Dei l. XII. c. 18. Cf.") == [("Civ. Dei l. XII. c. 18", "de-civitate-dei:liber.12/caput.18")]
    assert found("S. Th. contr. gent. l. III. c. 163") == [
        ("contr. gent. l. III. c. 163", "summa-contra-gentiles-liber-tertius:liber.3/capitulum.163")]


def test_no_citation_runs_into_the_next_paragraph():
    # Cajetan: « librorum *Ethicorum*.⏎⏎III. In responsione »: the III opens the next paragraph
    assert found("ut patet in processu librorum *Ethicorum*.\n\nIII. In responsione ad primum") == []
    assert found("ut patet in processu librorum *Ethicorum* III. In responsione") == [
        ("*Ethicorum* III", "aristotle-nicomachean-ethics:book.3")]


def test_a_margin_note_between_the_author_and_the_citation_does_not_take_it():
    # « D. Thomas^[D.Thom.] 4 contra Gentes cap. 11 »: the note stands beside the sentence, not in it
    link = ("4 contra Gentes cap. 11", "summa-contra-gentiles-liber-quartus:liber.4/capitulum.11")
    assert found("D. Thomas^[D.Thom.] 4 contra Gentes cap. 11") == [link]
    assert found("ut ait D. Thomas^[*Vide* [infra].] 4 contra Gentes cap. 11") == [link]
    # the note that holds the citation still governs it, and another author's name stays another's
    assert found("ut Rubio^[85. 1. de Generat., tract. 2] docet") == []
    assert found("Scotus^[lib. 1] 3 contra Gent. c. 2") == []


def test_john_of_st_thomas_is_not_thomas():
    # live: « John of St. Thomas, III, q. 13, d. 15 » linked to the Summa, though it is John's own Cursus
    for text in ("ut docet Ioan. a S. Thoma 1. p. q. 19. a. 4.", "ut Ioannes a Sancto Thoma I, q. 19, a. 4",
                 "John of St. Thomas, I, q. 19, a. 4"):
        assert found(text) == [], text


def test_the_contra_gentiles_abbreviated_con_gen():
    for text, display in (("Ita S. Thomas 1. con. Gen. c. 67.", "1. con. Gen. c. 67"),
                          ("lib. 4. con. Gen. cap. 7", "lib. 4. con. Gen. cap. 7")):
        assert [d for d, _ in found(text)] == [display], text


def test_the_aristotle_books_the_prints_cite_by_book_link_to_the_book():
    for text, target in (("ut in 1. Meteor. c. 3.", "aristotelis-meteorologica:liber.1"),
                         ("Arist. 2. Priorum, c. 5", "aristotelis-analytica-priora:liber.2"),
                         ("in 6 Topicorum", "aristotelis-topica:liber.6"),
                         ("Arist. 2. Rhetoricorum, cap. 4", "aristotelis-rhetorica:liber.2"),
                         ("ut dicitur in V *Metaphys.*", "aristotelis-metaphysica:liber.5"),
                         ("as the Philosopher states (Metaph. v, text. 21)", "aristotelis-metaphysica:liber.5"),
                         ("as stated in *Ethic.* ii, 6", "aristotle-nicomachean-ethics:book.2"),
                         ("Augustine says (De Trin. x, 12)", "de-trinitate:liber.10"),
                         ("Dionysius says (Div. Nom. iv)", "divine-names:caput.4"),
                         ("Philosophus, duodecimo Metaphysicae", "aristotelis-metaphysica:liber.12"),
                         ("ut Philosophus dicit, in III *Polit.*^[Cap. 1, n. 9.", "aristotelis-politica:liber.3"),
                         ("Aristoteles lib. III polit. c. 5", "aristotelis-politica:liber.3"),
                         ("the Philosopher says (Polit. i, 3)", "aristotelis-politica:liber.1"),
                         ("Aristotle, *Politics* III, 9, 1280b40", "aristotelis-politica:liber.3"),
                         ("lib. 2. de partibus animalium", "aristotelis-de-partibus-animalium:liber.2"),
                         ("1. de Generat. animal.", "aristotelis-de-generatione-animalium:liber.1")):
        assert [t for _, t in found(text)] == [target], text
    assert found("Cicero in 1. Topicorum") == []
    assert found("Tullius in 2. Rhetoricae") == []
    assert found("ut dicitur in XI Metaphys.") == []  # Lambda before book K was known
    assert found("Cf. Aristot. *Metaphys.* lib. VI, cap. XII, n. 5. - S. Th. lib. VII, lect. XII.") == []  # Didot's count
    assert found("Cf. *Metaphys.*, lib. VI, cap. X. – S. Th. lib. VII, lect. IX") == []
    assert found("Cf. IV Metaph., xxix, 1, 2; S. Th. V, lect. 22.") == []
    assert found("*Metaphys.*, lib. VI, cap. XIV, XV. – S. Th. lib. VII, lect. XIV") == []
    assert found("sit inesse^[Metaph. IV, VII; (s. Th. V. l. IX).]") == []
    assert found("est unum^[III Metaph., text. 5; S. Th. IV, l. 2.]") == []
    assert found("proaeresim^[Vide *Metaphys.* lib. VIII, cap. V.]") == []
    assert found("*Arist.*, *Metaph.* l. 4, c. 12, 1019, a, 15.") == []
    assert len(found("ut patet in V *Metaphys.*^[S. Th. lect. II. - Did. lib. IV, cap. II.]")) == 1
    assert found("Hilary says (De Trin. x)") == []
    assert found("as Tully says (De Invent. Rhet. ii)") == []
    assert found("the Philosopher says (Rhet. ii, 4)") == [("Rhet. ii, 4", "aristotelis-rhetorica:liber.2")]
    assert found("ut Philosophus in Metaph. v. g. de ente") == []
    assert found("late disserui in disputatione 8 Metaphysicae, sect. 7") == []
    assert found("Avicenna, 6 Metaph., c. 2") == []
    assert found("Cicero, lib. 2. Rhetoric., cap. 53") == []
    assert found("Caiet. 1. Meteor.") == []
    assert found("Et Philosophus dicit, in VII *Polit.*^[Cf. lib. V, cap. II, n. 12.") == []  # the editor corrects the number
    assert found("the Philosopher says (Polit. vii, 5)^[Leonine edition: Cf. lib. V, cap. II") == []
    assert found("Hooker on the *Communicatio idiomatum*, Ecc. Pol., Bk v. liii. 3") == []
    assert found("Vide Politic., cap. XXVI") == []  # Plato's


def test_the_index_reads_each_work_once_and_never_whole(monkeypatch):
    from exscriptor import snapshot
    asked = []
    outline = {"canonical_key": "summa", "sections": [{"id": 1, "canonical_locus": "pars.I", "children": []}]}
    monkeypatch.setattr(C, "slugs", lambda: ["w"])
    monkeypatch.setattr(snapshot, "get", lambda api, path: asked.append(path) or outline)
    assert C.build("https://x") == {"w": {"key": "summa", "loci": ["pars.I"]}}
    assert asked == ["/api/works/w/outline"]


def test_a_proposition_of_the_liber_de_causis_is_renumbered_from_the_schools_thirty_two():
    def at(n):
        return f"liber-de-causis:propositio.{n}"

    for text, expected in (
        ("ut dicitur in lib. de causis, propositione prima; ergo", [("lib. de causis, propositione prima", at(1))]),
        ("sicut dicitur in libro de Causis (Prop. I. – S. Th. lect. I.) quod", [("Prop. I", at(1))]),
        ("(De Causis, propos. VIII. – S. Th. lect. VIII.)", [("De Causis, propos. VIII", at(7))]),
        ("Lib. de Causis, propos. 15: Omnis sciens", [("Lib. de Causis, propos. 15", at(14))]),
        ("per primam propositionem libri de Causis, ideo", [("primam propositionem libri de Causis", at(1))]),
        ("habetur in 9 propositione De causis.", [("9 propositione De causis", at(8))]),
        ("in the first proposition of the book of Causes, the primary", [("first proposition of the book of Causes", at(1))]),
        ("auctor De causis in commento 18 prop., est motus", [("De causis in commento 18 prop.", at(17))]),
        ("ut probatur in libro de Causis (Prop. IV, x, xvii.) .", [("Prop. IV", at(4)), ("x", at(9)), ("xvii", at(16))]),
        ("(Cf. lib. de Causis, prop. 4, 5 et 32)", [("lib. de Causis, prop. 4", at(4)), ("5", at(4)), ("32", at(31))]),
        ("et propositionem XVIII libri de Causis; subintellecta", [("propositionem XVIII libri de Causis", at(17))]),
        ("adducit propositionem 3 ex lib. de Causis, qua", [("propositionem 3 ex lib. de Causis", at(3))]),
        ("in commento none propositionis libri De causis", [("none propositionis libri De causis", at(8))]),
        ("the commentary on proposition nine of the Book of Causes", [("proposition nine of the Book of Causes", at(8))]),
        ("stated in De Causis (Leonine edition: Prop. I. – S. Th. lect. I.)", [("Prop. I", at(1))]),
        ("dicitur in libro de Causis^[Prop. VIII. – S. Th. lect. VIII.], quod", [("Prop. VIII", at(7))]),
        ("sumptum ex lib. de Caus., proposit. 16, ubi", [("lib. de Caus., proposit. 16", at(15))]),
        ("adduces proposition 3 from the book *De causis*, in which", [("proposition 3 from the book *De causis", at(3))]),
        ("Et adducit propos. 18 lib. de Causis, ubi", [("propos. 18 lib. de Causis", at(17))]),
        ("the ninth proposition of The Book of Causes it is", [("ninth proposition of The Book of Causes", at(8))]),
        ("the author of *De causis* says in the commentary on prop. 18, is",
         [("De causis* says in the commentary on prop. 18", at(17))]),
        # Bardenhewer's own numbers, as the Leonine editors cite him
        ("in libro de Causis (Sect. 7 (Freib. 1882); s. Th. l. 8.) dicitur", [("Sect. 7", at(7))]),
        ("(Liber de Causis, § 2, 8 (Freib. 1882); S. Th. I, 2, 9.)", [("Liber de Causis, § 2", at(2)), ("8", at(8))]),
    ):
        assert found(text) == expected, text
    for text in (
        "dicitur in libro de Causis quod intelligentia",  # no proposition named
        "Albert., sup. lib. de Causis, propos. 8; Avicen.",  # Albert's commentary
        "Gilles revient sur cette comparaison In auctorem de causis prop. 2, fol. 8",
        "D. Thomas in lib. de causis, lect. 9",  # his lectures, not the book
        "quam docet Albertus Magnus, comment. lib. de Causis, propos. 8, et",
        "which Albert the Great teaches, commentary on the book *De causis*, prop. 8, and",
        "assignat Aristoteles in libro de Causis Motus Animalium (cap. XI)",
        "disp. 4 de causis gratiae, a. 2",
        "Auctor libri De causis § 1 et 18",  # whose sections: not said
        "lib. de Causis, prop. 33",
        "in lib. de causis, propositione decima nona",  # 19: a compound is not read
        "Liber de causis, prop. 5, BARDENHEWER p. 168",  # whose count: not said
        "Propositio 3. De causis efficientibus",
    ):
        assert found(text) == [], text
