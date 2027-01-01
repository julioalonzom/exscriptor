import unittest

from exscriptor import scripture as C


def index():
    return {
        "genesis": {1: 31, 2: 25, 3: 24},
        "numeri": {1: 54, 2: 34, 12: 16, 16: 35, 24: 25},
        "regum-iii": {5: 32, 17: 24},
        "psalmi": {50: 21, 118: 176},
        "epistula-ad-romanos": {4: 25, 5: 21, 9: 33, 16: 27},
        "epistula-i-ad-corinthios": {13: 13},
        "epistula-ii-ad-corinthios": {12: 21},
        "ioannes": {3: 36, 6: 72},
        "epistula-i-ioannis": {4: 21},
        "epistula-ad-hebraeos": {11: 40},
        "apocalypsis-ioannis": {13: 18},
        "iudices": {6: 40},
        "epistula-iudae": {1: 25},
        "matthaeus": {16: 28},
        "actus-apostolorum": {2: 47, 9: 43},
        "deuteronomium": {30: 20, 32: 52},
        "epistula-ad-galatas": {3: 29},
        "sapientia": {11: 26},
        "ecclesiasticus": {24: 47},
        "isaias": {7: 25},
        "iob": {1: 22},
        "canticum-canticorum": {2: 17},
        "osee": {6: 11},
    }


def find(text):
    return C.find(text, index())


class ScriptureCitationTests(unittest.TestCase):
    def test_arabic_latin_citation_links_the_verse(self):
        [candidate] = find("ut dicit Rom. 5, 12.")
        self.assertEqual(candidate.display, "Rom. 5, 12")
        self.assertEqual(candidate.target, "epistula-ad-romanos:5:12")

    def test_roman_chapter_and_verse_are_read(self):
        for text in ("Rom. v, 12.", "Rom. V. 12.", "Rom. V, xii."):
            [candidate] = find(text)
            self.assertEqual(candidate.target, "epistula-ad-romanos:5:12", text)

    def test_english_colon_form(self):
        [candidate] = find("Matthew 16:18")
        self.assertEqual(candidate.target, "matthaeus:16:18")

    def test_chapter_only_links_the_chapter_section(self):
        [candidate] = find("ut patet ex illo [Rom. 4]")
        self.assertEqual(candidate.display, "Rom. 4")
        self.assertEqual(candidate.target, "epistula-ad-romanos:caput.4")

    def test_numbered_book_needs_its_numeral(self):
        self.assertEqual(find("Cor. 13, 1"), [])
        [candidate] = find("I Cor. 13, 1")
        self.assertEqual(candidate.target, "epistula-i-ad-corinthios:13:1")

    def test_ambiguous_abbreviation_without_a_verse_is_not_a_citation(self):
        # "Num. II." is "number 2" in these prints, and 3 Peter does not exist.
        self.assertEqual(find("Pet. III. non est"), [])
        self.assertEqual(find("Num. II. dictum est"), [])
        self.assertEqual(find("Num. III, IV"), [])
        [candidate] = find("Numeri 12, 3")
        self.assertEqual(candidate.target, "numeri:12:3")

    def test_a_verse_the_vulgate_lacks_leaves_a_chapter_link(self):
        # Romans 5 has 21 verses; "22" is not one of them.
        [candidate] = find("Rom. 5, 22.")
        self.assertEqual(candidate.target, "epistula-ad-romanos:caput.5")

    def test_a_chapter_the_vulgate_lacks_is_not_a_citation(self):
        self.assertEqual(find("Rom. 17, 1"), [])

    def test_range_of_verses(self):
        [candidate] = find("Rom. 5, 12-14")
        self.assertEqual(candidate.target, "epistula-ad-romanos:5:12-5:14")

    def test_verse_after_numero(self):
        [candidate] = find("de quo Rom. 9. nu. 11.")
        self.assertEqual(candidate.target, "epistula-ad-romanos:9:11")

    def test_verse_label_is_not_a_numeral(self):
        # "v." is the print's "verse", not the Roman five: Act. 2, verse 24.
        for text in ("Act. II. v. 24.", "Act. II. vers. 24", "Act. II. vv. 24."):
            [candidate] = find(text)
            self.assertEqual(candidate.target, "actus-apostolorum:2:24", text)

    def test_a_chapter_written_v_is_still_five(self):
        [candidate] = find("Rom. v. 12.")
        self.assertEqual(candidate.target, "epistula-ad-romanos:5:12")

    def test_existing_link_is_not_relinked(self):
        text = "[[Rom. 5, 12|epistula-ad-romanos:5:12]]"
        linked, found = C.link(text, index())
        self.assertEqual(linked, text)
        self.assertEqual(found, [])

    def test_milestone_is_not_a_citation(self):
        linked, found = C.link("{{5:12}}In illo tempore", index())
        self.assertEqual(found, [])

    def test_display_is_byte_identical(self):
        text = "*Patet Rom. 5, 12-14 et I Cor. 13, 1.*"
        linked, found = C.link(text, index())
        self.assertEqual(len(found), 2)
        self.assertEqual(
            linked,
            "*Patet [[Rom. 5, 12-14|epistula-ad-romanos:5:12-5:14]] et "
            "[[I Cor. 13, 1|epistula-i-ad-corinthios:13:1]].*",
        )

    def test_ordinary_words_are_not_books(self):
        for text in ("qui os habet", "amicitia 5, 3", "titulus 3", "est 2, 4"):
            self.assertEqual(find(text), [], text)

    def test_the_gospel_and_the_epistle_of_john_differ(self):
        [gospel] = find("Joan. 3, 16")
        [epistle] = find("I Joan. 4, 8")
        self.assertEqual(gospel.target, "ioannes:3:16")
        self.assertEqual(epistle.target, "epistula-i-ioannis:4:8")

    def test_leonine_chapter_and_verse_with_no_mark_between_them(self):
        [candidate] = find("Hinc est quod dicitur Deut. XXXII 40, ex ore Domini")
        self.assertEqual(candidate.display, "Deut. XXXII 40")
        self.assertEqual(candidate.target, "deuteronomium:32:40")

    def test_a_bare_number_the_chapter_does_not_hold_stays_outside_the_link(self):
        [candidate] = find("Deut. XXXII 60")
        self.assertEqual(candidate.display, "Deut. XXXII")
        self.assertEqual(candidate.target, "deuteronomium:caput.32")
        [candidate] = find("Rom. 5, 99")
        self.assertEqual(candidate.display, "Rom. 5")
        self.assertEqual(candidate.target, "epistula-ad-romanos:caput.5")

    def test_abbreviated_genitives(self):
        [candidate] = find("Galat. III. vers. 13")
        self.assertEqual(candidate.target, "epistula-ad-galatas:3:13")

    def test_eccles_is_ecclesiastes_or_ecclesiasticus_and_the_address_decides(self):
        index_local = index() | {"ecclesiastes": {3: 22, 11: 10},
                                 "ecclesiasticus": {3: 31, 11: 34}}
        [candidate] = C.find("Eccles. 11, vers. 27", index_local)
        self.assertEqual(candidate.target, "ecclesiasticus:11:27")
        self.assertEqual(C.find("Eccl. 3, 5", index_local), [])  # both books hold it

    def test_an_italic_run_closing_into_a_superscript_stays_plain(self):
        # `*Deut. xxx*¹⁵` : a link before the closing star would leave the
        # asterisks literal, so the citation is not linked.
        self.assertEqual(C.find_links("*Deut. xxx*¹⁵⁻¹⁸ dicitur", index()), [])
        self.assertEqual(len(C.find_links("*Deut. xxx* dicitur", index())), 1)

    def test_num_is_the_book_when_the_chapter_is_arabic(self):
        [candidate] = find("Num. 16. dicitur: Recedite")
        self.assertEqual(candidate.target, "numeri:caput.16")
        # a Roman chapter with a verse after a period is Scripture too
        [candidate] = find("Num. XXIV. 2")
        self.assertEqual(candidate.target, "numeri:24:2")
        # but "Num. II." is Álvarez's numbered paragraph, and a list of them
        # ("Num. III, IV") is not a citation
        self.assertEqual(find("Num. II. dictum est"), [])
        self.assertEqual(find("Num. III, IV"), [])

    def test_a_bare_l_is_a_book_not_the_numeral_fifty(self):
        # « Cyrill. in Is. l. III » is Cyril on Isaiah, book III — not Isaiah 50:3
        self.assertEqual(find("Cyrill. Alex. in Is. l. III. T. II. p. 515"), [])
        self.assertEqual(find("Is. l. III"), [])

    def test_short_interjection(self):
        [candidate] = find("dicitur Job 1, 21")
        self.assertEqual(candidate.book, "iob")


