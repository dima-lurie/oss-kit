"""The kit's own checks: the plugin's manifests are as they should be and its command reaches the scripts,
apply.sh fills every placeholder of the template into a repo and keeps a file the repo already has, settings.sh sends
GitHub the ruleset it should, to a stand-in for gh, and the workflows tell who can write to the repo from who cannot."""

import copy
import json
import re
import os
import subprocess
import sys
import textwrap
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "plugin"
KIT = PLUGIN / "bin" / "oss-kit"
TEMPLATE = PLUGIN / "template"
SETTINGS = PLUGIN / "scripts" / "settings.sh"
ACTIONS = 15368

# A stand-in for gh. It logs each call, with what it read on standard input. It answers the lookup of the repo's own
# rulesets, which must page through them, and the read of one ruleset, from the rulesets the test gives in
# GH_RULESETS, running --jq through jq as gh would (-r); any other read of them fails, and so does every call when
# GH_RULESETS is "fail". It answers the read of another setting from GH_STATE, by the end of its path: "not found" when
# the test gives none, a server error when it gives "fail", no body when it gives null. The tests of settings.sh need jq
# on the PATH.
FAKE_GH = """\
import json, os, subprocess, sys
args = sys.argv[1:]
stdin = sys.stdin.read() if "--input" in args else None
with open(os.environ["GH_LOG"], "a") as log:
    log.write(json.dumps({"args": args, "stdin": stdin}) + "\\n")
if args[0] != "api" or "-X" in args:
    sys.exit(0)
if "/rulesets" not in args[1]:
    state = json.loads(os.environ["GH_STATE"])
    setting = args[1].removeprefix("repos/o/r").removeprefix("/")
    if state.get(setting, "fail") == "fail":
        sys.exit("gh: Server Error (HTTP 500)" if setting in state else "gh: Not Found (HTTP 404)")
    if state[setting] is None:
        sys.exit(0)
    jq = args[args.index("--jq") + 1]
    sys.exit(subprocess.run(["jq", "-rc", jq], input=json.dumps(state[setting]), text=True, check=False).returncode)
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
sys.exit(subprocess.run(["jq", "-rc", jq], input=json.dumps(answer), text=True, check=False).returncode)
"""


