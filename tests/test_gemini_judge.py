from exscriptor import gemini_judge as g


def test_parse_keeps_answered_known_forms_only():
    text = "abacti\tgenuine\t\trare participle\nxyz\tgenuine\t\t\nferam\tbogus\t\t\ncaelum\tmisread\tcoelum\tspelling\n"
    got = g.parse(text, ["abacti", "feram", "caelum"])
    assert got == {"abacti": ("genuine", "", "rare participle"), "caelum": ("misread", "coelum", "spelling")}


def test_settle_splits_unsure_and_fixes(tmp_path):
    (tmp_path / "tmp").mkdir()
    (tmp_path / "runs" / "judge").mkdir(parents=True)
    (tmp_path / "tmp" / "unknown.tsv").write_text(
        "form\tcount\thint\tcontext\na\t1\t\tc1\nb\t1\t'b' is a word\tc2\nc\t2\t\tc3\nd\t1\t\tc4\n")
    (tmp_path / "runs" / "judge" / "answers.tsv").write_text(
        "a\tgenuine\t\tok\nb\tgenuine\t\tok\nc\tmisread\tcc\tbad\n")
    g.settle(tmp_path)
    assert (tmp_path / "lexicon-verdicts.tsv").read_text() == "a\tgenuine\t\tok\nc\tmisread\tcc\tbad\n"
    assert "b\t1\t'b' is a word" in (tmp_path / "tmp" / "unsure.tsv").read_text()
    assert (tmp_path / "tmp" / "to-fix.tsv").read_text().endswith("c\tmisread\tcc\tbad\n")