if __name__ == "__main__":
    unittest.main()


# ---------------------------------------------------------------------------
# exscriptor: the form « Io. », the parity rule, and a manifest's texts
# ---------------------------------------------------------------------------

def test_num_at_the_head_of_a_note_counts_the_paragraphs_of_the_work_just_cited():
    find = lambda text: [c.target for c in C.find(text, index())]
    for note in (
        "ut ibidem^[Num. 2.] Philosophus dicit",  # the Leonine's notes
        "VI *Ethic.*, cap. I^[Num. 12, 3. – S. Th. lect. I.] et cap. penult.",
        "the Philosopher says (Rhet. ii, 8)^[Leonine edition: Num. 12, 3.] that evil",
        "Hilary says (De Trin. x)^[Leonine edition: Num 1.]: It is an unruly will",
        "in XII libro *De Trinitate*^[146. Num. 24 (PL 10, 449 A).] ait",
        "^[48. (Printed p. 64) Num. 16 (PL 10, 92 A-B).]",
        "ivit^[Vita B. Dominici, auct. Iordano a Saxon. - Num. 1.].",
        "ergo.^[*Num. 12. et 16.*] Secundo probatur",
        "⁴ Rom. 8:21.\n\n*Numbers 1–2.* *Summa sententiarum*",
        "**Numbers 1–2:** Augustine, *Ordinary Gloss*",
        "**Num. 1–2:** *Summa sententiarum*",
        "(PL 178, 1104 D–1105 B). Num. 2: *Prothemata* of the *Glossa ordinaria*",
        "2 I Cor. 3, 8. 3 Num. 24 (PL 42, 939). 4 Num. 12 et 16. 5 I Cor. 6, 17.",  # an apparatus of bare numbers
        "in X de *Trin.*^[Num 1.]: *Immoderata est*",
    ):
        assert not [t for t in find(note) if t.startswith("numeri")], note
    # the book: cited in a sentence, or by its siglum, which has no stop
    assert find("adducit illud Num. 24. ubi refertur, Balaam") == ["numeri:caput.24"]
    assert find("Balaam,^[25. Num 12, 3.] Zacharias") == ["numeri:12:3"]
    assert find("poenam mortis: Num. 12. Mariam Moysis sororem") == ["numeri:caput.12"]
    assert find("he adduces the passage in Numbers 24, where Balaam") == ["numeri:caput.24"]
    assert find("the Church of Israel (Num. XXIV. 2; Deut. XXX. 1)")[0] == "numeri:24:2"
    assert find("1 Ibid., c. 46 (PL 40, 254s). 2 Num. 12, 3; Deut. 30, 9.")[0] == "numeri:12:3"
    assert find("Scripturae textibus. Primo quidem, Num. 16. Non est Deus") == ["numeri:caput.16"]
    assert find("Iussit Deus quondam Moysi (Num. 12.) septuaginta seniores") == ["numeri:caput.12"]


def test_an_abbreviation_shared_with_another_work_is_known_by_the_word_before_it():
    find = lambda text: [c.target for c in C.find(text, {**index(), "marcus": {16: 20}, "epistula-iii-ioannis": {1: 14}})]
    for text in (
        "ut VII. Synodo Act. 2. dixit Ioannes Cancellarius",  # a council's session
        "Gregorius VII dicit^[Concil. Rom. V, can. XII.]",  # a council held at Rome
        "Tertullianus, adv. Marc. XVI, 13; Hieronymus, ep. 121",
        "*digesta* Ecclesiae a Tertulliano (cont. Marc. XVI. c. 3.)",
        "Denique in priori epist. Joann. cap. III. *Hic est verus Deus*",  # a letter of his, which one unsaid
        "Cyr. Al. in Ioh. XV, 4; Bern. serm. in Cant. 2, n. 8; 68, n. 1, 3",  # his second sermon
        "refellit Cyrillus lib. I in Jo. cap. 4 et 7.",  # book and chapter of his commentary
        "Cyrillus Alexandrinus lib. XI. in Jo. cap. 6. «Putabant»",
        "seraph V. 5–6 Seraphin] seraphim MT. 16 Seraph] seraphi",  # two manuscripts
    ):
        assert find(text) == [], text
    assert find("pulsate et aperietur vobis ». — Act Ap 13, 1: « Crede »") == []  # the Acts, not the Apocalypse
    assert find('plenum gratiae et veritatis."^[3. Io 1, 14.]') == []  # note 3 on the Gospel, or the third letter
    assert find("dilectio ex Deo est^[1. Ioan. 4. et alibi]") == ["epistula-i-ioannis:caput.4"]  # an old print's margin
    assert find('"Non potest solvi Scriptura."^[4. Io 6, 35 sq.]') == ["ioannes:6:35"]  # no fourth letter
    assert find("Unde S. Augustinus, serm. 2 in Psal. 50: *Crux*") == ["psalmi:caput.50"]  # a psalm names its sermon
    assert find("Et enarratione in Psal. 50. *Ad hoc exigit*") == ["psalmi:caput.50"]
    assert find('nominantur "presbyteri",^[123. 1 Io 4, 1.]') == ["epistula-i-ioannis:4:1"]
    assert find("EVANGELIUM SECUNDUM MT. 16") == ["matthaeus:caput.16"]
    assert find("ut patet Act. 2. et Rom. 5. ubi dicitur") == ["actus-apostolorum:caput.2", "epistula-ad-romanos:caput.5"]
    assert find("Marc. XVI. 16; contra Rom. V. 12") == ["marcus:16:16", "epistula-ad-romanos:5:12"]
    assert find("Chrysost., In Rom. 4, 8 hom. 2, n. 1") == ["epistula-ad-romanos:4:8"]


