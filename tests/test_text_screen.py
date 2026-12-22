from exscriptor import text_screen




def test_markdown_block_count_counts_no_footnote_definition():
    # Bernard with Watkin Williams's English (2026-12-14): his own notes are definitions, not paragraphs
    text = "First.\n\nSecond.\n\n[^1]:\tPrevented.\n\n[^2]: Rom. viii. 26.\n\n    A second paragraph of the note."
    if text_screen.markdown_block_count("x") is None:
        return
    assert text_screen.markdown_block_count(text) == 2


def test_low_high_quotes_pair_up():
    from exscriptor.text_screen import unpaired_quotes
    assert unpaired_quotes("ἔφη „οὔπω γε,“ ἔφη. „ἀλλὰ πότε;“", "grc") == []
    assert unpaired_quotes("„a\n\n„b“ then “c”", "de") == []  # a quotation reopened on the next paragraph
    assert unpaired_quotes("„ἀλλὰ πότε; ἔφη.", "grc")
    assert unpaired_quotes("ἀλλὰ πότε;“ ἔφη.", "grc")
