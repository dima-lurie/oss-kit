"""The kit's own checks: the scripts parse, the plugin's manifests are JSON and its command reaches the scripts, and
apply.sh fills every placeholder of the template into a repo and keeps a file the repo already has."""

import json
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KIT = ROOT / "bin" / "oss-kit"
TEMPLATE = ROOT / "template"
SCRIPTS = [*sorted((ROOT / "scripts").glob("*.sh")), KIT]


def run(*args: str | Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run([str(a) for a in args], capture_output=True, text=True, check=False, cwd=ROOT)


def files(root: Path) -> set[str]:
    return {str(p.relative_to(root)) for p in root.rglob("*") if p.is_file()}


def test_the_scripts_parse() -> None:
    for script in SCRIPTS:
        assert run("sh", "-n", script).returncode == 0, script


def test_the_manifests_are_json() -> None:
    for name in ("plugin.json", "marketplace.json"):
        json.loads((ROOT / ".claude-plugin" / name).read_text())


def test_the_command_reaches_the_template() -> None:
    reply = run(KIT, "template")
    assert reply.returncode == 0
    assert Path(reply.stdout.strip()) == TEMPLATE


def test_the_command_refuses_an_unknown_verb() -> None:
    assert run(KIT).returncode == 2
    assert run(KIT, "nope").returncode == 2


def test_apply_refuses_missing_arguments(tmp_path: Path) -> None:
    assert run(KIT, "apply", "--repo", tmp_path).returncode == 2
    assert run(KIT, "apply", "--bogus", "x").returncode == 2


def test_apply_fills_the_template_and_keeps_what_the_repo_has(tmp_path: Path) -> None:
    repo = tmp_path / "demo"
    repo.mkdir()
    (repo / "README.md").write_text("mine\n")
    reply = run(
        KIT, "apply", "--repo", repo, "--owner", "octocat", "--name", "A & B|C", "--email", "a@b.c",
        "--description", "x \\ y",
    )  # fmt: skip
    assert reply.returncode == 0, reply.stderr
    assert (repo / "README.md").read_text() == "mine\n"
    assert "README.md" in reply.stdout.split("Kept")[1]
    assert files(repo) == files(TEMPLATE)
    for path in repo.rglob("*"):
        if path.is_file():
            assert not re.search(r"\{\{[A-Z]+\}\}", path.read_text()), path
    assert "A & B|C has one maintainer" in (repo / "CONTRIBUTING.md").read_text()
    assert "octocat/demo" in (repo / "SECURITY.md").read_text()


def test_settings_needs_a_repo() -> None:
    assert run("sh", ROOT / "scripts" / "settings.sh").returncode == 2
