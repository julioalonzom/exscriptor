import json
import shutil

from typer.testing import CliRunner

from exscriptor import page_gate as g

PAGE = ("**QVÆSTIO XXVII.**\n\n**De proceſſione diuinarum perſonarum.**\n\n"
        "HActenus D. Thom. *de vnitate essentiæ* egit, nunc de proceſſione.\n\n"
        "<!-- notes: footnotes: 0; catchword: none; joins-next: para -->\n")


def test_repair():
    text, n = g.repair("```markdown\nvel湯excellenter *a\nb* c\n\n\n\nd\n<!-- catchword: x -->\n```")
    assert n == 1
    assert text == "vel excellenter *a*\n*b* c\n\nd\n<!-- notes: catchword: x -->\n"


def test_repair_paragraphs_and_comment():
    got, _ = g.repair("**SVMMA TEXTVS.**\n\n*PRima concluſio.*\n*Secunda concluſio.*\nfun-<!-- notes: joins-next: hyphen -->\n")
    assert got == "**SVMMA TEXTVS.**\n\n*PRima concluſio.*\n\n*Secunda concluſio.*\nfun-\n<!-- notes: joins-next: hyphen -->\n"
    assert g.repair("*Vrina eſt ſana, et*\n*neque e conuerſo*")[0] == "*Vrina eſt ſana, et*\n*neque e conuerſo*"


def test_check_passes_and_refuses():
    assert g.check(g.repair(PAGE)[0], title_after=r"QVÆSTIO [IVXL]+\.") == []
    bad = PAGE.replace("**De proceſſione diuinarum perſonarum.**", "*De proceſſione diuinarum perſonarum.*")
    assert any("not one bold line" in p for p in g.check(bad, title_after=r"QVÆSTIO [IVXL]+\."))
    assert any("joins-next" in p for p in g.check(PAGE.replace("joins-next: para", "x")))
    assert any("another script" in p for p in g.check(PAGE.replace("egit", "eg湯湯it")))
    assert any("never closed" in p for p in g.check("<<<Q26>>>\nx\n" + PAGE))
    assert g.check("<<<Q26>>>\nx\n<<<END Q26>>>\n" + PAGE) == []
    long = PAGE.replace("nunc de proceſſione.", "nunc de proceſſione" + " et alia" * 100 + ".")
    assert g.check(long, ocr_words=215) == []
    assert any("OCR layer" in p for p in g.check(long, ocr_words=900))


def test_split_words():
    assert g.split_words("ea diſtin-ctio est, non-ens", {"distinctio", "ens"}) == [
        "line 1: 'diſtin-ctio' is a word broken at a line end in the print: write it whole, 'diſtinctio'"]


def test_check_promotes_passing_pages_only(tmp_path):
    (tmp_path / "work.json").write_text(json.dumps({"page_files": {"dir": "diplomatic"}, "margins": "none"}))
    run = tmp_path / "runs" / "read"
    run.mkdir(parents=True)
    (run / "pg-001.md").write_text(PAGE)
    (run / "pg-002.md").write_text(PAGE.replace("<!-- notes: footnotes: 0; catchword: none; joins-next: para -->\n", ""))
    r = CliRunner().invoke(g.app, ["check", str(tmp_path), "--pages", "1-2", "--promote"])
    assert r.exit_code == 1, r.output
    assert (tmp_path / "diplomatic" / "pg-001.md").read_text() == PAGE
    assert not (tmp_path / "diplomatic" / "pg-002.md").exists()
    assert json.loads((run / "gate.json").read_text())["1"] == []


def test_repair_titles_and_split_words():
    got, _ = g.repair("**ARTICVLVS TERTIVS.**\n\n***Vtrum ſint quinque notiones.***\n\nea diſtin-ctio est, non-ens, fun-\n",
                      r"ARTICVLVS [^*]+", {"distinctio", "ens", "fundamentum"})
    assert got == "**ARTICVLVS TERTIVS.**\n\n**Vtrum ſint quinque notiones.**\n\nea diſtinctio est, non-ens, fun-\n"


def test_repair_mechanical_reader_artifacts():
    raw = (
        "Et carẽ-\ntibus in- viſibilibus atq\u0301; aliis ^[71 Vid. c. 2.]\n\n"
        "Sequens fun-\n"
        "<!-- notes: catchword: fun-; joins-next: hyphen -->\n"
    )
    got, _ = g.repair(raw, vocab={"carentibus", "inuisibilibus"})
    assert "carẽtibus" in got
    assert "inviſibilibus" in got
    assert "atq;" in got and "\u0301" not in got
    assert "aliis^[71. Vid. c. 2.]" in got
    # Page-final hyphen before the comment stays untouched.
    assert "Sequens fun-\n<!-- notes:" in got