def test_a_roman_numeral_after_a_roman_chapter_is_the_next_chapter():
    idx = {**index(), "epistula-ad-hebraeos": {8: 13, 9: 28, 11: 40}, "genesis": {1: 31, 2: 25, 3: 24}}
    find = lambda text: [(c.target, text[c.start:c.end]) for c in C.find(text, idx)]
    assert find("sacerdotium leviticum (cf. Heb. VIII. IX. XIII. 10.)") == [("epistula-ad-hebraeos:caput.8", "Heb. VIII")]
    assert find("ut patet Gen. cap. II, III.") == [("genesis:caput.2", "Gen. cap. II")]
    assert find("dicitur Gen. II, vers. iii") == [("genesis:2:3", "Gen. II, vers. iii")]  # a labelled verse is one
    assert find("dicitur Gen. II. 3") == [("genesis:2:3", "Gen. II. 3")]


def test_the_number_of_an_apparatus_entry_is_not_a_letter_of_john():
    idx = {**index(), "epistula-ii-ioannis": {1: 13}, "ioannes": {1: 51, 3: 36, 6: 72}}
    find = lambda text: [c.target for c in C.find(text, idx)]
    # entry 2 on the Gospel, or the second letter: neither is linked
    assert find("fieri. ^[Apparatus: 1 Gen. 1, 4. 2 Ioan. 1, 9. 3 *De sacramentis*, I]") == ["genesis:1:4"]
    assert find("^[Apparatus: 1 Ioan. 3, 16. 2 Gen. 1, 4.]") == ["genesis:1:4"]
    # where notes are numbered and a letter is cited among others, the numeral is the letter's
    assert find('nominantur "presbyteri",^[123. Gen. 1, 1. 2 Io 1.]')[-1] == "epistula-ii-ioannis:caput.1"
    assert find("in prima sua epistula pluries repetit: 1 Io 4, 7; 4, 8.") == ["epistula-i-ioannis:4:7"]
    # other works by their first words
    assert find("Aug. de Baptism. l. IV. n. 4; de unit. Eccles. c. 24. n. 52") == []
    assert find("(August., Quaestion. super Levit. 3, 57)") == []


def test_latin_words_that_look_like_a_citation():
    idx = {**index(), "exodus": {6: 30}, "ecclesiasticus": {5: 18}, "marcus": {4: 41}}
    find = lambda text: [(c.target, text[c.start:c.end]) for c in C.find(text, idx)]
    assert find("vice-materia permanente. Ex vi siquidem primi miraculi") == []
    assert find("ut dicitur Ex. vi, et Exod. VI") == [("exodus:caput.6", "Ex. vi"), ("exodus:caput.6", "Exod. VI")]
    assert find("ut dum Iudex Ecclesiasticus v. g. dimittit a sua iurisdictione") == []
    assert find("signatum reliquerunt» (Adv. Marc. 4, 5; cf. De praescr. 36)") == []
    assert find("Tertull. contr. Marc. IV. c. 18") == []
    # the passage treated, not a tractate on it
    assert find("locus satis tractatus ad Rom. 5") == [("epistula-ad-romanos:caput.5", "ad Rom. 5")]


def test_a_fathers_commentary_and_a_councils_session():
    idx = {**index(), "psalmi": {9: 21, 134: 21}, "ioannes": {6: 72, 14: 31}, "actus-apostolorum": {4: 37, 11: 30, 15: 41},
           "genesis": {7: 24}}
    find = lambda text: [(c.target, text[c.start:c.end]) for c in C.find(text, idx)]
    # the paragraph of a commentary on the psalm is not a verse of it
    assert find("quod ille solus est » Aug. in Ps. 134. n. 4.") == [("psalmi:caput.134", "in Ps. 134")]
    assert find("go into error,” August. on Ps. 9, n. 12; “through") == [("psalmi:caput.9", "Ps. 9")]
    assert find("^[Calv. super Euang. Io. cap. 6. n. 45.]") == [("ioannes:6:45", "Io. cap. 6. n. 45")]
    assert find("S. Cyrillus Alexandrinus lib. 6. in Ioan. cap. 14. Hic") == []
    assert find("ut docet expresse S. Th. 4. con. Gen. c. 7. n. 16.") == []
    # a council's session
    assert find("Similiter Concilium Chalcedonense Act. 11. post medium") == []
    assert find("Et ideo in Sexta Synodo^[Act. IV, *Epist. Agathon. PP.*]") == []
    assert find("cum fieret Concilium Hierosolymitanum, Act. XV, adhuc") == [("actus-apostolorum:caput.15", "Act. XV")]
    assert find("definit in concilio apostolico (Act 15, 7), ipse") == [("actus-apostolorum:15:7", "Act 15, 7")]
    assert find("before the council itself,^[578. Act 4, 10; 5, 30.]") == [("actus-apostolorum:4:10", "Act 4, 10")]


