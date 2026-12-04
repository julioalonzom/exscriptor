import json

from typer.testing import CliRunner

from exscriptor import build


def test_build_stops_at_the_first_missing_piece_and_names_the_fix(tmp_path):
    (tmp_path / "work.json").write_text(json.dumps({"pages": {"first": 1, "last": 1}}))
    r = CliRunner().invoke(build.app, [str(tmp_path)])
    assert r.exit_code == 1 and "no structure.json" in r.output and "next:" in r.output
    (tmp_path / "structure.json").write_text("{}")
    r = CliRunner().invoke(build.app, [str(tmp_path)])
    assert r.exit_code == 1 and "manifest.batch_slug" in r.output
