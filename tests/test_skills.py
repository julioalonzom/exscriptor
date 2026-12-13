"""The skills' cross-references resolve, the commands they cite exist, and they carry no machine paths."""
import importlib
import os
import re
import subprocess
import sys
from pathlib import Path

import typer

SKILLS = Path(__file__).resolve().parent.parent / "skills"
REF = re.compile(r"`((?:\.\./)?(?:reference|references|[a-z-]+/references)/[\w.-]+\.(?:md|json))`")


def test_every_skill_has_frontmatter():
    for skill in sorted(SKILLS.glob("*/SKILL.md")):
        head = skill.read_text().split("\n", 3)
        assert head[0] == "---" and head[1] == f"name: {skill.parent.name}", skill


def test_referenced_files_exist():
    for doc in sorted(SKILLS.rglob("*.md")):
        for target in REF.findall(doc.read_text()):
            assert (doc.parent / target).resolve().is_file(), f"{doc}: {target}"


def test_no_machine_paths():
    bad = re.compile(r"/Users/|~/code/|\.agents/|backend/\.env")
    for doc in sorted(SKILLS.rglob("*.md")):
        assert not bad.search(doc.read_text()), doc


def test_every_command_a_skill_cites_exists():
    src = SKILLS.parent / "src" / "exscriptor"
    for doc in sorted(SKILLS.rglob("*.md")):
        for module in re.findall(r"python3 -m exscriptor\.([a-z_]+)", doc.read_text()):
            assert (src / f"{module}.py").is_file(), f"{doc}: exscriptor.{module}"


CITED = re.compile(r"python3 -m exscriptor\.([a-z_]+)((?:\\\n|[^\n`|;&])*)")
FLAG = re.compile(r"(?<![\w-])--[a-z][a-z0-9-]*")


def options(module: str, first: str):
    """The option names of the command a citation runs; None when it names a subcommand the module lacks."""
    mod = importlib.import_module(f"exscriptor.{module}")
    if not hasattr(mod, "app"):  # not a Typer app: its --help is the list, and it must answer
        r = subprocess.run([sys.executable, "-m", f"exscriptor.{module}", "--help"], capture_output=True, text=True,
                           env={**os.environ, "PYTHONPATH": str(SKILLS.parent / "src")})
        assert r.returncode == 0, f"exscriptor.{module} --help exits {r.returncode}"
        return set(FLAG.findall(r.stdout)) | {"--help"}
    cmd = typer.main.get_command(mod.app)
    if hasattr(cmd, "commands") and re.fullmatch(r"[a-z][a-z0-9-]*", first):
        if first not in cmd.commands:
            return None
        cmd = cmd.commands[first]
    return {o for p in cmd.params for o in p.opts + p.secondary_opts} | {"--help"}


def uncited(text: str) -> list[str]:
    """Every subcommand and flag ``text`` cites of an exscriptor command that the command does not have."""
    bad = []
    for module, rest in CITED.findall(text):
        if not (SKILLS.parent / "src" / "exscriptor" / f"{module}.py").is_file():
            continue  # test_every_command_a_skill_cites_exists names it
        words = rest.replace("\\\n", " ").split()
        known = options(module, words[0] if words else "")
        if known is None:
            bad.append(f"exscriptor.{module} {words[0]}")
            continue
        bad += [f"exscriptor.{module} {flag}" for flag in FLAG.findall(rest) if flag not in known]
    return bad


def test_every_subcommand_and_flag_a_skill_cites_exists():
    # A change to a command's flags updates the skills that cite it: this is that rule.
    for doc in sorted(SKILLS.rglob("*.md")):
        assert not uncited(doc.read_text()), f"{doc}: {uncited(doc.read_text())}"


def test_a_stale_citation_is_caught():
    assert uncited("`python3 -m exscriptor.alignment screen m.json --target en`") == []
    assert uncited("`python3 -m exscriptor.alignment screen m.json --no-such-flag`") == ["exscriptor.alignment --no-such-flag"]
    assert uncited("```\npython3 -m exscriptor.alignment reconcile m.json\n```") == ["exscriptor.alignment reconcile"]
    assert uncited("python3 -m exscriptor.manifest . --mode create \\\n    --no-such-flag x") == ["exscriptor.manifest --no-such-flag"]