def test_a_word_before_a_numbered_book_does_not_take_its_numeral():
    idx = {**index(), "ioannes": {3: 36}, "epistula-i-ioannis": {3: 24}, "epistula-i-ad-corinthios": {13: 13}}
    find = lambda text: [(c.target, text[c.start:c.end]) for c in C.find(text, idx)]
    assert find("into charity itself. Thus 1 John 3: *Behold what manner") == [("epistula-i-ioannis:caput.3", "1 John 3")]
    assert find("Sic 1. Ioan. 3. *Videte qualem caritatem") == [("epistula-i-ioannis:caput.3", "1. Ioan. 3")]
    assert find("Et 1. Cor. 13. *Caritas patiens est*") == [("epistula-i-ad-corinthios:caput.13", "1. Cor. 13")]
    assert find("Sic Ioan. 3. *Nisi quis renatus*") == [("ioannes:caput.3", "Ioan. 3")]
    # A numeral that counts the arguments: the book it would number has no such place, the Gospel has.
    idx = {**idx, "ioannes": {3: 36, 5: 47, 21: 25}, "epistula-i-ioannis": {3: 24, 5: 21}, "epistula-iii-ioannis": {1: 14}}
    assert find("the whole Church.  3. Io 21, 15-17: Christ conferred") == [("ioannes:21:15-21:17", "Io 21, 15-17")]
    assert find("probat Bellarm. 1. ex Ioan. v. v. 43. *Si venerit alius*") == [("ioannes:5:43", "ex Ioan. v. v. 43")]
    assert find("Et I Ioan. v. vers. 7. *Tres sunt*") == [("epistula-i-ioannis:5:7", "I Ioan. v. vers. 7")]
    # No verse of the Gospel, or no sentence opened: the numeral is the book's, and what that book lacks stays plain.
    idx = {**idx, "ioannes": {3: 36, 5: 47, 9: 41, 21: 25}, "epistula-ii-ioannis": {1: 13}, "epistula-i-ioannis": {3: 24, 5: 21}}
    # the second letter has one chapter, so « 9 » is its ninth verse, the one quoted
    assert find("Deum non habet » 2. Io. 9. (Serm. de amore pauper.)") == [("epistula-ii-ioannis:1:9", "2. Io. 9")]
    assert find("as Augustine reads “1. Io. V. 26”, but the first Epistle") == [("epistula-i-ioannis:caput.5", "1. Io. V")]
    assert find("the print reads “1. Io. V. 26”, but the first Epistle") == []  # the print's slip a note quotes


def test_a_fathers_exposition_is_cited_by_its_own_paragraph():
    idx = {**index(), "psalmi": {49: 23, 57: 12, 68: 37, 103: 35, 118: 176}}
    find = lambda text: [(c.target, text[c.start:c.end]) for c in C.find(text, idx)]
    assert find("generantis »^[257. Enarr. in Ps. 49, 2; ML 36, 565]") == [("psalmi:caput.49", "in Ps. 49")]
    assert find("Hilarius, Tractatus in Ps 118, 14; R 892") == [("psalmi:caput.118", "in Ps 118")]
    assert find("^[Enarrat. in Psalm. ciii, vers. 14, Serm. III.]") == [("psalmi:103:14", "in Psalm. ciii, vers. 14")]
    assert find("3 Enarr. in Ps. 68, 3, sermo 1, n. 4 (PL 36)") == [("psalmi:68:3", "in Ps. 68, 3")]
    assert find("S. Augustinus, Enarrat. in Ps. 57, 9. n. 18.") == [("psalmi:57:9", "in Ps. 57, 9")]
    assert find("ut dicitur in Ps. 49, 2: Ex Sion") == [("psalmi:49:2", "in Ps. 49, 2")]
    idx["lucas"] = {2: 52}
    assert find("(Theophylact., Enarr. in Luc. ii, 8)") == [("lucas:2:8", "in Luc. ii, 8")]


def test_a_link_around_a_printed_bracket_is_already_a_link():
    idx = {**index(), "epistula-i-ad-corinthios": {1: 31}}
    text = "I am of Cephas’ [1 Cor 1:12], the Churches (1 Cor 1:12)"
    linked = C.link(text, idx)[0]
    assert linked.startswith("I am of Cephas’ [[[1 Cor 1:12]|epistula-i-ad-corinthios:1:12]], the")
    assert C.link(linked, idx)[0] == linked  # linking again changes nothing
    assert C.link_count(linked) == 2


def test_the_numeral_a_citation_leaves_out_opens_the_next():
    idx = {**index(), "epistula-ad-romanos": {9: 33}, "epistula-i-ad-corinthios": {10: 33}}
    text = "Matth. XXI, Rom. IX, I. Cor. X. et alibi"
    assert [(c.target, text[c.start:c.end]) for c in C.find(text, idx)][-2:] == [
        ("epistula-ad-romanos:caput.9", "Rom. IX"), ("epistula-i-ad-corinthios:caput.10", "I. Cor. X")]
    linked = C.link(text, idx)[0]
    assert C.link(linked, idx)[0] == linked  # one pass links all there is


def test_io_is_john_and_its_numeral_the_epistle():
    [gospel] = find("Io. VI. 44")
    [epistle] = find("1. Io. IV. 8")
    assert (gospel.target, epistle.target) == ("ioannes:6:44", "epistula-i-ioannis:4:8")
    assert find("Cyrill. in Io. l. X") == []  # liber, as for « Is. l. III »


def test_a_section_links_only_what_every_language_prints():
    out = C.link_section({"la": "Ut Rom. 5, 12 et Gen. 1, 1.", "en": "As Rom. 5:12."}, index())
    assert out["la"][0] == "Ut [[Rom. 5, 12|epistula-ad-romanos:5:12]] et Gen. 1, 1."
    assert out["en"][0] == "As [[Rom. 5:12|epistula-ad-romanos:5:12]]."
    assert [c.display for c in out["la"][2]] == ["Gen. 1, 1"]  # the translation's gap stays plain


def test_a_chapter_the_latin_cites_pairs_with_the_verse_its_translation_gives():
    # William de la Mare (Glorieux 1927) with Simpson's English: 68 such citations stayed plain
    out = C.link_section({"la": "Dicente Apostolo, Hebr. XI; et Ioann. VI: Haec est; item Rom. 5, 12 et Rom. V.",
                          "en": "As the Apostle says in Hebrews 11.6; and John 6.40; again Romans 5.12."}, index())
    assert out["la"][0] == ("Dicente Apostolo, [[Hebr. XI|epistula-ad-hebraeos:caput.11]]; et [[Ioann. VI|ioannes:caput.6]]: "
                            "Haec est; item [[Rom. 5, 12|epistula-ad-romanos:5:12]] et Rom. V.")
    assert out["en"][0] == ("As the Apostle says [[in Hebrews 11.6|epistula-ad-hebraeos:11:6]]; and [[John 6.40|ioannes:6:40]]; "
                            "again [[Romans 5.12|epistula-ad-romanos:5:12]].")
    # live Latin already linked to the chapter: a new translation's verse pairs with it
    live = {"la": "Dicente Apostolo, [[Hebr. XI|epistula-ad-hebraeos:caput.11]].", "en": "The Apostle, Hebrews 11.6."}
    assert C.link_section(live, index(), fixed=frozenset({"la"}))["en"][0] == "The Apostle, [[Hebrews 11.6|epistula-ad-hebraeos:11:6]]."
    assert not C.find("Ioannis XXII papa", index())  # a pope, not the Gospel
    # a paragraph number after a break is not a verse
    assert [c.display for c in C.find("non est gratia. Rom. V.\n\n8. Praeterea", index())] == ["Rom. V"]
    # the English pronoun opening a quotation is not verse 1
    assert [c.target for c in C.find("as in Rom. 5: I say that, and Rom. 5, 1 says", index())] == [
        "epistula-ad-romanos:caput.5", "epistula-ad-romanos:5:1"]


