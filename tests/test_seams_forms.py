from exscriptor import seams as s


def kinds(text):
    return [k for _, k, _ in s.seam_violations(text)]


def test_quote_labels_and_roman_note_ends_are_not_cuts():
    # Scotus Academicus quotations open lower-case after « inquit. »; Merkelbach's « **3°** *in » labels
    assert kinds("Ait Augustinus.\n\n> hold most firmly and doubt in no way.") == []
    assert kinds("Sequitur.\n\n**3°** *in quantum* ita.") == []
    assert s.note_violations("Ita^[Matth. IX, XII] est. Et^[chapter VI] sic.") == []
    assert s.note_violations("Ita^[raciocinio impropio o de] est.")


def test_cut_at_an_abbreviation_or_inside_a_list_item():
    # live in eight works: « [[Eph.⏎⏎I. 11| » and « Ad Eph.⏎⏎I. 11 »; Salmanticenses « **121.** Neque »
    assert kinds("Ut patet [[Eph.\n\nI. 11|x:1:11]] ubi.") == ["PAIR-SEAM"]
    assert kinds("Propositum Rom. IX, 11; Eph.\n\nI. 11; 2. Tim. I.") == ["PAIR-SEAM"]
    assert kinds("**121.** Neque\n\n**121.** Neque obest.") == ["PAIR-SEAM"]
    assert kinds("**2.** Considerantur. Nam\n\n1. Iuris conceptus est.") == []
    assert kinds("Dicit^[[essentiae], 1960.] esse.\n\nSequitur.") == []
