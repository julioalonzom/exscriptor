import json

from typer.testing import CliRunner

from exscriptor import gemini_batch_translate as g


def test_partition_cuts_between_blocks_and_covers_all():
    blocks = ["a" * 10] * 7
    assert g.partition(blocks, 3, 10_000) == [(1, 3), (4, 6), (7, 7)]
    assert g.partition(["x" * 60, "y" * 60, "z"], 40, 100) == [(1, 1), (2, 3)]
    assert g.partition([], 3, 10) == []


def test_parse_answer_needs_markers_one_to_n_and_reads_doubts():
    ans = "<<<BLOCK 1>>>\nOne.\n<<<BLOCK 2>>>\nTwo.\n\n<<<DOUBT 2>>> hahere | not a word | habere | misreading\n"
    blocks, doubts, _ = g.parse_answer(ans, 2)
    assert blocks == ["One.", "Two."] and doubts == [(2, "hahere | not a word | habere | misreading")]
    assert g.parse_answer("<<<BLOCK 1>>>\nOne.\n<<<BLOCK 3>>>\nTwo.", 2)[0] is None
    assert g.parse_answer("<<<BLOCK 1>>>\nOnly", 2)[0] is None


def test_gate_block_catches_what_the_pipeline_refuses():
    la = "Dicit S. Thomas, qui ait^[1. Summa.] in [[loco|t:1]] **Respondeo** ut dixi in ceteris locis supra dictis, ergo bene."
    ok = "St. Thomas says, who says^[1. Summa.] in [[place|t:1]] **I answer** as I said in the other places mentioned above, therefore well."
    assert g.gate_block(la, ok) == []
    assert "notes 1 -> 0" in g.gate_block(la, ok.replace("^[1. Summa.]", ""))
    assert "link targets differ" in g.gate_block(la, ok.replace("t:1", "t:2"))
    assert "bold spans differ" in g.gate_block(la, ok.replace("**", ""))
    assert "guillemets or placeholder in English" in g.gate_block(la, ok + " «x»")
    assert "bracketed filler" in g.gate_block(la, ok + " [that is]")
    assert any(w.startswith("length") for w in g.gate_block(la, "Thomas says."))
    assert g.gate_block("x", "") == ["empty"]


def test_join_needs_every_part(tmp_path):
    (tmp_path / "assembled").mkdir()
    (tmp_path / "assembled" / "k.md").write_text("a\n\nb\n\nc\n")
    root = tmp_path / "translation-en"
    (root / "parts").mkdir(parents=True)
    (root / "parts" / "k.1-2.md").write_text("A\n\nB\n")
    assert g.join_sections(root, ["k"], tmp_path / "assembled") == []
    (root / "parts" / "k.3-3.md").write_text("C\n")
    assert g.join_sections(root, ["k"], tmp_path / "assembled") == ["k"]
    assert (root / "k.md").read_text() == "A\n\nB\n\nC\n"


def test_submit_requires_brief_and_model(tmp_path):
    r = CliRunner().invoke(g.app, ["submit", str(tmp_path), "--brief", str(tmp_path / "b.md")])
    assert r.exit_code != 0 and "--model" in r.output


def test_harvest_writes_part_doubts_and_refuses_bad_blocks(tmp_path):
    (tmp_path / "assembled").mkdir()
    (tmp_path / "assembled" / "k.md").write_text("Latin one with a note^[1. n.] here\n\nLatin two\n")
    (tmp_path / "runs" / "translate-en").mkdir(parents=True)
    job = {"name": "batches/x", "model": "models/m", "units": [{"id": "u0", "key": "k", "lo": 1, "hi": 2}]}

    def st(text):
        return {"response": {"inlinedResponses": {"inlinedResponses": [{"metadata": {"key": "u0"}, "response": {
            "usageMetadata": {"promptTokenCount": 5, "candidatesTokenCount": 7},
            "candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": text}]}}]}}]}}}

    g.harvest(job, st("<<<BLOCK 1>>>\nEnglish one^[1. n.] here\n<<<BLOCK 2>>>\nEnglish two\n<<<DOUBT 2>>> Latin two | odd | Latin duo | misreading\n"),
              tmp_path, "en", False)
    root = tmp_path / "translation-en"
    assert (root / "parts" / "k.1-2.md").read_text() == "English one^[1. n.] here\n\nEnglish two\n"
    row = json.loads((root / "doubts" / "k.1-2.jsonl").read_text())
    assert row["category"] == "misreading" and row["evidence"] == "block 2 of assembled/k.md" and row["raised_by"] == "m-draft"
    (root / "parts" / "k.1-2.md").unlink()
    g.harvest(job, st("<<<BLOCK 1>>>\nEnglish one without the note here\n<<<BLOCK 2>>>\nEnglish two\n"), tmp_path, "en", False)
    assert not (root / "parts" / "k.1-2.md").exists()
    assert "notes 1 -> 0" in (tmp_path / "runs" / "translate-en" / "rejected.jsonl").read_text()


def test_submit_cuts_a_refused_part_into_single_blocks(tmp_path, monkeypatch):
    (tmp_path / "assembled").mkdir()
    (tmp_path / "assembled" / "k.md").write_text("\n\n".join(f"Latin {i}." for i in range(1, 5)) + "\n")
    run = tmp_path / "runs" / "translate-en"
    run.mkdir(parents=True)
    (run / "rejected.jsonl").write_text(json.dumps({"id": "u0", "key": "k", "lo": 1, "hi": 4, "why": ["x"]}) + "\n")
    sent = []
    monkeypatch.setattr(g, "call", lambda path, body=None, method="GET": sent.append(body) or {"name": "b", "metadata": {}})
    monkeypatch.setattr(g.time, "sleep", lambda s: None)
    (tmp_path / "brief.md").write_text("brief")
    r = CliRunner().invoke(g.app, ["submit", str(tmp_path), "--brief", str(tmp_path / "brief.md"), "--model", "models/m"])
    assert r.exit_code == 0 and "4 parts to submit" in r.output
    assert [(u["lo"], u["hi"]) for u in json.loads((run / "jobs.json").read_text())[0]["units"]] == [(1, 1), (2, 2), (3, 3), (4, 4)]


def test_spent_totals_every_response_and_counts_thinking_as_output(tmp_path):
    u = tmp_path / "usage.jsonl"
    u.write_text('{"prompt_tokens": 1000, "candidates_tokens": 200, "thoughts_tokens": 50}\n'
                 '{"prompt_tokens": 500, "candidates_tokens": 100, "thoughts_tokens": null}\n')
    assert g.spent(u) == "spent so far: 1,500 input, 350 output tokens (50 of them thinking)"
