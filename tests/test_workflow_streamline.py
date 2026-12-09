"""Tests for the workflow streamlining levers:
- offline text_screen parity (stray_star, unpaired_quotes, spaced_punctuation, split_word, markdown blocks)
- page_gate shift-left repair/checks (glued bold numerals, stray stars, body-tail catchword/signature, bare list line)
- gemini_batch_translate.gate_block shift-left checks
- alignment pair-hash carry-over across 1-block edits and dispose --drop-stale
"""
from __future__ import annotations

import json
from pathlib import Path
from typer.testing import CliRunner

from exscriptor import alignment, gemini_batch_translate as gbt, page_gate, preflight, text_screen


def test_text_screen_catches_platform_defect_classes():
    assert text_screen.stray_stars("*lib. 1.*alii dicunt", "la")
    assert text_screen.stray_stars("**366.**Pro solutione", "la")
    assert not text_screen.stray_stars("**366.** Pro solutione *lib. 1.* alii", "la")
    assert text_screen.unpaired_quotes("He says: “God is good.", "en")
    assert not text_screen.unpaired_quotes("He says: “God is good.”", "en")
    assert not text_screen.unpaired_quotes("Dicit: «Deus est bonus.", "la")  # Latin exempt
    assert text_screen.spaced_punctuation("Reply ; because", "en")
    assert text_screen.split_words("The Apos- tles preached.", "en")
    assert not text_screen.split_words("pre- and post-Tridentine", "en")


def test_page_gate_repairs_glued_bold_and_flags_late_barbieri_defects():
    raw = "**366.**Pro solutione quaestionis.\n<!-- notes: joins-next: para -->\n"
    repaired, _ = page_gate.repair(raw)
    assert "**366.** Pro solutione" in repaired
    assert not page_gate.check(repaired)

    # Glued italic stray star
    star_page = "Doct. *d.40.q.1.*alii affirmant.\n<!-- notes: joins-next: para -->\n"
    assert any("stray asterisk" in p for p in page_gate.check(star_page))

    # Body-tail signature & catchword leak
    sig_page = "Conclusio vera est.\n\nR 2 occasio\n<!-- notes: catchword: occasio; signature: R 2; joins-next: space -->\n"
    probs = page_gate.check(sig_page)
    assert any("catchword" in p or "signature" in p for p in probs)

    # Mid-paragraph bare ordered-list line
    list_page = "**79.** Ut perstringamus.\n1. Suppon. quod titulus.\n<!-- notes: joins-next: para -->\n"
    assert any("HTML list" in p for p in page_gate.check(list_page))


def test_translator_gate_block_shift_left():
    assert any("paragraph numeral" in w for w in gbt.gate_block(
        "**45.** Secundo probatur.", "Secondly it is proved."
    ))
    assert any("stray_star" in w for w in gbt.gate_block(
        "**12.** S. Bon. *lib. 1.* docet.", "**12.** St. Bon. *lib. 1.*teaches."
    ))
    assert any("unpaired_quotes" in w for w in gbt.gate_block(
        "Dicit: “Deus est lux.”", "He says: “God is light."
    ))
    assert any("cut off" in w for w in gbt.gate_block(
        "**19.** Ratio est, quia voluntas divina non potest velle malum culpae ut sic in creatura rationali.",
        "**19.** The reason is that the divine will cannot will the evil of sin as such in a rational",
    ))
    assert gbt.gate_block(
        "**45.** Secundo probatur, quia Deus est bonus.",
        "**45.** Secondly it is proved, because God is good.",
    ) == []


def test_alignment_pair_hash_preserves_unchanged_blocks_and_drop_stale(tmp_path):
    la_blocks = [f"**{i}.** Paragraphus {i} de theologia scholastica." for i in range(1, 21)]
    en_blocks = [f"**{i}.** Paragraph {i} on scholastic theology." for i in range(1, 21)]
    m = {"works": [{"slug": "w", "sections": [{"section_key": "s1", "texts": [
        {"language": "la", "role": "transcription", "content": "\n\n".join(la_blocks)},
        {"language": "en", "role": "translation", "content": "\n\n".join(en_blocks)},
    ]}]}]}
    mp = tmp_path / "m.json"
    rp = tmp_path / "align.json"
    mp.write_text(json.dumps(m))
    runner = CliRunner()
    assert runner.invoke(alignment.app, ["screen", str(mp), "--target", "en", "--report", str(rp)]).exit_code == 0

    rep = json.loads(rp.read_text())
    flags = rep["sections"]["s1"]["flags"]
    assert len(flags) >= 2
    # Dispose all flagged pairs
    disps = {}
    for idx_n, f in enumerate(flags, 1):
        i = f["index"]
        k = alignment.pair_key("s1", i, la_blocks[i - 1], en_blocks[i - 1])
        disps[k] = {"verdict": "aligned", "note": f"Verified paragraph number {i} matches scholastic argument {idx_n}."}
    dp = tmp_path / "d.json"
    dp.write_text(json.dumps(disps))
    assert runner.invoke(alignment.app, ["dispose", str(mp), "--report", str(rp), "--dispositions", str(dp)]).exit_code == 0

    # Edit ONLY the first flagged block in English
    edited_i = flags[0]["index"]
    en_blocks[edited_i - 1] += " Revised wording."
    m["works"][0]["sections"][0]["texts"][1]["content"] = "\n\n".join(en_blocks)
    mp.write_text(json.dumps(m))
    assert runner.invoke(alignment.app, ["screen", str(mp), "--target", "en", "--report", str(rp)]).exit_code == 0
    rep2 = json.loads(rp.read_text())
    flags2 = rep2["sections"]["s1"]["flags"]
    by_idx = {f["index"]: f for f in flags2}
    assert by_idx[edited_i]["disposition"] is None
    for f in flags[1:]:
        assert by_idx[f["index"]]["disposition"] is not None

    # Test --drop-stale ignores stale keys while merging valid ones
    new_k = alignment.pair_key("s1", edited_i, la_blocks[edited_i - 1], en_blocks[edited_i - 1])
    dp2 = tmp_path / "d2.json"
    dp2.write_text(json.dumps({
        "s1#1@deadbeef00": {"verdict": "aligned", "note": "Stale key from an earlier revision of block one."},
        new_k: {"verdict": "aligned", "note": f"Re-verified edited paragraph number {edited_i} after wording fix."},
    }))
    r_ds = runner.invoke(alignment.app, ["dispose", str(mp), "--report", str(rp), "--dispositions", str(dp2), "--drop-stale"])
    assert r_ds.exit_code == 0, r_ds.output
    assert "1 stale key(s) dropped" in r_ds.output
    assert runner.invoke(alignment.app, ["check", str(mp), "--report", str(rp)]).exit_code == 0


def test_preflight_parity_catches_markdown_list_block_mismatch():
    m = {"works": [{"slug": "w", "sections": [{"section_key": "s1", "texts": [
        {"language": "la", "role": "transcription", "content": "**79.** Primus.\n1. Suppon. hoc.\n\nSecundus."},
        {"language": "en", "role": "translation", "content": "**79.** First. 1. Suppose this.\n\nSecond."},
    ]}]}]}
    assert any("markdown blocks differ" in x for x in preflight.gate_parity(m))
