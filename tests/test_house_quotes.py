from exscriptor import house


def test_english_marks_already_inside_guillemets_become_single():
    # De convenientia, note 19: the outer « » became “ ” around a “free man” left double
    assert house.english_quotes("«We say “free man” of one who is for his own sake, and not another’s» and “so”") == \
        "“We say ‘free man’ of one who is for his own sake, and not another’s” and “so”"
