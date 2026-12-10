"""The kit's own checks: the scripts parse, the plugin's manifests are JSON and its command reaches the scripts,
apply.sh fills every placeholder of the template into a repo and keeps a file the repo already has, and settings.sh
sends GitHub the ruleset it should, to a stand-in for gh."""

import json
import re
import os
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KIT = ROOT / "bin" / "oss-kit"
TEMPLATE = ROOT / "template"
SETTINGS = ROOT / "scripts" / "settings.sh"
ACTIONS = 15368

# A stand-in for gh. It logs each call, with what it read on standard input. It answers the lookup of the repo's own
# rulesets, which must page through them, and the read of one ruleset, from the rulesets the test gives in
# GH_RULESETS, running --jq through jq as gh would; any other read of the rulesets fails, and so does every call when
# GH_RULESETS is "fail". The tests of settings.sh need jq on the PATH.
FAKE_GH = """\
import json, os, subprocess, sys
args = sys.argv[1:]
stdin = sys.stdin.read() if "--input" in args else None
with open(os.environ["GH_LOG"], "a") as log:
    log.write(json.dumps({"args": args, "stdin": stdin}) + "\\n")
if args[0] != "api" or "-X" in args or "/rulesets" not in args[1]:
    sys.exit(0)
if os.environ["GH_RULESETS"] == "fail":
    sys.exit(1)
rulesets = json.loads(os.environ["GH_RULESETS"])
if args[1] == "repos/o/r/rulesets?includes_parents=false" and "--paginate" in args:
    answer = [{"id": r["id"], "name": r["name"]} for r in rulesets]
else:
    answer = next((r for r in rulesets if args[1] == f"repos/o/r/rulesets/{r['id']}"), None)
    if answer is None:
        sys.exit(1)
jq = args[args.index("--jq") + 1]
sys.exit(subprocess.run(["jq", "-c", jq], input=json.dumps(answer), text=True, check=False).returncode)
"""
SCRIPTS = [*sorted((ROOT / "scripts").glob("*.sh")), KIT]


def run(*args: str | Path, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run([str(a) for a in args], capture_output=True, text=True, check=False, cwd=ROOT, env=env)


def settings(
    tmp_path: Path, *args: str, rulesets: Sequence[dict] | str = ()
) -> tuple[subprocess.CompletedProcess[str], list[dict]]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(parents=True)
    gh = bin_dir / "gh"
    gh.write_text(f"#!{sys.executable}\n{FAKE_GH}")
    gh.chmod(0o755)
    log = tmp_path / "gh.log"
    log.touch()
    env = {
        **os.environ,
        "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        "GH_LOG": str(log),
        "GH_RULESETS": rulesets if isinstance(rulesets, str) else json.dumps(list(rulesets)),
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


# protect-main as someone may have set it by hand: two approvals, signed commits, a bypass, and a strict check.
HAND_RULES = [
    {"type": "deletion"},
    {"type": "pull_request", "parameters": {"required_approving_review_count": 2}},
    {"type": "required_signatures"},
    {
        "type": "required_status_checks",
        "parameters": {
            "strict_required_status_checks_policy": True,
            "required_status_checks": [{"context": "old"}],
        },
    },
]
HAND_SET = {
    "id": 42,
    "name": "protect-main",
    "enforcement": "evaluate",
    "bypass_actors": [{"actor_id": 5, "actor_type": "RepositoryRole", "bypass_mode": "always"}],
    "rules": HAND_RULES,
}


def checks(*names: str) -> list[dict]:
    return [{"context": name, "integration_id": ACTIONS} for name in names]


def test_settings_refuses_an_empty_or_unsafe_check_before_any_call(tmp_path: Path) -> None:
    for i, bad in enumerate((["--checks"], ["--checks", " "], ["--checks", 'te"sts'], ["--checks", "te\\sts"])):
        reply, calls = settings(tmp_path / str(i), *bad)
        assert reply.returncode == 2, bad
        assert calls == [], bad


def test_settings_creates_protect_main_requiring_checks_from_github_actions(tmp_path: Path) -> None:
    reply, calls = settings(tmp_path, "--checks", "tests lint", rulesets=[{"id": 1, "name": "other", "rules": []}])
    assert reply.returncode == 0, reply.stderr
    [(method, path, ruleset)] = ruleset_calls(calls)
    assert (method, path) == ("POST", "repos/o/r/rulesets")
    assert {k: ruleset[k] for k in ("name", "target", "enforcement", "conditions")} == {
        "name": "protect-main",
        "target": "branch",
        "enforcement": "active",
        "conditions": {"ref_name": {"include": ["~DEFAULT_BRANCH"], "exclude": []}},
    }
    assert [r["type"] for r in ruleset["rules"]] == [
        "deletion",
        "non_fast_forward",
        "pull_request",
        "required_status_checks",
    ]
    assert required_checks(ruleset) == checks("tests", "lint")
    assert "set: the ruleset protect-main on the default branch, requiring: tests lint" in reply.stdout


def test_settings_creates_protect_main_with_no_check(tmp_path: Path) -> None:
    reply, calls = settings(tmp_path)
    assert reply.returncode == 0, reply.stderr
    [(method, _, ruleset)] = ruleset_calls(calls)
    assert method == "POST"
    assert [r["type"] for r in ruleset["rules"]] == ["deletion", "non_fast_forward", "pull_request"]


def test_settings_takes_a_check_name_as_written_not_as_a_file_pattern(tmp_path: Path) -> None:
    reply, calls = settings(tmp_path, "--checks", "*")
    assert reply.returncode == 0, reply.stderr
    [(_, _, ruleset)] = ruleset_calls(calls)
    assert required_checks(ruleset) == checks("*")


def test_settings_changes_only_the_checks_of_an_existing_protect_main(tmp_path: Path) -> None:
    other = {"id": 1, "name": "other", "rules": []}
    reply, calls = settings(tmp_path, "--checks", "tests lint", rulesets=[other, HAND_SET])
    assert reply.returncode == 0, reply.stderr
    [(method, path, body)] = ruleset_calls(calls)
    assert (method, path) == ("PUT", "repos/o/r/rulesets/42")
    assert body == {
        "rules": [
            *HAND_RULES[:3],
            {
                "type": "required_status_checks",
                "parameters": {
                    "strict_required_status_checks_policy": True,
                    "required_status_checks": checks("tests", "lint"),
                },
            },
        ]
    }
    assert "set: the checks protect-main requires, its other rules kept: tests lint" in reply.stdout


def test_settings_adds_checks_to_an_existing_protect_main_that_had_none(tmp_path: Path) -> None:
    without = {**HAND_SET, "rules": HAND_RULES[:3]}
    reply, calls = settings(tmp_path, "--checks", "tests", rulesets=[without])
    assert reply.returncode == 0, reply.stderr
    [(_, _, body)] = ruleset_calls(calls)
    assert body["rules"][:3] == HAND_RULES[:3]
    assert required_checks(body) == checks("tests")


def test_settings_keeps_an_existing_protect_main_without_checks(tmp_path: Path) -> None:
    reply, calls = settings(tmp_path, rulesets=[HAND_SET])
    assert reply.returncode == 0, reply.stderr
    assert ruleset_calls(calls) == []
    assert "kept: the ruleset protect-main" in reply.stdout


def test_settings_stops_when_it_cannot_read_the_rulesets(tmp_path: Path) -> None:
    reply, calls = settings(tmp_path, "--checks", "tests", rulesets="fail")
    assert reply.returncode == 1
    assert "failed: reading the repo's rulesets" in reply.stderr
    assert ruleset_calls(calls) == []
