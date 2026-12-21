import json
from collections import Counter

from exscriptor import check_markers as cm
from exscriptor import page_gate as g
from exscriptor import preflight

NOTE = "\n\n<!-- notes: catchword: none; joins-next: space -->\n"


def page(body):
    return body + NOTE


def test_a_word_written_twice_at_a_page_break():
    # Salmanticenses t3 pp. 6, 18, 338; t4 p. 13
    for last, first in [("lib. 5 contra", "contra Arrianos"), ("ut a causa:", "causa: ergo"),
                        ("ab intrinseco,\n<<<END THOMAS>>>", "<<<THOMAS>>>\n\nseco, extensum"),
                        ("quod in-", "intellectualibus, et"),
                        # catchwords of several words or with a number: 46 sites of eleven works, 2026-12-21
                        ("resolvitur.\n\n**§ XIII.**", "**§ XIII.**\n\n*Ex dictis*"), ("dictum est.\n\nObiic. 2.", "Obiic. 2. Spiritus"),
                        ("audiamus manentes in ecclesia", "in ecclesia Petri")]:
        assert g.seam_double(page(last), page(first)), (last, first)
    for last, first in [("velit quid-", "quid Deus"), ("intelli-", "gitur ergo"), ("II", "II dicit"),
                        ("ergo a", "a quo"), ("lib. 2. cap. 3.", "cap. 4. dicit"), ("dicitur *contra* ^[⟦M⟧ contra.]", "Arrianos")]:
        assert g.seam_double(page(last), page(first)) is None, (last, first)


def test_preflight_refuses_the_pair_without_a_catchword_note(tmp_path):
    (tmp_path / "work.json").write_text(json.dumps({"page_files": {"dir": "d"}}))
    (tmp_path / "d").mkdir()
    (tmp_path / "d" / "pg-006.md").write_text(page("lib. 5 contra"))
    (tmp_path / "d" / "pg-007.md").write_text(page("contra Arrianos"))
    assert [x.split(":")[0] for x in preflight.gate_catchword(tmp_path)] == ["pg-006"]
    (tmp_path / "d" / "pg-007.md").rename(tmp_path / "d" / "pg-009.md")  # not the next page
    assert preflight.gate_catchword(tmp_path) == []


def test_a_note_splitting_a_word():
    freq = Counter({"logicalis": 3, "logica": 40, "lis": 1, "de": 100, "prima": 9})
    assert g.note_splits("res logica^[⟦M⟧ [a] b.] lis est", freq)
    assert g.note_splits("de ^[1. x.] prima", freq) == []


def test_italic_reopened_at_a_line_hyphen_is_one_word():
    assert g.repair(page("*Ordinis Prae-* *dicatorum.*"))[0].startswith("*Ordinis Praedicatorum.*")


def test_numbered_italic_run_is_balanced():
    assert cm.markup_issues("*1 Cur quia. 2 Cur quid.*", "p", True) == []
    assert cm.markup_issues("*9 Ad primam.", "p", True) == []