def test_a_psalm_cited_by_verse_on_every_side_pairs_only_by_its_address():
    # Anselm's Proslogion 25 with Deane's English (2026-12-14): the Latin's « Psal. XXXVI, 39 » and the English
    # « Psalms xxxvi. 8 », Hebrew numbering for the Vulgate's 35, 9, are two verses: neither is linked to the other's
    out = C.link_section({"la": "sacrificium Deo (Psal. L, 19).", "en": "a broken spirit (Ps. 50:17)."}, index())
    assert out["la"][0] == "sacrificium Deo (Psal. L, 19)."
    assert out["en"][0] == "a broken spirit (Ps. 50:17)."
    same = C.link_section({"la": "ut ait Psal. L, 19.", "en": "as Ps. 50:19 says."}, index())
    assert same["en"][0] == "as [[Ps. 50:19|psalmi:50:19]] says."  # the same address still pairs
    alone = C.link_section({"la": "Psalmi L dicitur.", "en": "Ps. 50:19 says."}, index())
    assert alone["en"][0] == "[[Ps. 50:19|psalmi:50:19]] says."  # a Latin that names the psalm alone still pairs
    other = C.link_section({"la": "ut ait Rom. IV, 3.", "en": "as Romans iv. 5 says."}, index())
    assert other["en"][0] == "as [[Romans iv. 5|epistula-ad-romanos:4:5]] says."  # another book still pairs by chapter


def test_a_translation_of_fixed_live_text_gets_only_the_links_the_source_has():
    linked = "Ut [[Rom. 5, 12|epistula-ad-romanos:5:12]] dicit."
    out = C.link_section({"la": linked, "en": "As Rom. 5:12 says."}, index(), fixed=frozenset({"la"}))
    assert out["la"][0] == linked and out["en"][1][0].target == "epistula-ad-romanos:5:12"
    out = C.link_section({"la": "Ut Rom. 5, 12 dicit.", "en": "As Rom. 5:12 says."}, index(), fixed=frozenset({"la"}))
    assert out["en"][1] == []  # the live Latin is plain: linking the English alone breaks parity


def manifest(*texts):
    return {"works": [{"slug": "w", "sections": [{"section_key": "s1", "texts": [
        {"language": lang, "content": content} for lang, content in texts]}]}]}


def test_a_manifest_text_is_linked_and_an_unsettled_citation_is_not():
    m = manifest(("la", "Ut Rom. 5, 12 et Rom. 17, 1."))
    [(key, lang, link)] = C.link_manifest(m)
    assert (key, lang, link.target) == ("s1", "la", "epistula-ad-romanos:5:12")
    content = m["works"][0]["sections"][0]["texts"][0]["content"]
    assert content == "Ut [[Rom. 5, 12|epistula-ad-romanos:5:12]] et Rom. 17, 1."
    assert C.plain(content) == "Ut Rom. 5, 12 et Rom. 17, 1."
    assert C.link_manifest(m) == []  # linking twice changes nothing


def test_the_packaged_index_holds_the_whole_vulgate():
    held = C.index()
    assert {book.key for book in C.BOOKS} == set(held) and held["epistula-ad-romanos"][5] == 21


def test_a_partial_refresh_keeps_the_old_index(tmp_path, monkeypatch):
    from typer.testing import CliRunner
    out = tmp_path / "verse-index.json"
    out.write_text("{}")
    monkeypatch.setattr(C, "build", lambda api=None: {"genesis": {1: 31}})
    r = CliRunner().invoke(C.app, ["index", "--out", str(out)])
    assert r.exit_code == 1 and out.read_text() == "{}"


def test_additive_numerals_of_old_prints_are_read():
    local = index() | {"psalmi": {40: 18, 50: 21}}
    [candidate] = C.find("Rom. VIIII, 12", local)
    assert candidate.target == "epistula-ad-romanos:9:12"
    [candidate] = C.find("Psal. XXXX", local)
    assert candidate.target == "psalmi:caput.40"
    assert C.roman_value("IIII") == 4 and C.roman_value("LXXXX") == 90 and C.roman_value("IC") is None


def test_a_numeral_set_tight_against_its_book_is_still_the_books():
    idx = {**index(), "ioannes": {3: 36, 6: 72, 9: 41}, "epistula-i-ioannis": {3: 24},
           "epistula-i-ad-corinthios": {13: 13}}
    find = lambda text: [(c.target, text[c.start:c.end]) for c in C.find(text, idx)]
    assert find("obiecto 1.Cor. XIII. 10; 1.Io. III. 2. Deus") == [
        ("epistula-i-ad-corinthios:13:10", "1.Cor. XIII. 10"), ("epistula-i-ioannis:3:2", "1.Io. III. 2")]
    assert find("secundum illud (1.Io.III.2.): cum") == [("epistula-i-ioannis:3:2", "1.Io.III.2")]


def test_a_commentary_cited_by_its_own_divisions_gives_no_verse():
    idx = {**index(), "ioannes": {6: 72, 9: 41}}
    find = lambda text: [(c.target, text[c.start:c.end]) for c in C.find(text, idx)]
    assert find("Cyrill. Alex. in Io. IX. 1. c. 10, praescivisse") == []  # book IX of his commentary
    assert find("S. Thomas. Cf. in Io. VI. l. V. ed. de Rubeis") == [("ioannes:caput.6", "in Io. VI")]  # lectio V
    assert find("ut dicitur in Io. IX. 1: Et praeteriens") == [("ioannes:9:1", "in Io. IX. 1")]


def whole(text):
    """Against the packaged verse index: every book of the Vulgate."""
    return [(c.target, text[c.start:c.end]) for c in C.find(text, C.index())]


def test_a_work_cited_by_its_own_chapters_on_a_book_is_not_the_book():
    """Wave 3 of the citation links, 2026-12-13: each was linked to the chapter of Scripture."""
    for text in ("secundum S. Augustinum 4. super Genes. c. 23. dies illi sex",
                 "Eusebium lib. III hist. Eccles. cap. 21. Duodecima haeresis",
                 "*Magister Histor., I. Reg. c. 6; Migne 198, 1299 C.*",
                 "*Magister Histor. (Petrus Comestor), liber Deut. c. 6; Migne 198, 1253 A.*",
                 "S. Gregorius Magnus in praefatione libri Iob cap. 2. Angelus, inquit",
                 # Bellarmine, De verbo Dei (2026-12-22): Augustine's De Genesi ad litteram
                 "Quocirca Augustinus lib. X. De Genes. cap. 23. Consuetudo, inquit",
                 "August. lib. XIII. de Civ. Dei, cap. 21. et lib. VIII. Gen. cap. 1. Si sic autem"):
        assert whole(text) == [], text
    assert whole("ut dicitur Iob cap. 2. et super Genes. c. 23 glossa") == [
        ("iob:caput.2", "Iob cap. 2"), ("genesis:caput.23", "Genes. c. 23")]