def test_strip_duplicate_catchword_across_pages(tmp_path):
    p1 = ("... vt poffit conuenire.\n\n"
          "<!-- notes: footnotes: 0; catchword: nire; joins-next: space -->\n")
    p2 = ("nire autem hoc modo probatur.\n\n"
          "<!-- notes: footnotes: 0; catchword: none; joins-next: para -->\n")
    cleaned, caught = g.strip_duplicate_catchword(p1, p2)
    assert caught == "nire"
    assert cleaned.startswith("autem hoc modo")
    # When previous page ended with a hyphen, do not strip the continuation on the next page.
    p1_hyph = ("... vt poffit conue-\n\n"
               "<!-- notes: footnotes: 0; catchword: nire; joins-next: hyphen -->\n")
    unchanged, caught2 = g.strip_duplicate_catchword(p1_hyph, p2)
    assert caught2 is None and unchanged == p2
    # End-to-end check_cmd promotes with duplicate catchword stripped and logs it.
    (tmp_path / "work.json").write_text(json.dumps({"page_files": {"dir": "diplomatic"}, "margins": "none"}))
    run = tmp_path / "runs" / "read"
    run.mkdir(parents=True)
    (run / "pg-001.md").write_text(p1)
    (run / "pg-002.md").write_text(p2)
    r = CliRunner().invoke(g.app, ["check", str(tmp_path), "--pages", "1-2", "--promote"])
    assert r.exit_code == 0, r.output
    assert (tmp_path / "diplomatic" / "pg-002.md").read_text().startswith("autem hoc modo")
    rep = [json.loads(l) for l in (run / "repairs.jsonl").read_text().splitlines()]
    assert rep == [{"page": 2, "duplicate_catchword_stripped": "nire"}]


def test_gemini_38_reread_refuses_implicit_off_before_moving_page(tmp_path, monkeypatch):
    import pytest
    from exscriptor import gemini_batch_run
    (tmp_path / "work.json").write_text(json.dumps({"page_files": {"scans": "pages"}}))
    run = tmp_path / "runs" / "read"
    run.mkdir(parents=True)
    (run / "gate.json").write_text(json.dumps({"1": ["bad markup"]}))
    page = run / "pg-001.md"
    page.write_text("draft")
    prompt = tmp_path / "prompt.txt"
    prompt.write_text("read")
    monkeypatch.setattr(gemini_batch_run, "call", lambda *a, **k: pytest.fail("must refuse before network"))
    with pytest.raises(ValueError, match="3.8.*low"):
        g.reread(tmp_path, prompt, "models/gemini-3.8-flash")
    assert page.read_text() == "draft"


def test_gemini_38_reread_requires_explicit_output_cap(tmp_path):
    (tmp_path / "work.json").write_text(json.dumps({"page_files": {"scans": "pages"}}))
    run = tmp_path / "runs" / "read"
    run.mkdir(parents=True)
    (run / "gate.json").write_text("{}")
    prompt = tmp_path / "prompt.txt"
    prompt.write_text("read")
    g.reread(tmp_path, prompt, "models/gemini-3.8-flash", thinking="low")
    assert json.loads((run / "escalate.json").read_text()) == {}


def test_reread_sends_low_and_records_thinking_tokens(tmp_path, monkeypatch):
    from exscriptor import gemini_batch_run
    (tmp_path / "work.json").write_text(json.dumps({"page_files": {"scans": "pages"}}))
    images = tmp_path / "pages"
    images.mkdir()
    (images / "pg-001.jpg").write_bytes(b"jpeg")
    run = tmp_path / "runs" / "read"
    run.mkdir(parents=True)
    (run / "gate.json").write_text(json.dumps({"1": ["bad markup"]}))
    (run / "pg-001.md").write_text("draft")
    prompt = tmp_path / "prompt.txt"
    prompt.write_text("read")
    def fake_call(path, req, **kwargs):
        assert req["generationConfig"]["thinkingConfig"] == {"thinkingLevel": "low"}
        assert req["generationConfig"]["maxOutputTokens"] == 32000
        return {"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": "new"}]}}],
                "usageMetadata": {"promptTokenCount": 10, "candidatesTokenCount": 5, "thoughtsTokenCount": 17}}
    monkeypatch.setattr(gemini_batch_run, "call", fake_call)
    g.reread(tmp_path, prompt, "models/gemini-3.8-flash", thinking="low")
    assert json.loads((run / "usage.jsonl").read_text())["thoughts_tokens"] == 17


