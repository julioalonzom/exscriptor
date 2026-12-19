from exscriptor import house


def test_labelled_and_bracketed_editors_notes_quote_the_print():
    # Scotus Academicus labels its notes « N. »; Cajetan, Alvarez and the Summa set [Editor's note: …]
    # inside a print's footnote. Both quote the print, so the spelling list leaves them alone.
    rows = house.read_map(house.default_map())
    text = ("Sic Isaiae 66.^[N. Editor's note: the print reads \"Ieremiae 66\" (Coelum sedes mea).]: *Coelum sedes*"
            "^[*Matth.* 25. [Editor's note: the print reads tanquam [[Matth. 26|x]].] tanquam] nunquam")
    assert house.apply_spelling(text, rows)[0] == (
        "Sic Isaiae 66.^[N. Editor's note: the print reads \"Ieremiae 66\" (Coelum sedes mea).]: *Caelum sedes*"
        "^[*Matth.* 25. [Editor's note: the print reads tanquam [[Matth. 26|x]].] tamquam] numquam")