def test_a_numeral_before_a_numbered_book_is_the_books_in_a_list():
    assert whole("ex Act. c. 10. Eph. 6. Coloss. 3. 1. Petri 1. sed haec") == [
        ("actus-apostolorum:caput.10", "ex Act. c. 10"), ("epistula-ad-ephesios:caput.6", "Eph. 6"),
        ("epistula-ad-colossenses:caput.3", "Coloss. 3"), ("epistula-i-petri:caput.1", "1. Petri 1")]
    assert whole("Rom. 9. 1. verba sunt Apostoli") == [("epistula-ad-romanos:9:1", "Rom. 9. 1")]
    # the first letter of John has no sixth chapter: the numeral is still the letter's, so nothing is settled
    assert whole("(Eph. VI. 12; 1. Io. VI. 19; 1. Cor. II. 6)") == [
        ("epistula-ad-ephesios:6:12", "Eph. VI. 12"), ("epistula-i-ad-corinthios:2:6", "1. Cor. II. 6")]


def test_corinthians_spelled_with_two_rs_still_takes_its_numeral():
    """« ad Rom. cap. 1. 1. ad Corr. 2 »: the print's spelling was no book, so its numeral became a verse of Romans."""
    assert whole("sic habetur Ioan. 1. ad Rom. cap. 1. 1. ad Corr. 2. quae et alia") == [
        ("ioannes:caput.1", "Ioan. 1"), ("epistula-ad-romanos:caput.1", "ad Rom. cap. 1"),
        ("epistula-i-ad-corinthios:caput.2", "1. ad Corr. 2")]
    assert whole("Aug. de Corr. et grat. c. 12. et de Corr. c. 5") == []


def test_a_word_after_a_verse_is_not_the_next_book():
    """« 2. Tim. II, 2. Pariter »: « Par » + « i » read as 2 Paralipomenon I, and the verse was dropped."""
    assert whole("ut ibid. v. 16 et 2. Tim. II, 2. Pariter λογίζεσθαι est") == [
        ("epistula-ii-ad-timotheum:2:2", "2. Tim. II, 2")]
    assert whole("Coloss. 3. 1. Petri 1. sed")[0] == ("epistula-ad-colossenses:caput.3", "Coloss. 3")


def test_the_next_books_numeral_before_an_english_chapter_or_a_print_s_spelling():
    """« Hebr. 11. 1. Macab cap. 5 », "Hebrews 11, 1 Maccabees ch. 5": the first book of Maccabees, not verse 1."""
    assert whole("sic ab Hebr. 11. 1. Macab cap. 5. et 2. cap. 6. alioquin") == [
        ("epistula-ad-hebraeos:caput.11", "Hebr. 11"), ("machabaeorum-i:caput.5", "1. Macab cap. 5")]
    assert whole("thus from Hebrews 11, 1 Maccabees ch. 5, and 2 Maccabees ch. 6; otherwise") == [
        ("epistula-ad-hebraeos:caput.11", "Hebrews 11")]


def test_three_numbers_running_on_are_chapters():
    """Cano: « (Levit. 4, 5 et 6) », "(John 14, 15, and 16)": chapters, linked as Leviticus 4:5 and John 14:15."""
    assert whole("et dimittetur (Levit. 4, 5 et 6). At vero") == [("leviticus:caput.4", "Levit. 4")]
    assert whole("had said to her (John 14, 15, and 16). Further") == [("ioannes:caput.14", "John 14")]
    assert whole("ut patet Deuter. 17, 8 et 9. Si difficile")[0] == ("deuteronomium:17:8", "Deuter. 17, 8")
    assert whole("lex Levitici 15. 18. 20. et Ezech. 18. quam")[0] == ("leviticus:caput.15", "Levitici 15")
    assert whole("ut patet Rom. 8. 28. Scimus autem") == [("epistula-ad-romanos:8:28", "Rom. 8. 28")]
    assert whole("electa genitrici suae*.^[Cantic. VI, 7 et 8.] Quo loco") == [("canticum-canticorum:6:7", "Cantic. VI, 7")]


def test_a_paragraph_that_opens_on_its_number_is_not_the_book_of_numbers():
    """Salmanticenses: « Num. 1. Quia Prooemium, et divisio… » opens the tract's first numbered paragraph."""
    assert whole("Num. 1. Quia Prooemium, et divisio totius tractatus") == []
    assert whole("Text.\n\nNum. 1. Since the Prooemium and the division") == []
    assert whole("ut patet ex illo Num. 24. Ubi refertur") == [("numeri:caput.24", "Num. 24")]


def test_a_man_with_a_book_s_name_and_a_number_is_not_a_chapter():
    """Hefele: « Pope John IV. » went to John 4 twenty times, « the deacon John. I pray » to John 1, « Cf. Joh. v.
    Müller, *Allg. Gesch.* » to John 5; Torquemada: « papa Ioan. 2. in extravaganti »."""
    assert whole("by his second successor, Pope John IV., in a letter") == []
    assert whole("Pope John IV. wrote. After John IV. had opposed this, his successor") == []
    assert whole("a synod celebrated at Rome under John IX. Therefore") == []
    assert whole("to the Emperor by the deacon John. I pray your Holiness") == []
    assert whole("Quocirca rationabiliter papa Ioan. 2. in extravaganti") == []
    assert whole("[^p270-2]: Cf. Joh. v. Müller, *Allg. Gesch.* Bd. x") == []
    assert whole("as the Lord says in John IV. The woman") == [("ioannes:caput.4", "in John IV")]
    assert whole("So in S. John xvii. 24, He willed") == [("ioannes:17:24", "John xvii. 24")]


def test_a_pope_john_known_by_his_letter_or_decree():
    """Bontempi, Álvarez, Frassen, Bellarmine, the Compendium: popes named John linked to the Gospel."""
    assert whole("ex decreto Ioan. VIII. *cap. miror*, et in monasterium") == []
    assert whole("citati. Ioannes I. *Epist. ad Episcopos Italiae.*") == []
    assert whole("Ioann. II. Papa in epist. ad Valerium") == []
    assert whole("Letter 86, and John III, in his sole Letter, with these words") == []
    assert whole("Finally, John II, in a letter to certain noble senators") == []
    assert whole("Ioannes III, in Epist. ad Episcopos per Germaniam") == []
    assert whole("was crucified”; *Ioannes II* approved it.") == []
    assert whole("as in John VI, in the discourse on the bread") == [("ioannes:caput.6", "in John VI")]
    assert whole("ex Ioan. VI. et Epist. ad Romanos") == [("ioannes:caput.6", "ex Ioan. VI")]