def test_reread_records_usage_for_unfinished_response(tmp_path, monkeypatch):
    from exscriptor import gemini_batch_run
    (tmp_path / "work.json").write_text(json.dumps({"page_files": {"scans": "pages"}}))
    images = tmp_path / "pages"
    images.mkdir()
    (images / "pg-001.jpg").write_bytes(b"jpeg")
    run = tmp_path / "runs" / "read"
    run.mkdir(parents=True)
    (run / "gate.json").write_text(json.dumps({"1": ["bad markup"]}))
    (run / "pg-001.md").write_text("draft")
    prompt = tmp_path / "prompt.txt"
    prompt.write_text("read")
    monkeypatch.setattr(gemini_batch_run, "call", lambda *a, **k: {
        "candidates": [{"finishReason": "MAX_TOKENS"}],
        "usageMetadata": {"promptTokenCount": 10, "candidatesTokenCount": 5, "thoughtsTokenCount": 17}})
    g.reread(tmp_path, prompt, "models/gemini-3.8-flash", thinking="low")
    row = json.loads((run / "usage.jsonl").read_text())
    assert (row["finish"], row["thoughts_tokens"]) == ("MAX_TOKENS", 17)
    assert not (run / "pg-001.md").exists()


def test_repair_old_print_quotations_and_wraps():
    # Billuart 1754: the low mark opens a quotation and repeats at every printed line it covers
    raw = ("dicit: „ Non cogit\n„ Deus in medium, pec-\n„ cata confiteri. ” Et\n„ ibid. alia.\n\n"
           "Synodus , inquit : Prob. 2⁰. Dico 2ᵒ. loco ✠ Sigilli. Tertio 3°.\n\n"
           "**ARTICULUS I.**\n***Quid ſit Indulgentia?***\n\n"
           "**A**ccipitur ſic.\n<!-- notes: catchword: none; joins-next: none -->\n")
    got, _ = g.repair(raw)
    assert got.startswith("dicit: “Non cogit Deus in medium, peccata confiteri.” Et “ibid. alia.\n\n")
    assert "Synodus, inquit: Prob. 2º. Dico 2º. loco ✠ Sigilli. Tertio 3º." in got
    assert "**ARTICULUS I.**\n\n*Quid ſit Indulgentia?*" in got
    assert "\n\nAccipitur ſic." in got and "joins-next: para" in got
    assert g.check(got) == []
    # a page that opens inside the previous page's quotation drops its repeated mark
    assert not g.open_quote(got) and g.open_quote("Et “ibid. alia,\n<!-- notes: joins-next: space -->")
    nxt, _ = g.repair("„ more, quo concutiuntur. ” Atqui.\n<!-- notes: joins-next: para -->\n", quote_open=True)
    assert nxt.startswith("more, quo concutiuntur.” Atqui.")
    # guillemets nest the low marks and are kept; a « line after a sentence end is a new line
    assert g.repair("«a “b” c» d.\n« Nova.")[0] == "«a “b” c» d.\n« Nova."


def test_repair_reflows_a_hard_wrapped_page():
    raw = ("Conf. utrumque Conc. agnoſcit in hoc Sacra-\nmento formam, quæ ſunt verba\nSacerdotis : Forma "
           "autem ſupponit\nmateriam, cum qua tamquam\ncum parte eſſentiali.\n\n**DISSERTATIO II.**\n\n"
           "Reſpondent Scotiſtæ inter plura\nalia, laudata Concilia.\n<!-- notes: joins-next: para -->\n")
    got, _ = g.repair(raw)
    assert got.startswith("Conf. utrumque Conc. agnoſcit in hoc Sacramento formam, quæ ſunt verba Sacerdotis: "
                          "Forma autem ſupponit materiam, cum qua tamquam cum parte eſſentiali.\n\n**DISSERTATIO II.**")
    assert "Reſpondent Scotiſtæ inter plura alia, laudata Concilia." in got



def test_margins_are_declared_and_counted():
    page = PAGE.replace("egit,", "egit,^[⟦M⟧ *q. 2.*]").replace("footnotes: 0;", "footnotes: 0; margins: 1;")
    assert g.check(page, margins={"note"}) == []
    # Molina pg-081: a doubt in the comment that names the tag is not a margin
    assert g.check(page.replace("margins: 1;", "margins: 1; uncertainties: the ⟦M⟧ anchor;"), margins={"note"}) == []
    dropped = page.replace("^[⟦M⟧ *q. 2.*]", "")
    assert any("margins: 1, the page has 0" in p for p in g.check(dropped, margins={"note"}))
    assert any("no « margins: N »" in p for p in g.check(PAGE, margins={"note"}))
    assert any("no margins" in p for p in g.check(page, margins="none"))
    assert g.check(PAGE, margins="none") == []
    rubric = page.replace("⟦M⟧ *q. 2.*", "⟦M⟧⟦R⟧ De processione.")
    assert any("no rubric" in p for p in g.check(rubric, margins={"note"}))
    assert g.check(rubric, margins={"rubric", "note"}) == []
    assert g.margin_spec({"margins": ["rubric"]}) == {"rubric"}
    for bad in ({}, {"margins": "footnotes"}, {"margins": []}):
        try:
            g.margin_spec(bad)
        except Exception as e:
            assert "scouting declares" in str(e)
        else:
            raise AssertionError(bad)


