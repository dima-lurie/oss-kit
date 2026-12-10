"""The kit's own checks: the scripts parse, the plugin's manifests are JSON and its command reaches the scripts,
apply.sh fills every placeholder of the template into a repo and keeps a file the repo already has, and settings.sh
sends GitHub the ruleset it should, to a stand-in for gh."""

import json
import re
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KIT = ROOT / "bin" / "oss-kit"
TEMPLATE = ROOT / "template"
SETTINGS = ROOT / "scripts" / "settings.sh"
ACTIONS = 15368

# A stand-in for gh: it logs each call, with what it read on standard input, and answers the lookup of the rulesets
# with the id of protect-main the test gives, as gh's --jq would, or fails it when that id is "fail".
FAKE_GH = """\
import json, os, sys
args = sys.argv[1:]
stdin = sys.stdin.read() if "--input" in args else None
with open(os.environ["GH_LOG"], "a") as log:
    log.write(json.dumps({"args": args, "stdin": stdin}) + "\\n")
if args[0] == "api" and args[1].startswith("repos/o/r/rulesets?"):
    if os.environ["GH_RULESET"] == "fail":
        sys.exit(1)
    print(os.environ["GH_RULESET"])
"""
SCRIPTS = [*sorted((ROOT / "scripts").glob("*.sh")), KIT]


def run(*args: str | Path, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run([str(a) for a in args], capture_output=True, text=True, check=False, cwd=ROOT, env=env)


def settings(tmp_path: Path, *args: str, ruleset: str = "") -> tuple[subprocess.CompletedProcess[str], list[dict]]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    gh = bin_dir / "gh"
    gh.write_text(f"#!{sys.executable}\n{FAKE_GH}")
    gh.chmod(0o755)
    log = tmp_path / "gh.log"
    log.touch()
    env = {
        **os.environ,
        "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        "GH_LOG": str(log),
        "GH_RULESET": ruleset,
    }
    reply = run("sh", SETTINGS, "o/r", *args, env=env)
    return reply, [json.loads(line) for line in log.read_text().splitlines()]


def ruleset_calls(calls: list[dict]) -> list[tuple[str, str, dict]]:
    return [
        (c["args"][2], c["args"][3], json.loads(c["stdin"]))
        for c in calls
        if c["args"][:2] == ["api", "-X"] and "/rulesets" in c["args"][3]
    ]


def required_checks(ruleset: dict) -> list[dict] | None:
    for rule in ruleset["rules"]:
        if rule["type"] == "required_status_checks":
            return rule["parameters"]["required_status_checks"]
    return None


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


def test_settings_refuses_an_empty_or_unsafe_check() -> None:
    assert run("sh", SETTINGS, "o/r", "--checks").returncode == 2
    assert run("sh", SETTINGS, "o/r", "--checks", " ").returncode == 2
    assert run("sh", SETTINGS, "o/r", "--checks", 'te"sts').returncode == 2


def test_settings_creates_protect_main_requiring_checks_from_github_actions(tmp_path: Path) -> None:
    reply, calls = settings(tmp_path, "--checks", "tests lint")
    assert reply.returncode == 0, reply.stderr
    [(method, path, ruleset)] = ruleset_calls(calls)
    assert (method, path) == ("POST", "repos/o/r/rulesets")
    assert ruleset["name"] == "protect-main"
    assert required_checks(ruleset) == [
        {"context": "tests", "integration_id": ACTIONS},
        {"context": "lint", "integration_id": ACTIONS},
    ]
    assert "set: the ruleset protect-main on the default branch, requiring: tests lint" in reply.stdout


def test_settings_creates_protect_main_with_no_check(tmp_path: Path) -> None:
    reply, calls = settings(tmp_path)
    assert reply.returncode == 0, reply.stderr
    [(method, _, ruleset)] = ruleset_calls(calls)
    assert method == "POST"
    assert required_checks(ruleset) is None


def test_settings_sets_an_existing_protect_main_again_with_the_checks(tmp_path: Path) -> None:
    reply, calls = settings(tmp_path, "--checks", "tests", ruleset="42")
    assert reply.returncode == 0, reply.stderr
    [(method, path, ruleset)] = ruleset_calls(calls)
    assert (method, path) == ("PUT", "repos/o/r/rulesets/42")
    assert required_checks(ruleset) == [{"context": "tests", "integration_id": ACTIONS}]
    assert "set: the ruleset protect-main, which existed, set again, requiring: tests" in reply.stdout


def test_settings_keeps_an_existing_protect_main_without_checks(tmp_path: Path) -> None:
    reply, calls = settings(tmp_path, ruleset="42")
    assert reply.returncode == 0, reply.stderr
    assert ruleset_calls(calls) == []
    assert "kept: the ruleset protect-main" in reply.stdout


def test_settings_stops_when_it_cannot_read_the_rulesets(tmp_path: Path) -> None:
    reply, calls = settings(tmp_path, "--checks", "tests", ruleset="fail")
    assert reply.returncode == 1
    assert "failed: reading the repo's rulesets" in reply.stderr
    assert ruleset_calls(calls) == []