def run(*args: str | Path, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run([str(a) for a in args], capture_output=True, text=True, check=False, cwd=ROOT, env=env)


def settings(
    tmp_path: Path, *args: str, rulesets: Sequence[dict] | str = (), state: dict | None = None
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
        "GH_STATE": json.dumps(state or {}),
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


def test_the_plugin_manifest_is_json() -> None:
    json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text())


def test_the_marketplace_installs_the_release_branch() -> None:
    marketplace = json.loads((ROOT / ".claude-plugin" / "marketplace.json").read_text())
    assert [p["source"] for p in marketplace["plugins"]] == [
        {
            "source": "git-subdir",
            "url": "https://github.com/dima-lurie/oss-kit.git",
            "path": "plugin",
            "ref": "release",
        }
    ]


def test_the_plugin_ships_the_license() -> None:
    assert (PLUGIN / "LICENSE").read_bytes() == (ROOT / "LICENSE").read_bytes()


# The repo uses its own kit. The other files the two hold under one name differ on purpose: the repo's are filled in.
@pytest.mark.parametrize(
    "name",
    [
        "ISSUE_TEMPLATE/bug.yml",
        "ISSUE_TEMPLATE/proposal.yml",
        "workflows/lock-own-threads.yml",
        "workflows/outsider-forms.yml",
        "workflows/scorecard.yml",
    ],
)
def test_the_repo_runs_the_file_the_template_ships(name: str) -> None:
    assert (ROOT / ".github" / name).read_bytes() == (TEMPLATE / ".github" / name).read_bytes()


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
    reply = run(KIT, "settings")
    assert reply.returncode == 2
    assert "usage: settings.sh" in reply.stderr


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


def requiring(*names: str) -> dict:
    """The hand-set protect-main, requiring these checks in place of its own."""
    rule = {**HAND_RULES[3], "parameters": {"required_status_checks": checks(*names)}}
    return {**HAND_SET, "rules": [*HAND_RULES[:3], rule]}


def test_settings_refuses_an_empty_or_unsafe_check_before_any_call(tmp_path: Path) -> None:
    for i, bad in enumerate((["--checks"], ["--checks", " "], ["--checks", "te\x01sts"], ["--checks", "--dry-run"])):
        reply, calls = settings(tmp_path / str(i), *bad)
        assert reply.returncode == 2, bad
        assert calls == [], bad


def test_settings_refuses_a_bad_name_to_check_before_any_call(tmp_path: Path) -> None:
    for i, bad in enumerate(([], [""], [" "], ["--dry-run"], ["Analyze\t(python)"], ["tests\nlint"], ["tests\n"])):
        reply, calls = settings(tmp_path / str(i), "--check", *bad)
        assert reply.returncode == 2, bad
        assert "check name" in reply.stderr, bad
        assert calls == [], bad


@pytest.mark.parametrize("name", ["Analyze (python)", "tests (3.12, ubuntu-latest)", "build / test"])
def test_settings_refuses_to_split_a_name_github_writes_with_a_space(tmp_path: Path, name: str) -> None:
    reply, calls = settings(tmp_path, "--checks", f"lint {name}")
    assert reply.returncode == 2
    assert "--check " in reply.stderr
    assert calls == []


# A matrix job, one of two dimensions, a called workflow's job, two spaces in a row, and a name that needs escaping.
SPACED = ["Analyze (python)", "tests (3.12, ubuntu-latest)", "build / test", "two  spaces", 'a "b" \\(env) *']


@pytest.mark.parametrize("rulesets", [[], [HAND_SET]])
def test_settings_requires_a_check_whose_name_holds_a_space(tmp_path: Path, rulesets: list[dict]) -> None:
    reply, calls = settings(tmp_path / "alone", "--check", SPACED[0], rulesets=rulesets)
    assert reply.returncode == 0, reply.stderr
    [(_, _, body)] = ruleset_calls(calls)
    assert required_checks(body) == checks(SPACED[0])

    flags = [arg for name in SPACED for arg in ("--check", name)]
    reply, calls = settings(tmp_path / "beside", *flags[:2], "--checks", "tests lint", *flags[2:], rulesets=rulesets)
    assert reply.returncode == 0, reply.stderr
    [(_, _, body)] = ruleset_calls(calls)
    assert required_checks(body) == checks(SPACED[0], "tests", "lint", *SPACED[1:])


def test_settings_adds_up_the_checks_of_every_flag(tmp_path: Path) -> None:
    reply, calls = settings(tmp_path, "--checks", "tests", "--checks", "lint")
    assert reply.returncode == 0, reply.stderr
    [(_, _, ruleset)] = ruleset_calls(calls)
    assert required_checks(ruleset) == checks("tests", "lint")


def test_a_dry_run_prints_a_name_with_a_space_as_one_check(tmp_path: Path) -> None:
    args = ("--checks", "tests", "--check", "Analyze (python)", "--dry-run")
    reply, calls = settings(tmp_path / "new", *args, state=NONE_SET)
    assert reply.returncode == 0, reply.stderr
    assert writes(calls) == []
    assert 'on the default branch, requiring: "tests", "Analyze (python)"\n' in reply.stdout

    ruleset = requiring("Analyze (python)", "tests")
    reply, _ = settings(tmp_path / "set", *args, rulesets=[ruleset], state=ALL_SET)
    assert reply.returncode == 0, reply.stderr
    assert 'protect-main requires now: "Analyze (python)", "tests"\n' in reply.stdout
    assert (
        'already set: the checks protect-main requires, its other rules kept: "tests", "Analyze (python)"\n'
        in reply.stdout
    )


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
    assert 'set: the ruleset protect-main on the default branch, requiring: "tests", "lint"' in reply.stdout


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


# Names that break JSON, or a jq program, when they are not escaped; \\( opens an expression in a jq string.
AWKWARD = ['te"sts', "te\\sts", "\\(env)", "\\t"]


def test_settings_escapes_a_check_name_when_it_creates_protect_main(tmp_path: Path) -> None:
    reply, calls = settings(tmp_path, "--checks", " ".join(AWKWARD))
    assert reply.returncode == 0, reply.stderr
    [(_, _, ruleset)] = ruleset_calls(calls)
    assert required_checks(ruleset) == checks(*AWKWARD)
    assert f"requiring: {', '.join(map(json.dumps, AWKWARD))}\n" in reply.stdout


def test_settings_escapes_a_check_name_when_it_changes_protect_main(tmp_path: Path) -> None:
    for i, ruleset in enumerate((HAND_SET, {**HAND_SET, "rules": HAND_RULES[:3]})):
        reply, calls = settings(tmp_path / str(i), "--checks", " ".join(AWKWARD), rulesets=[ruleset])
        assert reply.returncode == 0, reply.stderr
        [(_, _, body)] = ruleset_calls(calls)
        assert required_checks(body) == checks(*AWKWARD)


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
    assert 'set: the checks protect-main requires, its other rules kept: "tests", "lint"' in reply.stdout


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


# What GitHub answers for a repo that has every setting; null is an answer with no body.
ALL_SET: dict[str, Any] = {
    "": {
        "permissions": {"admin": True},
        "allow_squash_merge": True,
        "allow_merge_commit": False,
        "allow_rebase_merge": False,
        "delete_branch_on_merge": True,
        "has_wiki": False,
        "security_and_analysis": {
            "secret_scanning": {"status": "enabled"},
            "secret_scanning_push_protection": {"status": "enabled"},
        },
    },
    "private-vulnerability-reporting": {"enabled": True},
    "vulnerability-alerts": None,
    "actions/permissions/workflow": {"default_workflow_permissions": "read", "can_approve_pull_request_reviews": False},
    "actions/permissions/fork-pr-contributor-approval": {"approval_policy": "all_external_contributors"},
    "labels/proposal": {"color": "c5def5", "description": "A proposal from anyone, through the Proposal form"},
    "labels/bug": {"color": "d73a4a", "description": "A bug report from anyone, through the Bug report form"},
}
# The same for a repo that has none: the alerts and the labels are missing, so GitHub answers "not found".
NONE_SET = {
    "": {
        "permissions": {"admin": True},
        "allow_squash_merge": True,
        "allow_merge_commit": True,
        "has_wiki": True,
        "security_and_analysis": None,
    },
    "private-vulnerability-reporting": {"enabled": False},
    "actions/permissions/workflow": {"default_workflow_permissions": "write", "can_approve_pull_request_reviews": True},
    "actions/permissions/fork-pr-contributor-approval": {"approval_policy": "first_time_contributors"},
}


REPO = "squash merges only, branches deleted on merge, wiki off"
SCANNING = "secret scanning and push protection"
TOKEN = "workflow token read-only, and it approves no pull request"
# One field of ALL_SET changed, by its path, and the setting a dry run must then say it would set.
CHANGED = [
    ("", "allow_squash_merge", False, REPO),
    ("", "allow_merge_commit", True, REPO),
    ("", "allow_rebase_merge", True, REPO),
    ("", "delete_branch_on_merge", False, REPO),
    ("", "has_wiki", True, REPO),
    ("", "security_and_analysis.secret_scanning.status", "disabled", SCANNING),
    ("", "security_and_analysis.secret_scanning_push_protection.status", "disabled", SCANNING),
    ("private-vulnerability-reporting", "enabled", False, "private vulnerability reporting"),
    ("actions/permissions/workflow", "default_workflow_permissions", "write", TOKEN),
    ("actions/permissions/workflow", "can_approve_pull_request_reviews", True, TOKEN),
    (
        "actions/permissions/fork-pr-contributor-approval",
        "approval_policy",
        "first_time_contributors",
        "approval before",
    ),
    ("labels/proposal", "color", "000000", "label proposal"),
    ("labels/bug", "description", "mine", "label bug"),
]


def writes(calls: list[dict]) -> list[list[str]]:
    """Every call but the two kinds that only read: `gh repo view`, and `gh api` with no method and no field."""
    reads = (["repo", "view"], ["api"])
    flags = {"-X", "--method", "-f", "-F", "--field", "--raw-field", "--input"}
    return [
        c["args"] for c in calls if (c["args"][:2] not in reads and c["args"][:1] not in reads) or flags & {*c["args"]}
    ]


def test_a_dry_run_says_what_it_would_set_and_writes_nothing(tmp_path: Path) -> None:
    reply, calls = settings(tmp_path, "--dry-run", "--checks", "tests lint", state=NONE_SET)
    assert reply.returncode == 0, reply.stderr
    assert writes(calls) == []
    lines = reply.stdout.splitlines()
    assert [line.split(":")[0] for line in lines] == ["would set"] * 9 + ["Dry run"]
    assert lines[8] == 'would set: the ruleset protect-main on the default branch, requiring: "tests", "lint"'


def test_a_dry_run_names_the_same_settings_as_a_run(tmp_path: Path) -> None:
    dry, _ = settings(tmp_path / "dry", "--dry-run", state=NONE_SET)
    real, calls = settings(tmp_path / "real")
    assert len(writes(calls)) == 9
    assert [line.removeprefix("would ") for line in dry.stdout.splitlines()[:9]] == real.stdout.splitlines()[:9]


def test_a_dry_run_says_what_is_set_already(tmp_path: Path) -> None:
    args = ("--checks", "tests lint", "--dry-run")
    reply, calls = settings(tmp_path, *args, rulesets=[requiring("lint", "tests")], state=ALL_SET)
    assert reply.returncode == 0, reply.stderr
    assert writes(calls) == []
    assert "would set" not in reply.stdout
    assert reply.stdout.count("already set: ") == 9


def test_a_dry_run_shows_the_checks_it_would_replace(tmp_path: Path) -> None:
    reply, calls = settings(tmp_path, "--checks", 'te"sts', "--dry-run", rulesets=[HAND_SET], state=ALL_SET)
    assert reply.returncode == 0, reply.stderr
    assert writes(calls) == []
    assert 'protect-main requires now: "old"\n' in reply.stdout
    assert 'would set: the checks protect-main requires, its other rules kept: "te\\"sts"\n' in reply.stdout


def test_a_dry_run_without_checks_keeps_an_existing_protect_main(tmp_path: Path) -> None:
    reply, calls = settings(tmp_path, "--dry-run", rulesets=[HAND_SET], state=ALL_SET)
    assert reply.returncode == 0, reply.stderr
    assert writes(calls) == []
    assert "kept: the ruleset protect-main" in reply.stdout


def test_a_dry_run_stops_when_it_cannot_read_a_setting(tmp_path: Path) -> None:
    reply, calls = settings(tmp_path, "--dry-run", state={**ALL_SET, "vulnerability-alerts": "fail"})
    assert reply.returncode == 1
    assert "failed: reading: Dependabot alerts" in reply.stderr
    assert writes(calls) == []


@pytest.mark.parametrize(("setting", "field", "value", "label"), CHANGED)
def test_a_dry_run_names_the_one_setting_that_differs(
    tmp_path: Path, setting: str, field: str, value: object, label: str
) -> None:
    state = copy.deepcopy(ALL_SET)
    *parents, last = field.split(".")
    holder = state[setting]
    for parent in parents:
        holder = holder[parent]
    holder[last] = value
    reply, _ = settings(tmp_path, "--dry-run", rulesets=[HAND_SET], state=state)
    assert reply.returncode == 0, reply.stderr
    [line] = [line for line in reply.stdout.splitlines() if line.startswith("would set: ")]
    assert line.startswith(f"would set: {label}")


def test_a_dry_run_would_set_a_check_that_any_app_can_pass(tmp_path: Path) -> None:
    anyone = {"type": "required_status_checks", "parameters": {"required_status_checks": [{"context": "tests"}]}}
    ruleset = {**HAND_SET, "rules": [anyone]}
    reply, _ = settings(tmp_path, "--dry-run", "--checks", "tests", rulesets=[ruleset], state=ALL_SET)
    assert 'would set: the checks protect-main requires, its other rules kept: "tests"' in reply.stdout


def test_a_dry_run_needs_someone_who_administers_the_repo(tmp_path: Path) -> None:
    state = {**ALL_SET, "": {**ALL_SET[""], "permissions": {"admin": False}}}
    reply, calls = settings(tmp_path, "--dry-run", state=state)
    assert reply.returncode == 1
    assert "administers" in reply.stderr
    assert not reply.stdout
    assert writes(calls) == []


# The workflows that tell the repo's own people from outsiders, run as GitHub runs them: with bash -e.


def run_workflow(tmp: Path, name: str, author: str, association: str, permission: str | None) -> tuple[int, list[str]]:
    """Run the workflow's one step against a gh that knows the author's permission, or fails to read it when None.

    Returns its exit status and the gh calls that change something."""
    workflow = (TEMPLATE / ".github" / "workflows" / name).read_text()
    [script] = re.findall(r"^        run: \|\n((?:          .*\n|\n)+)", workflow, re.MULTILINE)
    log = tmp / "gh.log"
    log.write_text("")
    gh = tmp / "gh"
    answer = "exit 1" if permission is None else f"echo {permission}"
    gh.write_text(
        f'#!/bin/sh\ncase "$*" in\n"api repos/o/r/collaborators/{author}/permission --jq .permission") {answer} ;;\n'
        f'*) printf "%s\\n" "$1 $2 $3" >>"{log}" ;;\nesac\n'
    )
    gh.chmod(0o755)
    env = {
        "PATH": f"{tmp}{os.pathsep}{os.environ['PATH']}", "GH_REPO": "o/r", "NUMBER": "7", "LABELS": '["ask"]',
        "AUTHOR": author, "ASSOCIATION": association,
    }  # fmt: skip
    reply = subprocess.run(["bash", "-e", "-c", textwrap.dedent(script)], env=env, capture_output=True, check=False)
    return reply.returncode, log.read_text().splitlines()


LOCKED = ["api -X PUT"]
CLOSED = ["issue edit 7", "issue close 7", "issue comment 7"]


# GitHub reads maintain as write, and triage as read.
@pytest.mark.parametrize("association", ["MEMBER", "COLLABORATOR"])
@pytest.mark.parametrize(("permission", "writes"), [("admin", True), ("write", True), ("read", False), ("none", False)])
def test_a_member_or_collaborator_is_the_repos_own_only_with_write_access(
    tmp_path: Path, association: str, permission: str, writes: bool
) -> None:
    lock = run_workflow(tmp_path, "lock-own-threads.yml", "ann", association, permission)
    assert lock == (0, LOCKED if writes else [])
    forms = run_workflow(tmp_path, "outsider-forms.yml", "ann", association, permission)
    assert forms == (0, [] if writes else CLOSED)


@pytest.mark.parametrize("name", ["lock-own-threads.yml", "outsider-forms.yml"])
def test_a_workflow_that_cannot_read_a_permission_fails_and_changes_nothing(tmp_path: Path, name: str) -> None:
    assert run_workflow(tmp_path, name, "ann", "MEMBER", None) == (1, [])


def test_the_owner_dependabot_and_an_outsider_are_not_looked_up(tmp_path: Path) -> None:
    assert run_workflow(tmp_path, "lock-own-threads.yml", "ann", "OWNER", None) == (0, LOCKED)
    assert run_workflow(tmp_path, "lock-own-threads.yml", "dependabot[bot]", "NONE", None) == (0, LOCKED)
    assert run_workflow(tmp_path, "outsider-forms.yml", "ann", "NONE", None) == (0, CLOSED)


def condition(name: str) -> str:
    """The job's own condition, on one line. Only GitHub can evaluate it, so the tests hold its text."""
    workflow = (TEMPLATE / ".github" / "workflows" / name).read_text()
    [lines] = re.findall(r"^    if: >-\n((?:      .*\n)+)", workflow, re.MULTILINE)
    return " ".join(lines.split())


def test_the_jobs_leave_members_and_collaborators_to_their_scripts() -> None:
    assert condition("lock-own-threads.yml") == (
        """contains(fromJSON('["OWNER", "MEMBER", "COLLABORATOR"]'), """
        "github.event.issue.author_association || github.event.pull_request.author_association) "
        "|| github.event.pull_request.user.login == 'dependabot[bot]'"
    )
    assert condition("outsider-forms.yml") == (
        "github.event.issue.author_association != 'OWNER' && toJSON(github.event.issue.labels) != '[]' "
        "&& !contains(github.event.issue.labels.*.name, 'proposal') "
        "&& !contains(github.event.issue.labels.*.name, 'bug')"
    )


@pytest.mark.parametrize(
    ("name", "author", "association"),
    [
        (
            "lock-own-threads.yml",
            "github.event.issue.user.login || github.event.pull_request.user.login",
            "github.event.issue.author_association || github.event.pull_request.author_association",
        ),
        ("outsider-forms.yml", "github.event.issue.user.login", "github.event.issue.author_association"),
    ],
)
def test_the_scripts_get_the_author_from_the_event(name: str, author: str, association: str) -> None:
    # run_workflow sets these itself, so their text is held here.
    lines = (TEMPLATE / ".github" / "workflows" / name).read_text().splitlines()
    assert f"      AUTHOR: ${{{{ {author} }}}}" in lines
    assert f"      ASSOCIATION: ${{{{ {association} }}}}" in lines
