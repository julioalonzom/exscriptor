"""Tests for exscriptor.spotcheck: hash-seeded blind sampling, anti-gaming checks, and optical swaps."""
from __future__ import annotations

import json
from pathlib import Path
from typer.testing import CliRunner

from exscriptor import spotcheck as sc


def _make_work(tmp_path: Path, n_pages: int = 6) -> Path:
    wd = tmp_path / "work"
    (wd / "edition").mkdir(parents=True)
    (wd / "pages").mkdir(parents=True)
    for i in range(1, n_pages + 1):
        extra = " quod semper fit per gratiam et sine defectu " if i == 3 else " "
        words = [f"verbum{chr(97 + ((i * 7 + j) % 26))}{chr(97 + ((i + j) % 26))}" for j in range(32)]
        text = (
            f"**Caput {i}**\n\n"
            + " ".join(words[:10])
            + extra
            + " ".join(words[10:])
            + ".\n<!-- notes: joins-next: para -->\n"
        )
        (wd / "edition" / f"pg-{i:03d}.md").write_text(text, encoding="utf-8")
        (wd / "pages" / f"pg-{i:03d}.jpg").write_bytes(f"fake-scan-bytes-page-{i}".encode())
    return wd


def _write_clean_readings(wd: Path, *, repeat_locator: bool = False, override: dict | None = None) -> None:
    manifest = json.loads((wd / "spotcheck" / "manifest.json").read_text(encoding="utf-8"))
    lines = []
    for t in manifest["tasks"]:
        text = (t["locator"] + " " + t["expected"]) if repeat_locator else t["expected"]
        row = {
            "id": t["id"],
            "image_sha256": t["image_sha256"],
            "reading": text,
            "reader": "blind-vision-check",
            "confidence": "high",
        }
        if override and t["id"] in override:
            row.update(override[t["id"]])
        lines.append(json.dumps(row, ensure_ascii=False))
    (wd / "spotcheck" / "readings.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_sample_is_hash_seeded_blind_and_targets_optical_traps(tmp_path):
    wd = _make_work(tmp_path, n_pages=6)
    m1 = sc.sample(wd, count=4, words_per_sample=14)
    m2 = sc.sample(wd, count=4, words_per_sample=14)
    assert m1["pages_sha256"] == m2["pages_sha256"]
    assert [(t["page"], t["expected"]) for t in m1["tasks"]] == [(t["page"], t["expected"]) for t in m2["tasks"]]

    # Blind tasks.jsonl must NEVER leak the expected continuation text
    tasks_raw = (wd / "spotcheck" / "tasks.jsonl").read_text(encoding="utf-8")
    blind_rows = [json.loads(l) for l in tasks_raw.splitlines() if l.strip()]
    assert len(blind_rows) == 4
    for bt, mt in zip(blind_rows, m1["tasks"]):
        assert "expected" not in bt
        assert mt["expected"] not in json.dumps(bt)
        assert bt["image_sha256"] == mt["image_sha256"] and bt["image_sha256"] is not None

    # Optical trap on pg-003 (fit/sine) should be detected when pg-003 is sampled
    m_all = sc.sample(wd, count=6, words_per_sample=14)
    assert any(t["kind"] == "optical-trap" for t in m_all["tasks"])


def test_grade_passes_on_matching_blind_reads_and_ignores_orthography_and_repeated_locator(tmp_path):
    wd = _make_work(tmp_path, n_pages=4)
    manifest = sc.sample(wd, count=4, words_per_sample=14)
    # Use long-s and u/v differences + repeated 2-word locator: still 0.0% content WER
    t0 = manifest["tasks"][0]
    ortho_variant = t0["expected"].replace("v", "u").replace("s", "ſ")
    _write_clean_readings(wd, repeat_locator=True, override={t0["id"]: {"reading": t0["locator"] + " " + ortho_variant}})

    r = CliRunner().invoke(sc.app, ["grade", str(wd), "--json"])
    assert r.exit_code == 0, r.output
    rep = json.loads(r.output)
    assert rep["passed"] is True
    assert rep["sampled_wer"] == 0.0
    assert rep["optical_swaps"] == []
    assert (wd / "spotcheck" / "report.json").is_file()


def test_anti_gaming_catches_stale_pages_wrong_image_hash_and_copy_paste(tmp_path):
    wd = _make_work(tmp_path, n_pages=4)
    manifest = sc.sample(wd, count=4, words_per_sample=14)
    _write_clean_readings(wd)
    assert sc.verify(wd)["passed"] is True

    # 1. Wrong image_sha256 -> fails integrity
    _write_clean_readings(wd, override={manifest["tasks"][0]["id"]: {"image_sha256": "0" * 64}})
    rep_img = sc.verify(wd)
    assert not rep_img["passed"] and any("image_sha256 mismatch" in e for e in rep_img["integrity_errors"])

    # 2. Copy-pasted reading from another task -> fails integrity
    _write_clean_readings(wd, override={
        manifest["tasks"][1]["id"]: {"reading": manifest["tasks"][0]["expected"]}
    })
    rep_cp = sc.verify(wd)
    assert not rep_cp["passed"] and any("copy-pasted" in e for e in rep_cp["integrity_errors"])

    # 3. Editing a sampled passage after sampling -> stale spotcheck
    _write_clean_readings(wd)
    task = manifest["tasks"][0]
    p1 = wd / "edition" / task["page"]
    word = task["expected"].split()[3]
    p1.write_text(p1.read_text(encoding="utf-8").replace(word, word + "x"), encoding="utf-8")
    rep_stale = sc.verify(wd)
    assert not rep_stale["passed"] and any("stale spotcheck" in e for e in rep_stale["integrity_errors"])


def test_grade_flags_valid_latin_f_long_s_swap_even_under_wer_threshold(tmp_path):
    wd = _make_work(tmp_path, n_pages=6)
    manifest = sc.sample(wd, count=6, words_per_sample=16)
    trap = next(t for t in manifest["tasks"] if t["kind"] == "optical-trap")
    # Flip ONLY the single trap word fit <-> sit or sine <-> fine (1 word out of ~96 = ~1.0% WER < 2.0%!)
    swapped = trap["expected"].replace("fit", "sit", 1) if "fit" in trap["expected"] else trap["expected"].replace("sine", "fine", 1)
    assert swapped != trap["expected"]
    _write_clean_readings(wd, override={trap["id"]: {"reading": swapped}})

    rep = sc.verify(wd, max_wer=0.05)
    assert rep["sampled_wer"] <= 0.05
    assert rep["passed"] is False
    assert len(rep["optical_swaps"]) == 1
    assert rep["optical_swaps"][0]["page"] == trap["page"]


def test_grade_fails_when_sampled_wer_exceeds_threshold(tmp_path):
    wd = _make_work(tmp_path, n_pages=4)
    manifest = sc.sample(wd, count=4, words_per_sample=14)
    bad_text = " ".join(["alienum"] * 14)
    _write_clean_readings(wd, override={manifest["tasks"][0]["id"]: {"reading": bad_text}})
    rep = sc.verify(wd, max_wer=0.02)
    assert not rep["passed"] and rep["sampled_wer"] > 0.20


def _make_translated_manifest(tmp_path: Path) -> tuple[Path, Path, dict]:
    wd = tmp_path / "twork"
    (wd / "manifests").mkdir(parents=True)
    m = {
        "works": [{
            "slug": "w",
            "original_language": "la",
            "sections": [
                {
                    "section_key": "q1-a1",
                    "slug": "q1-a1",
                    "texts": [
                        {
                            "language": "la",
                            "role": "transcription",
                            "content": (
                                "Ad primum dicendum quod potentia non est actus, sed gratia efficax movet voluntatem "
                                "suaviter ad finem ultimum sine coactione ulla.\n\n"
                                "Secundo probatur quia essentia rei creatae realiter distinguitur ab esse proprio eiusdem "
                                "secundum doctrinam sancti Thomae in omnibus operibus."
                            ),
                        },
                        {
                            "language": "en",
                            "role": "translation",
                            "content": (
                                "To the first it must be said that potency is not act, but efficacious grace moves the will "
                                "sweetly toward its ultimate end without any coercion.\n\n"
                                "Second it is proved because the essence of a created thing is really distinguished from its "
                                "own act of being according to the teaching of St. Thomas in all his works."
                            ),
                        },
                    ],
                },
            ],
        }]
    }
    mp = wd / "manifests" / "w-v1.json"
    mp.write_text(json.dumps(m), encoding="utf-8")
    return wd, mp, m


def test_translation_spotcheck_samples_verifies_and_catches_gaming_and_defects(tmp_path):
    wd, mp, m = _make_translated_manifest(tmp_path)
    rec = sc.sample_translation(mp, target="en", count=2)
    assert rec["count"] == 2
    assert any(t["kind"] != "random" for t in rec["tasks"])

    # Clean critic reviews pass
    reviews_path = wd / "spotcheck" / "translation-en.reviews.jsonl"
    def write_reviews(overrides: dict | None = None):
        rows = []
        for idx, t in enumerate(rec["tasks"], 1):
            row = {
                "id": t["id"],
                "pair_sha256": t["pair_sha256"],
                "critic": "independent-critic-1",
                "verdict": "faithful",
                "negation_ok": True,
                "completeness_ok": True,
                "terminology_ok": True,
                "note": f"Compared pair {idx} clause by clause: Latin terms and negations preserved accurately.",
            }
            if overrides and t["id"] in overrides:
                row.update(overrides[t["id"]])
            rows.append(json.dumps(row))
        reviews_path.write_text("\n".join(rows) + "\n", encoding="utf-8")

    write_reviews()
    r_ok = CliRunner().invoke(sc.app, ["grade-translation", str(wd), "--target", "en", "--manifest", str(mp), "--json"])
    assert r_ok.exit_code == 0, r_ok.output
    assert json.loads(r_ok.output)["passed"] is True
    assert (wd / "spotcheck" / "translation-en.report.json").is_file()

    # Contradictory verdict ('faithful' while negation_ok=False) -> fails integrity
    t0_id = rec["tasks"][0]["id"]
    write_reviews({t0_id: {"negation_ok": False}})
    rep_contra = sc.verify_translation(wd, target="en", manifest=m)
    assert not rep_contra["passed"] and any("contradicts failed checks" in e for e in rep_contra["integrity_errors"])

    # Copy-pasted boilerplate note across two pairs -> fails integrity
    same_note = "Everything looks completely faithful and accurate across all clauses here."
    write_reviews({rec["tasks"][0]["id"]: {"note": same_note}, rec["tasks"][1]["id"]: {"note": same_note}})
    rep_dup = sc.verify_translation(wd, target="en", manifest=m)
    assert not rep_dup["passed"] and any("boilerplate note repeated" in e for e in rep_dup["integrity_errors"])

    # Real defect reported -> fails gate
    write_reviews({t0_id: {"verdict": "defect", "negation_ok": False, "defect_summary": "dropped 'non' in potentia non est actus"}})
    rep_def = sc.verify_translation(wd, target="en", manifest=m)
    assert not rep_def["passed"] and rep_def["defect_count"] == 1

    # Stale manifest (translation edited after sampling) -> fails integrity
    write_reviews()
    m_mut = json.loads(json.dumps(m))
    m_mut["works"][0]["sections"][0]["texts"][1]["content"] += " Extra."
    rep_stale = sc.verify_translation(wd, target="en", manifest=m_mut)
    assert not rep_stale["passed"] and any("stale translation spotcheck" in e for e in rep_stale["integrity_errors"])


def test_a_greek_source_block_is_sampled(tmp_path):
    wd, mp, m = _make_translated_manifest(tmp_path)
    texts = m["works"][0]["sections"][0]["texts"]
    texts[0]["language"], texts[0]["role"] = "grc", "transcription"
    texts[0]["content"] = "\n\n".join([" ".join(["ἔστι"] * 14)] * 2)
    mp.write_text(json.dumps(m), encoding="utf-8")
    rec = sc.sample_translation(mp, target="en", source_language="grc", count=1)
    assert rec["tasks"][0]["source_words"] == 14


def test_a_locator_printed_twice_on_the_leaf_is_never_the_one_sampled(tmp_path):
    # Correctorium p. 132 (2026-12-11): « potest dici », three times on the leaf; the blind reader
    # read another occurrence correctly and was graded 17 errors in 18 words.
    wd = tmp_path / "work"
    (wd / "edition").mkdir(parents=True)
    (wd / "pages").mkdir()
    words = " ".join(f"potest dici quod verbum{chr(97 + j)}" for j in range(12))
    (wd / "edition" / "pg-001.md").write_text(words + " alpha beta gamma delta epsilon zeta eta theta iota kappa lambda mu.\n")
    (wd / "pages" / "pg-001.jpg").write_bytes(b"scan")
    assert sc._unique_start("potest dici quod a potest dici quod b c d e f".split(), 0, 3) == 2
    for seed in range(8):   # the pick is seeded on the page bytes: vary them
        (wd / "edition" / "pg-001.md").write_text(words + f" alpha beta gamma delta epsilon zeta eta theta iota kappa lambda mu nu{seed}.\n")
        loc = sc.sample(wd, count=1, words_per_sample=8)["tasks"][0]["locator"]
        assert loc != "potest dici", loc


def test_a_page_the_run_reader_never_finished_is_always_sampled(tmp_path):
    """Its page file came from another reader: the sample reads it whatever the draw."""
    wd = _make_work(tmp_path, n_pages=12)
    run = wd / "runs" / "read"
    run.mkdir(parents=True)
    run.joinpath("usage.jsonl").write_text(
        json.dumps({"page": 5, "finish": "RECITATION"}) + "\n" + json.dumps({"page": 6, "finish": "RECITATION"})
        + "\n" + json.dumps({"page": 6, "finish": "STOP"}) + "\n")
    m = sc.sample(wd, count=1, words_per_sample=14)
    other = [t["page"] for t in m["tasks"] if t["kind"] == "other-reader"]
    assert other and set(other) == {"pg-005.md"}


def test_clean_body_words_counts_a_tight_setting_as_two_words():
    assert sc.clean_body_words("tempus,aut quod est:ergo (nobis)sed 3.5 a.b") == ["tempus,", "aut", "quod", "est:", "ergo", "(nobis)", "sed", "3.5", "a.", "b"]


def test_a_reading_of_the_print_matches_the_edition_and_a_real_letter_error_still_counts(tmp_path):
    """Lyons 1579 and Salmanticenses (2026-12): the reader reads the print, the page file holds the
    edition; « & », diffin-, a kept line-end hyphen and a word read past the end are not errors."""
    wd = _make_work(tmp_path, n_pages=1)
    page = "Quia ergo definitio et praedicta, et cetera, quae sunt potentia : actus est verus terminus omnium rerum naturalium"
    (wd / "edition" / "pg-001.md").write_text(page + "\n")
    task = sc.sample(wd, count=1, words_per_sample=14)["tasks"][0]
    printed = (task["expected"].replace("definitio", "diffi-\nnitio").replace("et cetera", "&c.")
               .replace("potentia", "poten- tia").replace(" et ", " & ").replace("actus", "actus :")) + " extra"
    _write_clean_readings(wd, override={task["id"]: {"reading": printed}})
    assert sc.verify(wd)["total_errors"] == 0
    wrong = task["expected"].split()
    wrong[wrong.index("sunt")] = "funt"
    _write_clean_readings(wd, override={task["id"]: {"reading": " ".join(wrong)}})
    assert sc.verify(wd)["total_errors"] == 1


def test_the_locator_is_unique_on_the_printed_page_and_the_passage_does_not_cross_a_layer(tmp_path):
    words = "alpha beta gamma delta epsilon zeta eta theta iota kappa lambda mu nu xi omicron pi rho sigma".split()
    printed = ("potest dici ^[quare sic] " + " ".join(words[:6]) + "\n<<<THOMAS>>>\npotest dici praeterea "
               "quantum ad hoc respondeo\n<<<END THOMAS>>>\n" + " ".join(words[6:]) + "\n")
    body = ["potest", "dici", *words]
    start = sc._unique_start(body, 2, 6, printed)
    window = body[start:start + 8]
    assert window[:2] != ["potest", "dici"]  # twice on the leaf, once in the dropped layer
    assert not {"zeta", "eta"} <= set(window)  # the dropped layer sits between them


def _edit(page: Path, word: str) -> None:
    page.write_text(page.read_text(encoding="utf-8").replace(word, word + "x", 1), encoding="utf-8")


def test_an_edit_outside_a_passage_keeps_its_reading_and_a_repaired_one_is_read_again_and_replaced(tmp_path):
    """pc-2026-12-07-3: 177 punctuation rows made a whole sample stale; repair never converged."""
    wd = _make_work(tmp_path, n_pages=8)
    first = sc.sample(wd, count=4, words_per_sample=14)
    _write_clean_readings(wd)
    for t in first["tasks"]:
        page = wd / "edition" / t["page"]
        page.write_text(page.read_text(encoding="utf-8").replace(".", " ;") + "\nPostea additum.\n", encoding="utf-8")
    assert sc.verify(wd)["passed"]

    broken = first["tasks"][0]
    _edit(wd / "edition" / broken["page"], broken["expected"].split()[5])
    assert any("stale spotcheck" in e for e in sc.verify(wd)["integrity_errors"])
    second = sc.sample(wd, count=4, words_per_sample=14)["tasks"]
    assert second[:3] == [t | {"page_sha256": s["page_sha256"]} for t, s in zip(first["tasks"][1:], second)]
    new = second[3:]
    assert [t["id"] for t in new] == ["sc-005", "sc-006"]
    assert new[0]["page"] == broken["page"] and new[0]["kind"] == "re-read"
    assert new[1]["page"] not in {t["page"] for t in first["tasks"]}

    (wd / "edition" / "pg-009.md").write_text((wd / "edition" / "pg-001.md").read_text().replace("verbum", "nomen"))
    assert any("added" in e for e in sc.verify(wd)["integrity_errors"])
    assert any(t["page"] == "pg-009.md" for t in sc.sample(wd, count=4, words_per_sample=14)["tasks"])


def test_a_repaired_pair_is_reviewed_again_with_a_fresh_one_and_the_rest_keep_their_reviews(tmp_path):
    wd, mp, m = _make_translated_manifest(tmp_path)
    texts = m["works"][0]["sections"][0]["texts"]
    la, en = texts[0]["content"].split("\n\n")[0], texts[1]["content"].split("\n\n")[0]
    texts[0]["content"] = "\n\n".join(f"{la} Locus {i}." for i in range(6))
    texts[1]["content"] = "\n\n".join(f"{en} Place {i}." for i in range(6))
    mp.write_text(json.dumps(m))
    first = sc.sample_translation(mp, count=2)["tasks"]
    broken = first[0]
    blocks = texts[1]["content"].split("\n\n")
    blocks[broken["block_index"] - 1] += " Repaired."
    texts[1]["content"] = "\n\n".join(blocks)
    mp.write_text(json.dumps(m))
    second = sc.sample_translation(mp, count=2)["tasks"]
    assert second[0] == first[1]
    assert [t["id"] for t in second[1:]] == ["tr-en-003", "tr-en-004"]
    assert second[1]["block_index"] == broken["block_index"]
    assert second[2]["block_index"] not in {t["block_index"] for t in first}
    assert not any("stale" in e for e in sc.verify_translation(wd, manifest=m)["integrity_errors"])


def test_crops_cut_the_column_a_task_names_and_every_column_for_a_named_one(tmp_path):
    from PIL import Image
    (tmp_path / "pages").mkdir()
    (tmp_path / "spotcheck").mkdir()
    Image.new("RGB", (100, 100), "white").save(tmp_path / "pages" / "pg-1.jpg")
    (tmp_path / "spotcheck" / "tasks.jsonl").write_text(
        '{"id": "sc-001", "image": "pages/pg-1.jpg", "band": "bottom"}\n')
    assert [p.name for p in sc.crops(tmp_path)] == ["sc-001-2U.jpg", "sc-001-2D.jpg"]
    assert len(sc.crops(tmp_path, ["sc-001"])) == 4


def test_greek_words_are_compared():
    from exscriptor.spotcheck import canon
    assert canon("ἔστω δὴ ῥητορική δύναμις") == ["εστω", "δη", "ρητορικη", "δυναμισ"]
    assert canon("ἐνθύ-\nμημα") == ["ενθυμημα"]
