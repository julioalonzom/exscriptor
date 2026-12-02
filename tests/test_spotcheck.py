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

    # 3. Editing any page file after sampling -> stale spotcheck
    _write_clean_readings(wd)
    p1 = wd / "edition" / "pg-001.md"
    p1.write_text(p1.read_text(encoding="utf-8") + "\nMutated.\n", encoding="utf-8")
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