def test_printers_asterisk_ornament_is_not_a_foreign_script():
    assert not any("another script" in p for p in g.check(PAGE.replace("egit", "egit ✳")))


def test_check_refuses_html_tags():
    assert any("HTML" in p for p in g.check(PAGE.replace("nunc", '<span style="font-variant: small-caps">nunc</span>')))
    assert any("HTML" in p for p in g.check(PAGE.replace("nunc", "N<small>UNC</small>")))
    assert not any("HTML" in p for p in g.check(PAGE.replace("nunc", "x < y et y > z")))


def _withheld_run(tmp_path, attempts):
    """A read run where page 1 came back RECITATION `attempts` times and has no reading."""
    (tmp_path / "work.json").write_text(json.dumps({"page_files": {"scans": "pages"}}))
    (tmp_path / "pages").mkdir()
    (tmp_path / "pages" / "pg-001.jpg").write_bytes(b"jpeg")
    run = tmp_path / "runs" / "read"
    run.mkdir(parents=True)
    (run / "usage.jsonl").write_text((json.dumps({"page": 1, "finish": "RECITATION"}) + "\n") * attempts)
    prompt = tmp_path / "prompt.txt"
    prompt.write_text("read")
    return run, prompt


def test_check_says_why_a_withheld_page_has_no_reading_and_what_is_next(tmp_path):
    run, _ = _withheld_run(tmp_path, 1)
    r = CliRunner().invoke(g.app, ["check", str(tmp_path), "--pages", "1"])
    assert r.exit_code == 1
    assert "RECITATION" in r.output and "reread" in r.output
    (run / "usage.jsonl").write_text((json.dumps({"page": 1, "finish": "RECITATION"}) + "\n") * 2)
    r = CliRunner().invoke(g.app, ["check", str(tmp_path), "--pages", "1"])
    assert "another reader" in r.output and "reread" not in r.output


def test_reread_tries_a_withheld_page_once_more(tmp_path, monkeypatch):
    from exscriptor import gemini_batch_run
    run, prompt = _withheld_run(tmp_path, 1)
    CliRunner().invoke(g.app, ["check", str(tmp_path), "--pages", "1"])
    monkeypatch.setattr(gemini_batch_run, "call", lambda *a, **k: {
        "candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": "lectio"}]}}], "usageMetadata": {}})
    g.reread(tmp_path, prompt, "models/m")
    assert (run / "pg-001.md").read_text() == "lectio\n"


def test_reread_escalates_a_page_withheld_twice_without_a_paid_call(tmp_path, monkeypatch):
    import pytest
    from exscriptor import gemini_batch_run
    run, prompt = _withheld_run(tmp_path, 2)
    CliRunner().invoke(g.app, ["check", str(tmp_path), "--pages", "1"])
    monkeypatch.setattr(gemini_batch_run, "call", lambda *a, **k: pytest.fail("a third request is grinding"))
    g.reread(tmp_path, prompt, "models/m")
    assert list(json.loads((run / "escalate.json").read_text())) == ["1"]


def test_repair_spaces_a_tight_stop():
    got, _ = g.repair("eſſemus,nec operari.Idcoq;vt abiiciatur(ait)& q.d. 1,000 art.2.de i.e. a:b\n<!-- notes: joins-next:para -->\n")
    assert got.startswith("eſſemus, nec operari. Idcoq; vt abiiciatur (ait)& q.d. 1,000 art. 2. de i.e. a: b\n")
    assert "joins-next:para" in got
    link = "vt [dicit](aquinas-in-primam:pars.I/quaestio.60/articulus.1) Thomas\n"
    assert g.repair(link)[0] == link


def test_repair_drops_an_accent_set_one_letter_late_before_the_enclitic():
    got, _ = g.repair("genuinuḿq; cæteriśq; id́q; liberuḿque diuerſéq; quòd Pośnaniæ\n<!-- notes: joins-next:para -->\n")
    assert got.startswith("genuinumq; cæterisq; idq; liberumque diuerſéq; quòd Pośnaniæ\n")


def test_repair_writes_ij_for_a_y_only_where_that_is_a_known_word():
    vocab = {"subiicio", "subycio", "abiiciat", "mysterium", "moyses"}       # the page's own ſubycio is in it
    got, _ = g.repair("ſubycio abyciat myſterium Moyſes ydea\n<!-- notes: joins-next:para -->\n", vocab=vocab)
    assert got.startswith("ſubijcio abijciat myſterium Moyſes ydea\n")
