from exscriptor import expand, house


def test_a_word_split_inside_italics_or_before_a_layer_line_is_not_respelled_alone():
    # Salmanticenses t3 pp. 750-751: « tempora-* ‖ *liter » came out « litter »
    rows = house.read_map(house.default_map())
    prev = "ideo dicuntur tempora-*\n<<<END CAIETANUS>>>\n\n<!-- notes: joins-next: hyphen -->"
    nxt = "<<<CAIETANUS>>>\n*liter accepisse.*"
    assert expand.seam_tail(prev) == "tempora" and expand.seam_head(nxt) == "liter"
    res = expand.expand_text(nxt, "pg-751", rules=[], decisions=[], lexicon=None,
                             keep_uv=True, prev_tail="tempora", spelling=rows)
    assert "*liter accepisse" in res.text
