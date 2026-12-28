"""The translation gate: per-pair defects a reader should never have to find.

Each case is a class an escape showed (2026-12-06 whiteboard; BACKLOG Scotus repair, Poinsot
De anima): English left in Latin, a leaked prompt prefix, an invented or changed paragraph
number, a stray numeral, a block cut off."""
from exscriptor import preflight as pf

LA = ["**1.** Quaeritur utrum Deus sit. Et videtur quod non, quia contraria se invicem destruunt, "
      "ut dicitur in libro II Physicorum, cap. 3.",
      "Sed contra est quod dicitur Exod. 3, 14: Ego sum qui sum. Respondeo dicendum quod Deum esse "
      "quinque viis probari potest, quarum prima et manifestior est quae sumitur ex parte motus."]
EN = ["**1.** It is asked whether God exists. And it seems that he does not, because contraries "
      "destroy one another, as is said in Physics II, ch. 3.",
      "On the contrary, it is said in Exodus 3:14: I am who am. I answer that the existence of God "
      "can be proved in five ways, of which the first and more manifest is taken from motion."]


def m(en):
    return {"works": [{"original_language": "la", "sections": [{"section_key": "q1", "texts": [
        {"language": "la", "content": "\n\n".join(LA)}, {"language": "en", "content": "\n\n".join(en)}]}]}]}


def found(en):
    return pf.gate_translation(m(en))


def test_a_faithful_pair_is_silent():
    assert found(EN) == []


def test_latin_left_in_the_translation():
    assert any("Latin" in f for f in found([EN[0], LA[1]]))


def test_a_leaked_prefix():
    assert any("prefix" in f for f in found([EN[0], "LATIN: " + EN[1]]))


def test_a_changed_or_invented_paragraph_number():
    assert any("paragraph number" in f for f in found(["**2.**" + EN[0][5:], EN[1]]))
    assert any("paragraph number" in f for f in found([EN[0], "125. " + EN[1]]))


def test_a_numeral_the_source_does_not_have():
    assert any("numeral" in f for f in found([EN[0], EN[1].replace("five ways", "five 10 ways")]))


def test_a_block_cut_off():
    assert any("cut off" in f for f in found([EN[0], EN[1][:120].rsplit(" ", 1)[0]]))


def test_a_footnote_marker_after_the_stop_is_not_a_cut():
    assert found([EN[0], EN[1] + "¹"]) == []
    assert found([EN[0], EN[1][:-1] + '.’" 2']) == []
    assert any("cut off" in f for f in found([EN[0], EN[1][:-1] + "¹"]))


def test_a_number_named_by_a_label_or_escaped_is_kept():
    assert found([EN[0].replace("**1.** It", "*Objection 1.* It"), EN[1]]) == []
    assert found([EN[0].replace("**1.**", "1\\."), EN[1]]) == []
    assert any("paragraph number" in f for f in found([EN[0].replace("**1.** It", "*Objection 2.* It"), EN[1]]))


def test_the_works_original_is_not_judged_as_a_translation_of_its_latin():
    mm = m([EN[0], EN[1][:120].rsplit(" ", 1)[0]])
    mm["works"][0]["original_language"] = "en"
    assert pf.gate_translation(mm) == []


def test_a_critical_apparatus_quotes_latin_and_is_not_flagged():
    app = "^[Apparatus: 13 Filii] est add. LNRTVW. 15 est] om. BCMPR. 16 est] om. T. ergo] igitur BCMV, om. T. 3 esse trp. quod et sed ut enim autem vel"
    assert not any("Latin" in f for f in found([EN[0], app]))


def test_the_ratchet_keys_a_finding_by_section_and_kind():
    k = pf._ratchet_key("translation", "q1 [en] block 7: still in Latin (9 of 40 words ...): 'Sed contra'")
    assert k == ("q1 [en]: still in Latin", 1)


def test_the_ratchet_keys_a_seam_by_section_and_kind_not_by_its_quoted_words():
    """A misread fixed inside a seam's quoted first words leaves the seam pre-existing."""
    before = pf._ratchet_key("seams", "section-10801 [la] block 18: LOWER-START: 'ergo neque etiam forma intentionalalis'")
    after = pf._ratchet_key("seams", "section-10801 [la] block 17: LOWER-START: 'ergo neque etiam forma intentionalis'")
    assert before == after == ("section-10801 [la]: LOWER-START", 1)


def test_a_bold_number_does_not_unpair_the_italics_after_it():
    """The live audit of 2026-12-28 called eight English paragraphs on *esse* « still in Latin »: the bold number's
    stars paired with the italics', so the English went and the terms stayed."""
    block = "**XVII.** The third reason is that things in one genus differ in *esse*, as the *esse* of a horse is one thing and " \
            "the *esse* of a man another, and the *esse* of this man is one, and in God *esse* and essence do not differ, nor *esse* and act."
    assert pf.latin_share(block)[0] == 0
    assert pf.latin_share("**XVII.** Tertia ratio est quod ea quae sunt in genere non differunt.")[0] >= 4