def test_a_summary_that_points_to_paragraphs_is_not_the_book_of_numbers():
    """Briceño: each entry of a question's summary closes on « Num. 7. », linked 68 times to Numbers."""
    summary = ("*Enodatio quaesiti; et refutatio Ludovici Molina. Num. 1.* *Opinio Maurini futura. Num. 2.*\n\n"
               "*Placitum Thomistarum physice praemotis.* Num. 6.\n\n*Textus Scoti ad dirimendam controversiam. Num. 9.*")
    assert whole(summary) == []
    assert whole("Probatur ex Script. Exod. 22. Levit. 27. Num. 18.\n\nProb. tertia Pars")[-1] == ("numeri:caput.18", "Num. 18")
    assert whole("sanabantur Num. 21. Atqui arca coli non poterat") == [("numeri:caput.21", "Num. 21")]


def test_a_lecture_on_a_chapter_is_not_the_chapter():
    """Wave 5: Ferrariensis and Lennerz cite St Thomas's lectures on the letters."""
    assert whole("ut inquit Sanctus Thomas I Cor. xi, lect. 3. Non enim") == []
    assert whole("cap. 151; 152. In 1 Cor c. 13 lect. 4.") == []
    assert whole("ut dicitur I Cor. xi. Lectio sequitur") == [("epistula-i-ad-corinthios:caput.11", "I Cor. xi")]


def test_a_book_of_a_commentary_on_a_numbered_book_is_not_its_chapter():
    """Billot: « Gregorius Magnus, l. 4 in 1 Reg. c. 3, n. 49 » is book 4 of his commentary, linked to 1 Kings 3."""
    assert whole("Gregorius Magnus, l. 4 in 1 Reg. c. 3, n. 49: « Eorum") == []


def test_a_summary_of_two_entries_and_a_pope_named_in_brackets():
    """Wave 5's rebuild: a summary of two entries (Briceño) and « the present Pope (John VIII.) » (Hefele) were
    still linked."""
    assert whole("*Sententia Sancti Thomae ad aeternitatem.* Num. 1. *Manifestos esse futurorum interpretantur.* Num. 7. "
                 "*Opposita sententia.*") == []
    assert whole("but the present Pope (John VIII.) had made an excellent distinction") == []


def test_an_author_s_numbered_paragraph_that_speaks_is_not_the_book_of_numbers():
    """Wave 6, Vindiciae Bellarminianae: « Num. 6. ait: «Si unusquisque Apostolorum… » is Bellarmine's number 6."""
    assert whole("specialiter refellendis immorari. Num. 6. ait: «Si unusquisque Apostolorum") == []
    assert whole("ut praecipitur Num. 28. ait enim Dominus") == [("numeri:caput.28", "Num. 28")]


class Contradicted(unittest.TestCase):
    """A link the finder would not make at its place: the words cite another place, or nothing (unlink-2, 2026-12-14:
    181 such links went live because no gate read the links a batch already carried)."""

    def test_a_link_to_a_place_its_words_do_not_name(self):
        text = "Obiicies, [[Psalm. 50|psalmi:118:6]]. Ego dixi; et [[Psalm. 118|psalmi:caput.118]]."
        self.assertEqual(C.contradicted(text, index()), [("Psalm. 50", "psalmi:118:6", "psalmi:caput.50")])

    def test_a_link_whose_words_name_no_citation(self):
        text = "Pope [[John VI|ioannes:caput.6]] wrote; but [[Io. VI|ioannes:caput.6]] says."
        found = C.contradicted(text, index())
        self.assertEqual([(d, t) for d, t, _ in found], [("John VI", "ioannes:caput.6")])

    def test_a_footnotes_verse_stands_when_the_text_above_its_anchor_names_book_and_chapter(self):
        """Ferrariensis, De convenientia (Sestili 1901): the notes print the verse alone."""
        text = "Dominus, Matth. autem cap. XI[^9] ait.\n\n[^9]:\t[[v. 27|matthaeus:11:27]]."
        self.assertEqual(C.contradicted(text, index()), [])
        for wrong in ("matthaeus:12:27", "psalmi:11:27", "matthaeus:11:28"):
            found = C.contradicted(text.replace("matthaeus:11:27", wrong), index())
            self.assertEqual([t for _, t, _ in found], [wrong])
        elsewhere = "Matth. cap. XI dicit.\n\nAliud.[^9]\n\n[^9]:\t[[v. 27|matthaeus:11:27]]."  # another paragraph's chapter
        self.assertEqual(len(C.contradicted(elsewhere, index())), 1)
        label = "Matth. cap. XI[^9] ait.\n\n[^9]:\t[[v. 27|matthaeus:5:27]]."  # « v. » is a label, not chapter 5
        self.assertEqual(len(C.contradicted(label, index())), 1)

    def test_a_form_the_finder_has_no_pattern_for_stands_when_it_names_its_place(self):
        for text in ("in [[*Galatians* 5.22|epistula-ad-galatas:5:22]].1", "[[Ioann., XXI, 25|ioannes:21:25]]"):
            self.assertEqual(C.contradicted(text, index()), [])
            self.assertEqual(len(C.contradicted(text.replace(":2", ":1"), index())), 1)

    def test_a_right_link_to_a_chapter_the_finder_would_not_guess(self):
        """The live audit of 2026-12-28: 102 flags, nearly all of them right links."""
        idx = {**index(), "epistula-ad-titum": {1: 16, 2: 15, 3: 15}, "apocalypsis-ioannis": {21: 27},
               "epistula-i-ad-corinthios": {15: 58, 16: 24}, "epistula-ii-petri": {1: 21, 2: 22},
               "osee": {9: 17}, "lamentationes": {5: 22}}
        for text in ("the Apostle, [[Titus 1|epistula-ad-titum:caput.1]], says", "said in [[Apocalypse XXI|apocalypsis-ioannis:caput.21]]:",
                     "([[I to Cor. XVI|epistula-i-ad-corinthios:caput.16]])", "in [[II Pet. I|epistula-ii-petri:caput.1]] v. 19: *We have",
                     "Et [[Oseae 9|osee:caput.9]]. *Facti", "[[Thren. 5|lamentationes:caput.5]]. *Converte nos*"):
            self.assertEqual(C.contradicted(text, idx), [], text)
        for text in ("[[Titus 1|epistula-ad-titum:caput.2]]", "[[Titus 1|apocalypsis-ioannis:caput.21]]",
                     "Pope [[Titus 1|epistula-ad-titum:caput.1]] wrote", "([[I to Cor. XVI|epistula-i-ad-corinthios:caput.15]])",
                     "in [[II Pet. I|epistula-ii-petri:caput.2]] v. 19"):
            self.assertEqual(len(C.contradicted(text, idx)), 1, text)

    def test_a_library_link_is_not_read(self):
        self.assertEqual(C.contradicted("ut [[Infra, art. 4|summa-theologiae:pars.III/quaestio.25/articulus.4]]", index()), [])


