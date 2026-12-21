"""House style rule 1 on a run of numerals: live, the Leonine's notes would read « Cap. IV, xiii. »."""
import pytest

from exscriptor.house import citation_capitals


@pytest.mark.parametrize("old, new", [
    ("^[Cap. iv, xiii.] constat", "^[Cap. IV, XIII.] constat"),
    ("num. xix et xxiii.]. Et ponit", "num. XIX et XXIII.]. Et ponit"),
    ("^[Cap. XXXII, al. xv.], altiora", "^[Cap. XXXII, al. XV.], altiora"),
    ("cap. xcv-xcvi, circa hoc", "cap. XCV-XCVI, circa hoc"),
    ("lect. viii, ix, x.", "lect. VIII, IX, X."),
])
def test_a_run_of_numerals_is_capitalized_whole(old, new):
    assert citation_capitals(old)[0] == new
    assert citation_capitals(new) == (new, [])


@pytest.mark.parametrize("text", [
    "lib. III, l. 1.]", "cap. XXVII, v. 55.]", "cap. VI, vi verborum", "cap. V, c. 3",
    "x^[Editor's note: the print reads Cap. IV, xiii.; read XII.]",
])
def test_a_line_a_verse_a_word_and_a_quoted_print_stay(text):
    assert citation_capitals(text)[0] == text
