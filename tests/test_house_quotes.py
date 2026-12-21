from exscriptor import house


def test_english_marks_already_inside_guillemets_become_single():
    # De convenientia, note 19: the outer « » became “ ” around a “free man” left double
    assert house.english_quotes("«We say “free man” of one who is for his own sake, and not another’s» and “so”") == \
        "“We say ‘free man’ of one who is for his own sake, and not another’s” and “so”"


def test_guillemets_inside_english_quotes_are_the_inner_level():
    """Cano VII, 3 (English): Jerome's words in “ ” hold a psalm in « », and the platform's screen counted two outer
    quotes that do not pair (2026-12-21)."""
    assert house.english_quotes("“do not teach. «I said, You are gods.» Those are gods.” So he.") == \
        "“do not teach. ‘I said, You are gods.’ Those are gods.” So he."
    # a “ the text never closes ends with its paragraph
    assert house.english_quotes("He says “thus.\n\nAnd «so».") == "He says “thus.\n\nAnd “so”."