def test_an_editions_tome_is_not_a_book():
    idx = {**index(), "apocalypsis-ioannis": {20: 15}, "psalmi": {134: 21}}
    find = lambda text: [(c.target, text[c.start:c.end]) for c in C.find(text, idx)]
    # Reiser's sigla: « Le III. » the Leonine edition's tome III, « Pa XVI. » the Parma's
    assert find("et in hoc 1. libro lect. 24.^[318. *Le III. Ap. XX.*], iam supra") == []
    assert find("ut dicitur Ap. XX, 4 et Ps. 134, 7.") == [("apocalypsis-ioannis:20:4", "Ap. XX, 4"), ("psalmi:134:7", "Ps. 134, 7")]


def test_no_citation_runs_into_the_next_paragraph():
    idx = {**index(), "epistula-ad-ephesios": {1: 23}, "psalmi": {93: 23}, "epistula-ad-romanos": {9: 33}}
    find = lambda text: [(c.target, text[c.start:c.end]) for c in C.find(text, idx)]
    assert find("*propositum* Rom. IX.11; Eph.\n\nI. 11; et") == [("epistula-ad-romanos:9:11", "Rom. IX.11")]
    assert find("Et iterum (Psal.\n \n93): Dominus scit") == []
    assert find("Et iterum (Psal.\n93): Dominus scit") == [("psalmi:caput.93", "Psal.\n93")]  # a line break is no paragraph


def test_the_prints_reading_a_note_quotes_is_no_citation():
    # house style rule 4: « the print reads Psalm. 8 » quotes the slip; the place to read is linked, the slip never
    idx = {**index(), "psalmi": {8: 10, 81: 8}, "proverbia": {3: 35}}
    find = lambda text: [(c.target, c.display) for c in C.find(text, idx)]
    assert find("Psalm. 81.^[Editor's note: the print reads Psalm. 8.; read Psalm. 81.] Ego dixi") == [
        ("psalmi:caput.81", "Psalm. 81"), ("psalmi:caput.81", "Psalm. 81")]
    assert find("^[Editor's note: the print reads “Psalm. 8”; read Psalm. 81.]") == [("psalmi:caput.81", "Psalm. 81")]
    assert find("^[Editor's note: the print reads *13*. The quotation is Prov. 3, 19.]") == [
        ("proverbia:3:19", "Prov. 3, 19")]


def test_a_one_chapter_book_is_cited_by_its_verse():
    for text, target in (("2. Io. 9", "epistula-ii-ioannis:1:9"), ("Iudae 6", "epistula-iudae:1:6"),
                         ("Philem. 6", "epistula-ad-philemonem:1:6")):
        assert [c.target for c in C.find(text, C.index())] == [target], text
    assert C.find("2. Io. 14", C.index()) == []  # the letter has thirteen verses
    assert [c.target for c in C.find("1. ex Io. 9", C.index())] == ["ioannes:caput.9"]


def test_the_paragraph_of_an_exposition_is_not_a_psalm_verse():
    # live: « Augustinus, Enarrationes in Psalmos, Psalmus XVIII, n. 7 » linked to Ps 18, 7
    for text in ("Aug. Enarrationes in Psalmos, Psalmus XVIII, n. 7", "in Ps. 118. litt. 2. n. 6; Ps. 129. n. 7"):
        assert all(c.verse is None for c in C.find(text, C.index())), text
    assert [c.target for c in C.find("dicit Ps. 50, n. 3", C.index())] == ["psalmi:50:3"]


def test_an_old_prints_math_and_timoth():
    """« Math. 25. Discedite a me » (Billuart, Liège 1754): Matthew with one t, Timothy cut after his h."""
    assert [c.target for c in C.find("Math. 25. *Discedite*; 2. Timoth. 4. *Cursum*; cf. Math. Ann. 12", C.index())] == [
        "matthaeus:caput.25", "epistula-ii-ad-timotheum:caput.4"]


def test_the_number_of_a_list_is_not_the_verse_of_the_citation_before_it():
    """Billuart III, 1754: « Ex Virgine, Isa. 7. 3º. Adventum », whose English set « Isa. 7. 3° His coming » and was
    linked to verse 3, with the ° left outside. The Latin sign is a letter to the regex; the English one is not."""
    for text in ("Ex Virgine, Isa. 7. 3º. Adventum", "of a virgin, Isa. 7. 3° His coming", "of a virgin, Isa. 7. 13° His coming"):
        assert [c.target.count(":caput.") for c in C.find(text, index())] == [1], text
    assert C.find("Isa. 7. 3 His coming", index())[0].target == "isaias:7:3"


def test_a_numeral_printed_as_an_ordinal_and_a_book_in_the_genitive():
    """Palmieri, De gratia actuali (1885), and Frassen print « 1a. Ioan. », « 1ae Cor. », « Isaiae 43 »: the numeral
    was read as absent, so 1 John was linked to the Gospel."""
    for text, target in (
        ("Cf. 1a. Ioan. II, 20. Vos", "epistula-i-ioannis:2:20"),
        ("Cf. 1ª Ioan. I, 8. si", "epistula-i-ioannis:1:8"),
        ("verbis 1ae Ioannis V, 3. Haec", "epistula-i-ioannis:5:3"),
        ("collato 1ae. Cor. XII, 27. persuadet", "epistula-i-ad-corinthios:12:27"),
        ("Cf. 2a. Cor. III, 5. non", "epistula-ii-ad-corinthios:3:5"),
        ("dicitur Isaiae 43. ego", "isaias:caput.43"),
        ("legimus Ezechielis 34. pastor", "ezechiel:caput.34"),
        ("s. Hilarium in Psalmum CXVIII. atque", "psalmi:caput.118"),
    ):
        assert [c.target for c in C.find(text, C.load())] == [target], text
    assert not C.find("s. Thomas 1a 2ae q. CXI. a. 2", C.load())


def test_the_usual_english_abbreviations_of_the_books():
    """« according to that of Ezek. 2 » (Torquemada's English) was no citation, so it stayed plain and its link was refused."""
    for text, target in (
        ("according to that of Ezek. 2: Son of man", "ezechiel:caput.2"),
        ("as in Wisd. 8: she reacheth", "sapientia:caput.8"),
        ("we read in Judg. 6. that", "iudices:caput.6"),
        ("Zeph. 1:14 near", "sophonias:1:14"),
        ("Zech. 9:9 rejoice", "zacharias:9:9"),
        ("Hag. 2 the desired", "aggaeus:caput.2"),
        ("as Mk. 10 says", "marcus:caput.10"),
        ("as Lk. 22 says", "lucas:caput.22"),
        ("1 Sam. 2:6 the Lord", "regum-i:2:6"),
        ("2 Chr. 19 he said", "paralipomenon-ii:caput.19"),
    ):
        assert [c.target for c in C.find(text, C.load())] == [target], text
