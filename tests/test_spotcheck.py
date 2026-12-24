"""Tests for exscriptor.spotcheck: hash-seeded blind sampling, anti-gaming checks, and optical swaps."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from exscriptor import shared
from exscriptor import spotcheck as sc


@pytest.fixture(autouse=True)
def short_samples(request, monkeypatch):
    """The mechanics are tested on samples of a few passages; the floor has its own tests."""
    if not any(k in request.node.name for k in ("thousand", "215", "planted", "slip")):
        monkeypatch.setattr(sc, "MIN_SAMPLE_WORDS", 0)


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


def _long_work(tmp_path: Path, pages: int = 8, words: int = 200) -> Path:
    wd = tmp_path / "long"
    (wd / "edition").mkdir(parents=True)
    (wd / "pages").mkdir()
    for p in range(pages):
        body = " ".join(f"uerbum{chr(97 + p)}{chr(97 + i // 26)}{chr(97 + i % 26)}" for i in range(words))
        (wd / "edition" / f"pg-{p:03d}.md").write_text(body + "\n")
        (wd / "pages" / f"pg-{p:03d}.jpg").write_bytes(f"scan-{p}".encode())
    return wd


def _words(manifest: dict) -> int:
    return sum(len(t["expected"].split()) for t in manifest["tasks"])


def test_a_plain_sample_reads_a_thousand_words_or_the_whole_text(tmp_path):
    wd = _long_work(tmp_path)
    assert _words(sc.sample(wd)) >= 1000
    short = _long_work(tmp_path / "s", pages=3, words=90)
    tasks = sc.sample(short)["tasks"]
    assert _words({"tasks": tasks}) == 3 * 88
    assert sorted(w for t in tasks for w in t["expected"].split()) == sorted(
        w for f in (short / "edition").glob("*.md") for w in f.read_text().split()[2:])


def test_a_215_word_sample_no_longer_passes_and_is_topped_up_keeping_its_readings(tmp_path, monkeypatch):
    wd = _long_work(tmp_path)
    monkeypatch.setattr(sc, "MIN_SAMPLE_WORDS", 0)
    small = sc.sample(wd, count=5, words_per_sample=43)
    monkeypatch.setattr(sc, "MIN_SAMPLE_WORDS", 1000)
    assert _words(small) == 215
    _write_clean_readings(wd)
    rep = sc.verify(wd)
    assert not rep["passed"] and any("215 words is below 1000" in e for e in rep["integrity_errors"])
    big = sc.sample(wd)
    assert _words(big) >= 1000 and big["tasks"][:5] == small["tasks"]
    _write_clean_readings(wd)
    assert sc.verify(wd)["passed"]


def test_planted_swaps_and_dropped_words_at_one_and_a_half_percent_are_refused(tmp_path):
    wd = _long_work(tmp_path)
    truth = {p.name: p.read_text().split() for p in (wd / "edition").glob("*.md")}
    for name, words in truth.items():  # one word in 66 is damaged, by turns swapped and dropped
        damaged = list(words)
        for k, i in enumerate(reversed(range(30, len(words), 66))):
            damaged[i:i + 1] = [] if k % 2 else ["aliud"]
        (wd / "edition" / name).write_text(" ".join(damaged) + "\n")
    tasks = sc.sample(wd)["tasks"]

    def printed(task):  # what the scan holds between the two ends of the sampled passage
        words, passage = truth[task["page"]], task["expected"].split()
        first = next(w for w in passage if w != "aliud")
        last = next(w for w in reversed(passage) if w != "aliud")
        return " ".join(words[words.index(first) - passage.index(first):
                              words.index(last) + 1 + passage[::-1].index(last)])

    _write_clean_readings(wd, override={t["id"]: {"reading": printed(t)} for t in tasks})
    rep = sc.verify(wd, max_wer=0.02)
    assert not rep["passed"] and not rep["integrity_errors"]
    assert rep["max_wer"] == 0.005 and 0.01 < rep["sampled_wer"] < 0.02


def test_a_readers_slip_is_settled_only_by_two_recorded_reads_of_the_image(tmp_path):
    wd = _long_work(tmp_path)
    tasks = sc.sample(wd)["tasks"]
    slips = {}
    for i, task in enumerate(tasks[:6]):  # six misreadings by the reader: over 0.5% of ~1000 words
        words = task["expected"].split()
        if i % 2:
            del words[7]
        else:
            words[7] = "lapsus"
        slips[task["id"]] = {"reading": " ".join(words)}
    _write_clean_readings(wd, override=slips)
    assert CliRunner().invoke(sc.app, ["grade", str(wd)]).exit_code == 1
    sites = [json.loads(l) for l in (wd / "spotcheck" / "sites.jsonl").read_text().splitlines()]
    assert len(sites) == 6 and all(s["a"] not in s["context"] and "[…]" in s["context"] for s in sites)

    (wd / "crop.png").write_bytes(b"crop")
    for s in sites:
        s["crop"] = str(wd / "crop.png")
    (wd / "sites.jsonl").write_text("".join(json.dumps(s) + "\n" for s in sites))
    (wd / "prompt.txt").write_text("blind")

    def record(reader, word_of):
        (wd / "answers.tsv").write_text("".join(f"{s['id']}\t{word_of(s)}\t{word_of(s)}\n" for s in sites))
        r = CliRunner().invoke(shared.app, ["record-reads", str(wd), "--sites", str(wd / "sites.jsonl"),
                                           "--answers", str(wd / "answers.tsv"), "--reader", reader,
                                           "--prompt", str(wd / "prompt.txt")])
        assert r.exit_code == 0, r.output

    record("second", lambda s: s["a"])
    assert not sc.verify(wd)["passed"]  # one reader is not two
    record("third", lambda s: s["a"])
    rep = sc.verify(wd)
    assert rep["passed"] and rep["total_errors"] == 0
    record("fourth", lambda s: s["b"] or "nihil")  # a read that disagrees reopens it
    assert not sc.verify(wd)["passed"]


def test_a_sites_neighbours_place_it_and_are_not_what_is_judged():
    from exscriptor import preflight as pf
    task = {"id": "sc-001", "page": "pg-001.md", "locator": "alpha beta", "expected": "gamma delta epsilon zeta"}
    exp, hyp = sc.canon(task["expected"]), sc.canon("gamma lapsus epsilon zeta")
    site = sc._settle(task, exp, hyp, "first", {})[1][0]
    assert site["a"] == "gamma delta epsilon"

    def settled(*answers):
        key = ("pg-001", site["id"], pf._plain(site["a"]))
        return not sc._settle(task, exp, hyp, "first", {key: [(f"r{i}", w) for i, w in enumerate(answers)]})[1]

    assert settled("gamma delta", "beta gamma delta epsilon") and settled("delta epsilon zeta", "gamma delta epsilon")
    assert not settled("gamma delta", "gamma dolta epsilon")  # another word at the site
    assert not settled("gamma delta", "gamma epsilon")        # the word left out
    assert not settled("gamma delta", "delta")                # nothing to say where it stood
    assert not settled("gamma delta")


def test_a_translation_sample_holds_with_and_without_line_milestones(tmp_path):
    """The commands read the manifest with its Bekker marks, preflight checks it without them: one sample
    must answer for both (the Politics' was « stale » the moment it was drawn, 2026-12-23)."""
    wd, mp, m = _make_translated_manifest(tmp_path)
    for t in m["works"][0]["sections"][0]["texts"]:
        t["content"] = "{{1252a1}}" + t["content"].replace(". ", ". {{1252a2}}").replace(" non ", " {{1252a2}}non ")
    mp.write_text(json.dumps(m), encoding="utf-8")
    sc.sample_translation(mp, target="en", count=2)
    assert "{{" not in (wd / "spotcheck" / "translation-en.tasks.jsonl").read_text(encoding="utf-8")
    for seen in (m, sc.alignment.without_milestones(m)):
        errors = sc.verify_translation(wd, target="en", manifest=seen)["integrity_errors"]
        assert not any("stale" in e for e in errors), errors


def test_renumbered_footnotes_keep_a_review_and_old_numbered_hashes_still_match(tmp_path):
    wd, mp, m = _make_translated_manifest(tmp_path)
    texts = m["works"][0]["sections"][0]["texts"]
    la, en = texts[0]["content"].split("\n\n")[0], texts[1]["content"].split("\n\n")[0]
    texts[0]["content"], texts[1]["content"] = f"{la}^[1. Nota.]", f"{en}^[1. Note.]"
    mp.write_text(json.dumps(m))
    first = sc.sample_translation(mp, count=1)["tasks"]
    texts[0]["content"], texts[1]["content"] = f"{la}^[2. Nota.]", f"{en}^[2. Note.]"
    mp.write_text(json.dumps(m))
    assert sc.sample_translation(mp, count=1)["tasks"] == first
    assert not any("stale" in e for e in sc.verify_translation(wd, manifest=m)["integrity_errors"])
    pair = sc._translation_pairs(m, target="en")[0][0]
    numbered = sc.sha256_bytes(f"{pair['section_key']}\0{pair['block_index']}\0{pair['source']}\0{pair['target']}".encode())
    old = {"section_key": pair["section_key"], "block_index": pair["block_index"], "pair_sha256": numbered}
    assert sc._same_pair(old, [pair]) == pair
    texts[1]["content"] = f"{en} Changed.^[2. Note.]"
    mp.write_text(json.dumps(m))
    assert any("stale" in e for e in sc.verify_translation(wd, manifest=m)["integrity_errors"])
