from exscriptor.fix_words import apply_one, main


def test_apply_one_carries_only_the_change_back_to_the_print():
    assert apply_one("conſeſſione", "consessione", "confessione") == "confeſſione"
    assert apply_one("ſeſſione novit", "sessione", "fessione") == "feſſione novit"
    assert apply_one("intelli- gatur", "intelli- gatur", "intelligatur") == "intelligatur"
    assert apply_one("palàm adoro", "palam adoro", "palam adoro") == "palàm adoro"
    assert apply_one("palàmadoro", "palamadoro", "palam adoro") == "palàm adoro"
    assert apply_one("dicitDominus", "dicitDominus", "dicit Dominus") == "dicit Dominus"
    assert apply_one("effe", "effe", "esse") == "eſſe"
    assert apply_one("effe et effectus effe", "effe", "esse", every=True) == "eſſe et effectus eſſe"


def test_refuses_an_ambiguous_row(tmp_path):
    (tmp_path / "diplomatic").mkdir()
    (tmp_path / "diplomatic" / "pg-001.md").write_text("effe et effe")
    (tmp_path / "fixes.tsv").write_text("pg-001\teffe\tesse\tthe print reads esse\n")
    assert main([str(tmp_path), str(tmp_path / "fixes.tsv"), "--apply"]) == 1
    assert (tmp_path / "diplomatic" / "pg-001.md").read_text() == "effe et effe"
