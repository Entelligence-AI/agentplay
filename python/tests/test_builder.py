"""Builder: redaction and document shape."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

from agentplay import builder as sm
from agentplay import facts, search

SECRET_PROMPT = "please fix the SECRET-PROMPT-TEXT in billing"
SECRET_ARG = "--token=hunter2-SECRET-ARG"
# Shell lines whose quoted or substituted values once leaked into `verb`: a naive
# whitespace split handed a fragment of the value to the verb. Values are fake.
LEAKY_COMMANDS = (
    ('AUTH="Bearer sk-ant-FAKE123456" curl https://x', "curl"),
    ('F="/Users/me/Application Support/secret-plan.pdf"; open "$F"', "open"),
    ('MSG="fix secret stuff" git commit', "git commit"),
    ('x=$(gh api repos/acme/LEAKREPO --jq ".a | select(.b == \\"c d\\")") && echo "$x"', "echo"),
    ("A=$'line one\\nANSI-SECRET two' make build", "make build"),
    ("env TOKEN='abc ENV-SECRET' FOO=1 npm test", "npm test"),
    ("sudo -u sudo-secret-user systemctl restart x", "systemctl"),
    ('cd "/x y/CD-SECRET" && A="p QUOTED-SECRET" pytest -q', "pytest"),
    ('"$SECRET_BIN" --flag', "sh"),
    ("$(which SUBST-SECRET) run.py", "sh"),
    ("leak(){ echo FN-SECRET; }; leak", "sh"),
    ('echo "never closes SECRET-OPEN', "echo"),
)


def _line(**d):
    return json.dumps(d) + "\n"


@pytest.fixture()
def fake_home(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    # Windows expands ~ from USERPROFILE, and VS Code paths from APPDATA.
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home))
    return home


@pytest.fixture()
def transcript(tmp_path):
    repo = tmp_path / "work" / "backend"
    (repo / ".git").mkdir(parents=True)
    (repo / ".git" / "config").write_text(
        '[remote "origin"]\n\turl = git@github.com:acme/backend.git\n'
    )
    (repo / "billing_core").mkdir()
    (repo / "billing_core" / "controller.py").write_text("x = 1\n")
    (repo / "README.md").write_text("hi\n")
    cwd = str(repo)
    ts = "2026-09-10T01:00:0{}Z"
    lines = [
        _line(
            type="user",
            timestamp=ts.format(0),
            cwd=cwd,
            message={"role": "user", "content": SECRET_PROMPT},
        ),
        _line(
            type="assistant",
            timestamp=ts.format(1),
            cwd=cwd,
            message={
                "id": "m1",
                "model": "claude-sonnet-5",
                "usage": {
                    "input_tokens": 10,
                    "cache_creation_input_tokens": 100,
                    "cache_read_input_tokens": 1000,
                    "output_tokens": 50,
                },
                "content": [
                    {
                        "type": "tool_use",
                        "id": "t1",
                        "name": "Read",
                        "input": {"file_path": f"{cwd}/billing_core/controller.py"},
                    },
                    {
                        "type": "tool_use",
                        "id": "t2",
                        "name": "Bash",
                        "input": {"command": f"cd {cwd} && git log -5 {SECRET_ARG} README.md"},
                    },
                    *(
                        {"type": "tool_use", "id": f"tl{i}", "name": "Bash", "input": {"command": c}}
                        for i, (c, _) in enumerate(LEAKY_COMMANDS)
                    ),
                    {
                        "type": "tool_use",
                        "id": "t3",
                        "name": "mcp__claude-in-chrome__navigate",
                        "input": {"url": "https://secret.example/x?token=abc"},
                    },
                    {
                        "type": "tool_use",
                        "id": "t4",
                        "name": "Skill",
                        "input": {"skill": "entloop", "args": SECRET_ARG},
                    },
                    {
                        "type": "tool_use",
                        "id": "t5",
                        "name": "Agent",
                        "input": {
                            "description": "SECRET-SUBAGENT-DESC",
                            "prompt": SECRET_PROMPT,
                            "subagent_type": "Explore",
                        },
                    },
                ],
            },
        ),
        _line(
            type="user",
            timestamp=ts.format(2),
            cwd=cwd,
            message={
                "role": "user",
                "content": [
                    {
                        "type": "tool_result",
                        "tool_use_id": "t1",
                        "content": "file body SECRET-OUTPUT",
                    },
                    {
                        "type": "tool_result",
                        "tool_use_id": "t2",
                        "content": "log",
                        "is_error": True,
                    },
                    {"type": "tool_result", "tool_use_id": "t3", "content": "ok"},
                    {"type": "tool_result", "tool_use_id": "t4", "content": "ok"},
                    {"type": "tool_result", "tool_use_id": "t5", "content": "done"},
                ],
            },
            toolUseResult={"agentId": "abc123def456789"},
        ),
        _line(
            type="assistant",
            timestamp=ts.format(3),
            cwd=cwd,
            message={
                "id": "m2",
                "model": "claude-sonnet-5",
                "usage": {"input_tokens": 5, "output_tokens": 5},
                "content": [
                    {
                        "type": "tool_use",
                        "id": "t6",
                        "name": "Edit",
                        "input": {
                            "file_path": f"{cwd}/billing_core/controller.py",
                            "old_string": "x",
                            "new_string": "SECRET-EDIT",
                        },
                    }
                ],
            },
        ),
        _line(
            type="user",
            timestamp=ts.format(4),
            cwd=cwd,
            message={
                "role": "user",
                "content": [{"type": "tool_result", "tool_use_id": "t6", "content": "ok"}],
            },
        ),
    ]
    path = tmp_path / "proj" / "11111111-2222-3333-4444-555555555555.jsonl"
    path.parent.mkdir(parents=True)
    path.write_text("".join(lines))
    sub = path.with_suffix("") / "subagents"
    sub.mkdir(parents=True)
    (sub / "agent-abc123def456789.jsonl").write_text(
        _line(
            type="assistant",
            timestamp=ts.format(2),
            cwd=cwd,
            isSidechain=True,
            message={
                "id": "s1",
                "model": "claude-haiku-4-5-20251001",
                "usage": {"input_tokens": 7, "output_tokens": 3},
                "content": [
                    {
                        "type": "tool_use",
                        "id": "u1",
                        "name": "Grep",
                        "input": {"pattern": "SECRET-PATTERN", "path": f"{cwd}/billing_core"},
                    }
                ],
            },
        )
    )
    return path


# ---------------------------------------------------------------- builder


def test_acompact_snapshot_is_not_a_subagent_lane(transcript):
    before = sm.build_claude_code_map(transcript)
    parent_llm = next(
        json.loads(line)
        for line in transcript.read_text().splitlines()
        if json.loads(line).get("type") == "assistant"
    )
    (transcript.with_suffix("") / "subagents" / "agent-acompact-0a1b2c3d.jsonl").write_text(
        _line(**{**parent_llm, "isSidechain": True})
    )
    doc = sm.build_claude_code_map(transcript)
    assert [a["id"] for a in doc["agents"]] == [a["id"] for a in before["agents"]]
    assert not any("acompact" in a["id"] for a in doc["agents"])
    assert doc["totals"]["subagents"] == 1
    assert doc["totals"]["tokens"] == before["totals"]["tokens"]


def test_workflow_subagent_gets_a_lane_without_leaking_text(transcript):
    before = sm.build_claude_code_map(transcript)
    cwd = json.loads(transcript.read_text().splitlines()[0])["cwd"]
    run = transcript.with_suffix("") / "subagents" / "workflows" / "wf_0a1b2c3d-4e5"
    run.mkdir(parents=True)
    (run / "agent-a0f1e2d3c4b5a6978.meta.json").write_text(
        json.dumps(
            {"agentType": "workflow-subagent", "description": "SECRET-WF-DESC", "workflowPhase": "SECRET-WF-PHASE"}
        )
    )
    (run / "agent-a0f1e2d3c4b5a6978.jsonl").write_text(
        _line(
            type="user",
            timestamp="2026-09-10T01:00:05Z",
            cwd=cwd,
            isSidechain=True,
            message={"role": "user", "content": "SECRET-WF-PROMPT"},
        )
        + _line(
            type="assistant",
            timestamp="2026-09-10T01:00:06Z",
            cwd=cwd,
            isSidechain=True,
            message={
                "id": "w1",
                "model": "claude-sonnet-5",
                "usage": {"input_tokens": 11, "output_tokens": 4},
                "content": [
                    {"type": "tool_use", "id": "wt1", "name": "Bash", "input": {"command": "pytest -q SECRET-WF-ARG"}}
                ],
            },
        )
        + _line(
            type="user",
            timestamp="2026-09-10T01:00:07Z",
            cwd=cwd,
            isSidechain=True,
            message={
                "role": "user",
                "content": [{"type": "tool_result", "tool_use_id": "wt1", "content": "SECRET-WF-OUTPUT"}],
            },
        )
    )
    doc = sm.build_claude_code_map(transcript)
    (lane,) = [a for a in doc["agents"] if a.get("subagentType") == "workflow-subagent"]
    assert (lane["parent"], lane["kind"]) == ("main", "subagent")
    assert [e.get("tool") for e in doc["events"] if e["agent"] == lane["id"] and e["kind"] != "llm"] == ["Bash"]
    assert doc["totals"]["subagents"] == before["totals"]["subagents"] + 1
    assert doc["totals"]["requests"] == before["totals"]["requests"] + 1
    assert doc["totals"]["tokens"] == before["totals"]["tokens"] + 15
    raw = json.dumps(doc)
    for secret in ("SECRET-WF-DESC", "SECRET-WF-PHASE", "SECRET-WF-PROMPT", "SECRET-WF-ARG", "SECRET-WF-OUTPUT"):
        assert secret not in raw


def test_builder_never_leaks_free_text(transcript):
    doc = sm.build_claude_code_map(transcript)
    # Session facts and search postings are held to the same contract as the map.
    raw = json.dumps(doc) + json.dumps(facts.compute(doc)) + json.dumps(search.postings(doc))
    for secret in (
        "SECRET-PROMPT-TEXT",
        "hunter2",
        "SECRET-ARG",
        "SECRET-OUTPUT",
        "SECRET-SUBAGENT-DESC",
        "SECRET-EDIT",
        "SECRET-PATTERN",
        "token=abc",
        "secret.example/x",
        "sk-ant-FAKE123456",
        "secret-plan",
        "Application Support",
        "fix secret stuff",
        "LEAKREPO",
        "ANSI-SECRET",
        "ENV-SECRET",
        "sudo-secret-user",
        "CD-SECRET",
        "QUOTED-SECRET",
        "SECRET_BIN",
        "SUBST-SECRET",
        "FN-SECRET",
        "SECRET-OPEN",
    ):
        assert secret not in raw, secret
    verbs = [e.get("verb") for e in doc["events"] if e.get("tool") == "Bash"]
    for _, verb in LEAKY_COMMANDS:
        assert verb in verbs, verb


_TRICKY_COMMANDS = (
    *(c for c, _ in LEAKY_COMMANDS),
    "TOKEN=\"$(cat ~/.creds | jq -r '.a b')\" ./deploy.sh --env prod",
    "X='a;b && c' Y=\"d|e\" git push origin HEAD",
    "for f in $(ls 'my dir'); do B=\"x y\" python3 \"$f\"; done",
    "if [ \"$(git status --porcelain)\" ]; then MSG='wip stuff' git stash; fi",
    "OUT=`date +%s`; A=\"`whoami` here\" ls -la",
    "P=${HOME}/a\\ b/c; cat \"$P\"",
    "K=\"unterminated value with words",
    "sudo -u deploy env A='b c' timeout 30 pytest -q",
    "(cd 'some where' && N=\"q r\" make test)",
    "git commit -m \"$(cat <<'EOF'\nDon't leak this body\nEOF\n)\"",
)


_QUOTED = r"'[^']*'|\"(?:\\.|[^\"\\])*\"|\$\((?:[^()]|\([^()]*\))*\)|`[^`]*`"
_VALUE_RE = re.compile(rf"\w+=(?:{_QUOTED}|[^\s;&|])*|{_QUOTED}")


@pytest.mark.parametrize("cmd", _TRICKY_COMMANDS)
def test_shell_verb_never_contains_an_argument_value(cmd):
    verb = sm._shell_verb(cmd)
    assert sm._VERB_SHAPE.fullmatch(verb), verb
    if verb == "sh":
        return
    # Every verb word is a word written outside any quoted value, substitution or
    # assignment — never a piece of one.
    outside = {w.rsplit("/", 1)[-1].strip("();") for w in _VALUE_RE.sub(" ", cmd).split()}
    assert set(verb.split()) <= outside, (cmd, verb)
    for m in _VALUE_RE.finditer(cmd):
        for piece in re.split(r"[\s'\"`$()=;|&{}\\/]+", m.group(0)):
            if len(piece) >= 3 and piece not in outside:
                assert piece not in verb, (cmd, verb, piece)


def test_commit_shas_are_never_file_paths(tmp_path):
    sha = "0123456789abcdef0123456789abcdef01234567"
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "app.py").write_text("x = 1\n")
    cwd = str(tmp_path)
    for cmd in (
        f"git show {sha}",
        f"git show {sha[:7]} -- src",
        # A merge-conflict marker inside a heredoc is not a redirect to a file.
        f"python3 - <<'EOF'\ns = s.index('>>>>>>> {sha}')\nEOF",
    ):
        _, paths, _, _ = sm.classify("Bash", {"command": cmd}, cwd)
        ops = sm.file_ops("Bash", {"command": cmd}, cwd)
        for p in [*paths, *ops]:
            assert sha[:7] not in p, (cmd, p)
    # Real paths still come through.
    _, paths, _, _ = sm.classify("Bash", {"command": f"git show {sha} -- src/app.py"}, cwd)
    assert paths == [str(tmp_path / "src" / "app.py")]
    assert sm.file_ops("Bash", {"command": "echo x > out.txt"}, cwd) == {str(tmp_path / "out.txt"): "create"}
    # `git rm` only takes file names, so a hex-named file is a real delete.
    assert sm.file_ops("Bash", {"command": f"git rm {sha[:12]}"}, cwd) == {str(tmp_path / sha[:12]): "delete"}


def test_content_hash_ignores_cli_version(transcript):
    a = sm.build_claude_code_map(transcript, cli_version="1")
    b = sm.build_claude_code_map(transcript, cli_version="2")
    assert sm.content_hash(a) == sm.content_hash(b)


def test_outside_repo_buckets():
    b = sm.MapBuilder()
    t = b.target("/tmp/claude-1000/x/y.html", "read")
    assert t == {"scope": "outside", "label": "/tmp (scratch)", "touch": "read"}


def test_posix_paths_stay_absolute_where_the_os_disagrees(monkeypatch):
    # Python 3.13 on Windows: a path with no drive or UNC root is not absolute.
    monkeypatch.setattr(sm.os.path, "isabs", lambda p: p[1:3] == ":\\" or p.startswith("\\\\"))
    b = sm.MapBuilder()
    t = b.target("/tmp/claude-1000/x/y.html", "read")
    assert t == {"scope": "outside", "label": "/tmp (scratch)", "touch": "read"}


# ---------------------------------------------------------------- heartbeat plan
def _gen(v):
    return lambda which, org, user: v














# ---------------------------------------------------------------- signals (scope extension)
def _jsonl(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))
    return path


def test_error_taxonomy_retries_delays_and_compaction(tmp_path):
    ts = lambda s: f"2026-09-10T01:{s // 60:02d}:{s % 60:02d}Z"  # noqa: E731

    def u(s, c, **k):
        return {"type": "user", "timestamp": ts(s), "message": {"role": "user", "content": c}, **k}

    def a(s, mid, content, **k):
        return {
            "type": "assistant",
            "timestamp": ts(s),
            "message": {
                "id": mid,
                "model": "claude-sonnet-5",
                "stop_reason": k.pop("stop", "tool_use"),
                "usage": {"input_tokens": 1, "cache_read_input_tokens": 1000, "output_tokens": 9},
                "content": content,
            },
            **k,
        }

    bash = lambda i: {  # noqa: E731
        "type": "tool_use",
        "id": i,
        "name": "Bash",
        "input": {"command": "pytest -x"},
    }  # noqa: E731
    rows = [
        u(0, "go"),
        a(
            2,
            "m1",
            [
                {"type": "thinking", "thinking": "SECRET-THOUGHT"},
                {"type": "text", "text": "SECRET-REPLY"},
                bash("b1"),
            ],
        ),
        u(
            40,
            [
                {
                    "type": "tool_result",
                    "tool_use_id": "b1",
                    "content": "Exit code 2\nSECRET-TRACE",
                    "is_error": True,
                }
            ],
        ),
        a(41, "m2", [bash("b2")]),
        u(45, [{"type": "tool_result", "tool_use_id": "b2", "content": "ok"}]),
        {
            "type": "assistant",
            "timestamp": ts(50),
            "isApiErrorMessage": True,
            "error": "rate_limit",
            "message": {
                "model": "<synthetic>",
                "content": [{"type": "text", "text": "SECRET-API"}],
            },
        },
        {
            "type": "attachment",
            "timestamp": ts(51),
            "uuid": "11111111-aaaa-bbbb-cccc-000000000001",
            "attachment": {
                "type": "hook_non_blocking_error",
                "hookName": "PostToolUse:Bash",
                "hookEvent": "PostToolUse",
                "toolUseID": "b1",
                "command": "SECRET-HOOK-CMD",
                "stderr": "SECRET-HOOK",
            },
        },
        {
            "type": "attachment",
            "timestamp": ts(51),
            "uuid": "11111111-aaaa-bbbb-cccc-000000000002",
            "attachment": {
                "type": "hook_blocking_error",
                "hookName": "Stop",
                "hookEvent": "Stop",
                "toolUseID": "turn-1",
                "blockingError": {"blockingError": "SECRET-BLOCK", "command": "SECRET-BLOCK-CMD"},
            },
        },
        {
            "type": "system",
            "subtype": "compact_boundary",
            "timestamp": ts(52),
            "compactMetadata": {
                "trigger": "auto",
                "preTokens": 900000,
                "postTokens": 20000,
                "durationMs": 9000,
            },
        },
        {
            "type": "system",
            "subtype": "model_refusal_fallback",
            "timestamp": ts(53),
            "direction": "retry",
        },
        u(54, "[Request interrupted by user]"),
        a(300, "m3", [{"type": "text", "text": "done"}], stop="end_turn"),
    ]
    doc = sm.build_claude_code_map(_jsonl(tmp_path / "p" / "s.jsonl", rows))
    evs = doc["events"]
    first, retry = [e for e in evs if e.get("tool") == "Bash"]
    assert first["err"] and first["errClass"] == "exit_code" and first["exitCode"] == 2
    assert retry["retryOf"] == first["seq"] and retry["attempt"] == 2 and not retry["err"]
    sig = {(e["source"], e["errClass"]) for e in evs if e["kind"] == "error"}
    assert sig == {
        ("llm", "rate_limit"),
        ("hook", "hook_error"),
        ("hook", "hook_blocking"),
        ("llm", "refusal_fallback"),
        ("orchestration", "interrupted"),
    }
    comp = next(e for e in evs if e["kind"] == "compaction")
    assert (comp["trigger"], comp["preTokens"], comp["postTokens"], comp["ms"]) == (
        "auto",
        900000,
        20000,
        9000,
    )
    llm1 = next(e for e in evs if e["kind"] == "llm")
    assert (
        llm1["thinking"] is True
        and llm1["toolCalls"] == 1
        and llm1["textChars"] == len("SECRET-REPLY")
    )
    assert llm1["latency"] == 2000 and llm1["stop"] == "tool_use"
    delays = [e for e in evs if e["kind"] == "delay"]
    assert {d["cause"] for d in delays} >= {"tool", "llm"}  # 38 s pytest, 246 s to the last reply
    t = doc["totals"]
    assert t["retries"] == 1 and t["compactions"] == 1 and t["errorsBySource"]["llm"] == 2
    assert t["errors"] == sum(t["errorsBySource"].values())
    hooks = {e["hook"]: e for e in evs if e.get("source") == "hook"}
    post, stop = hooks["PostToolUse:Bash"], hooks["Stop"]
    assert (post["hookEvent"], post["srcUuid"]) == ("PostToolUse", "11111111-aaaa-bbbb-cccc-000000000001")
    assert post["ref"] == first["seq"]  # the failed Bash call that triggered it
    assert (stop["hookEvent"], stop["srcUuid"]) == ("Stop", "11111111-aaaa-bbbb-cccc-000000000002")
    assert "ref" not in stop  # a turn id, not one of our tool events
    raw = json.dumps(doc)
    for secret in (
        "SECRET-THOUGHT",
        "SECRET-REPLY",
        "SECRET-TRACE",
        "SECRET-API",
        "SECRET-HOOK",
        "SECRET-BLOCK",
    ):
        assert secret not in raw, secret


def test_tool_without_result_is_flagged(tmp_path):
    rows = [
        {
            "type": "assistant",
            "timestamp": "2026-09-10T01:00:00Z",
            "message": {
                "id": "m",
                "model": "claude-sonnet-5",
                "usage": {"output_tokens": 1},
                "content": [
                    {
                        "type": "tool_use",
                        "id": "t",
                        "name": "Bash",
                        "input": {"command": "sleep 999"},
                    }
                ],
            },
        }
    ]
    doc = sm.build_claude_code_map(_jsonl(tmp_path / "q" / "s.jsonl", rows))
    ev = next(e for e in doc["events"] if e.get("tool") == "Bash")
    assert ev["err"] and ev["errClass"] == "no_result"


@pytest.mark.parametrize(
    ("text", "cls", "code"),
    [
        ("Exit code 137", "exit_code", 137),
        ("<tool_use_error>InputValidationError: x", "validation", None),
        ("The user doesn't want to proceed", "permission_denied", None),
        ("Command timed out", "timeout", None),
        ("claude-opus-5 is temporarily unavailable", "model_unavailable", None),
        ("weird", "other", None),
        # Codex exec output: exit line comes after the header lines.
        ("Chunk ID: ab12\nWall time: 0.4 seconds\nProcess exited with code 1\nOutput:\nboom", "exit_code", 1),
        ("Process exited with code 0\nOutput:\nnot found", "not_found", None),
        # Gemini CLI and Command Code exit lines.
        ("Output: FAIL src/timeout.test.ts\nExit Code: 1", "exit_code", 1),
        ("Exit code: 127\nsh: pnpm: command not found", "exit_code", 127),
        ("Process exited with code -1", "exit_code", -1),
        # JSON exit codes are read by the parser, not from text.
        ('{"output": "x", "metadata": {"exit_code": 2}}', "other", None),
        ("apply_patch verification failed: Failed to find expected lines", "patch_failed", None),
        # Claude Code approval prompts and auto-mode denials.
        ("This Bash command contains multiple operations. The following part requires approval: rm x", "needs_approval", None),
        ("A variable in this command can't be checked before it runs", "needs_approval", None),
        ("Commands that change directories and perform write operations require explicit approval to ensure paths are evaluated correctly.", "needs_approval", None),
        ("Commands that change directories and write via output redirection require explicit approval to ensure paths are evaluated correctly.", "needs_approval", None),
        ("The banner says large transfers require explicit approval", "other", None),
        # Generic approval wording from a tool's own output is not Claude Code's refusal.
        ("Error: deploys to prod require explicit approval from an admin", "other", None),
        ("Permission for this action was denied by the Claude Code auto mode classifier.", "needs_approval", None),
        ("Contains brace with quote character (expansion obfuscation)", "needs_approval", None),
        ("Claude requested permissions to write to /tmp/x.py, but you haven't granted it yet.", "permission_denied", None),
        ("Tool permission request aborted", "interrupted", None),
        ("Output redirection to 'x.log' needs approval.", "needs_approval", None),
        ("Permission to use Bash with command rm -rf x has been denied.", "permission_denied", None),
        ("The user doesn't want to take this action right now. STOP what you are doing", "permission_denied", None),
        ("cd /etc was blocked. For security, Claude Code may only change directories", "needs_approval", None),
        ("Permission for this command was denied by a built-in Claude Code safety check (the prompt timed out)", "needs_approval", None),
        # Ordinary text that only looks like a class.
        ("Merge blocked: pull request requires approval from code owners", "other", None),
        ("HTTP 405 Method Not Allowed", "other", None),
        ("Pull request needs approval.", "other", None),
        ("<tool_use_error>Blocked: sleep 150 followed by: curl x. To wait, use run_in_background: true.</tool_use_error>", "needs_approval", None),
        ("PreToolUse:Bash hook error: [guard.sh]: Blocked: no prod db", "blocked", None),
        ("PreToolUse:Bash hook error: [g]: Blocked: this command requires approval from ops", "blocked", None),
        ("The server-side auto mode classifier reviewed it and declined.", "needs_approval", None),
        ("<tool_use_error>Error: No such tool available: mcp__x__y</tool_use_error>", "not_found", None),
        ("sed command requires approval (contains potentially dangerous operations)", "needs_approval", None),
        # A huge number is not an exit code (and must not crash int()).
        ("Process exited with code " + "9" * 5000, "other", None),
        ("Exit code 3221225477\nSegmentation fault", "exit_code", 3221225477),
        ('{"error": "Not Found"}', "not_found", None),
        ("<error>Command was aborted before completion</error>", "interrupted", None),
        # A grep quoting an exit code is not an exit code.
        ("""This command requires approval: grep '"exit_code": 1' log""", "needs_approval", None),
    ],
)
def test_classify_tool_error(text, cls, code):
    assert sm.classify_tool_error(text) == (cls, code)


@pytest.mark.parametrize(
    ("server", "text", "cls"),
    [
        ("claude-in-chrome", 'The accessibility tree does not contain a "Start button".', "browser"),
        ("Claude_Browser", "Failed to navigate: Navigation rejected.", "browser"),
        ("playwright", "Element not found", "browser"),
        ("claude-in-chrome", "Request timed out", "browser"),
        # Claude Code's own wrapper still wins on a browser tool.
        ("claude-in-chrome", "The user doesn't want to proceed", "permission_denied"),
        ("claude-in-chrome", "InputValidationError: url is required", "validation"),
        ("claude-in-chrome", "PreToolUse:navigate hook error: [guard.sh]: Blocked: no external sites", "blocked"),
        # Page text the model wrote is not a refusal, whatever words it uses.
        ("claude-in-chrome", "The Submit button is blocked by a cookie consent overlay.", "browser"),
        ("claude-in-chrome", "Pasting is not allowed in this field.", "browser"),
        ("claude-in-chrome", "The form shows invalid input on the email field.", "browser"),
        ("claude-in-chrome", "Transfers over $500 require explicit approval.", "browser"),
        ("claude-in-chrome", "Element 'Approve' needs approval.", "browser"),
        # Claude Code's own auto-mode refusal still wins on a browser tool.
        ("claude-in-chrome", "Permission for this action was denied by the Claude Code auto mode classifier.",
         "needs_approval"),
        ("remote-devices Claude_Browser", "Element missing", "browser"),
        ("claude-in-chrome", "The following part requires approval: rm -rf x", "needs_approval"),
        ("playwright", "A variable in this command can't be checked before it runs", "needs_approval"),
        # The extension's own site-permission refusal is a denial, not a page failure.
        ("claude-in-chrome", "Permission denied for this action on this domain", "permission_denied"),
        ("claude-in-chrome", "Permission denied for reading page content on this domain", "permission_denied"),
        ("claude-in-chrome", "Permission denied for reading pages on this domain", "permission_denied"),
        ("browserbasehq", "Element missing", "browser"),
        ("chromium-mcp", "Element missing", "browser"),
        ("selenium", "Element missing", "browser"),
        ("playwright.local", "Element missing", "browser"),
        ("chromadb", "weird", "other"),
        # The same words inside page text the model wrote are not the extension's refusal.
        ("playwright", "The page says: Permission denied for users on this domain", "browser"),
        ("claude-in-chrome", "The page says: Permission denied, please log in.", "browser"),
        ("browsermcp", "Element missing", "browser"),
        ("mcp-server-browserbase", "Element missing", "browser"),
        ("browserless", "Element missing", "browser"),
        ("hyperbrowser", "Element missing", "browser"),
        ("stagehand", "Element missing", "browser"),
        ("chrome-devtools", "Element missing", "browser"),
        # Not browser servers, though a tool name might say "browser" or "preview".
        (None, "Failed to navigate: Navigation rejected.", "other"),
        ("vercel", "Project not found", "not_found"),
        ("filesystem", "weird", "other"),
        ("filebrowser", "weird", "other"),
        ("browserstack", "weird", "other"),
        ("github", "GitHub API error: 404 Not Found", "not_found"),
    ],
)
def test_classify_tool_error_browser_tools(server, text, cls):
    assert sm.classify_tool_error(text, server)[0] == cls


# ---------------------------------------------------------------- misc detection
@pytest.mark.parametrize(
    ("cmd", "kind"),
    [
        ("pytest -q", "verify"),
        ("uv run pytest tests/", "verify"),
        ("python -m pytest -x", "verify"),
        (".venv/bin/pytest", "verify"),
        ("cd /x && FOO=1 npm test", "verify"),
        ("timeout 300 cargo test", "verify"),
        ("uvx ruff check src", "verify"),
        ("echo pytest", "exec"),
        ('git commit -m "run pytest; ruff"', "exec"),
        ("git commit -m 'fix pytest'", "exec"),
        ("grep -r pytest .", "search"),
    ],
)
def test_verify_only_matches_the_command_word(cmd, kind):
    assert sm.classify("Bash", {"command": cmd}, None)[0] == kind


def test_canonical_search_and_read_names_get_the_map_kind_metrics_counts():
    # tool_taxonomy maps other agents' directory listings, semantic searches and
    # notebook reads onto these names; the map must bucket them as metrics does.
    from agentplay._core.ingestion.coding_agent import metrics

    for tool in metrics.SEARCH_TOOLS:
        assert sm.classify(tool, {}, None)[0] == "search", tool
    for tool in metrics.READ_TOOLS:
        assert sm.classify(tool, {}, None)[0] == "read", tool


@pytest.mark.parametrize(
    ("tool", "inp", "expected"),
    [
        ("ListDir", {"path": "src"}, ("search", ["/repo/src"], "hit")),
        ("ListDir", {"dir_path": "src"}, ("search", ["/repo/src"], "hit")),
        ("ListDir", {"file_path": "src"}, ("search", ["/repo/src"], "hit")),
        ("Search", {"query": "where is auth"}, ("search", [], "hit")),
        ("NotebookRead", {"notebook_path": "nb.ipynb"}, ("read", ["/repo/nb.ipynb"], "read")),
    ],
)
def test_listdir_search_and_notebook_read_targets(tool, inp, expected):
    assert sm.classify(tool, inp, "/repo")[:3] == expected


def test_repo_dot_claude_stays_repo_relative(tmp_path, fake_home):
    repo = tmp_path / "work" / "svc"
    (repo / ".git").mkdir(parents=True)
    (repo / ".claude").mkdir()
    (repo / ".claude" / "rules.md").write_text("x")
    b = sm.MapBuilder()
    t = b.target(str(repo / ".claude" / "rules.md"), "read")
    assert "file" in t and b.files[t["_key"]]["path"] == ".claude/rules.md"
    home_t = b.target(str(fake_home / ".claude" / "skills" / "x" / "SKILL.md"), "read")
    assert home_t["scope"] == "outside" and "file" not in home_t


@pytest.mark.parametrize(
    ("url", "host"),
    [
        ("https://SECRET:pw@api.example.com:8443/x?q=1#f", "api.example.com"),
        ("https://SECRET@api.example.com/x", "api.example.com"),
        ("http://docs.python.org/3/", "docs.python.org"),
        ("how to parse urls", "search"),
        ("https://[::1", "search"),
    ],
)
def test_web_host_never_carries_credentials(url, host):
    b = sm.MapBuilder()
    ev = b.tool_event(tool="WebFetch", inp={"url": url}, cwd=None, agent="main", ts=1.0)
    assert ev["host"] == host and "SECRET" not in json.dumps(ev)


def test_derived_delays_respect_max_events(monkeypatch):
    monkeypatch.setattr(sm, "MAX_EVENTS", 10)
    b = sm.MapBuilder()
    for i in range(10):
        ev = b.tool_event(
            tool="Bash", inp={"command": "make"}, cwd=None, agent="main", ts=100.0 * i
        )
        ev["dur"] = sm.TOOL_DELAY_MS * 2
    doc = b.finish(session={"id": "s", "agentTool": "claude-code"})
    assert len(doc["events"]) == 10
    assert doc["session"]["truncated"] is True
    assert all(e["kind"] != "delay" or isinstance(e.get("ref"), int) for e in doc["events"])


def test_event_cap_keeps_the_first_events_and_whole_session_totals(tmp_path):
    from datetime import UTC, datetime, timedelta

    t0 = datetime(2026, 9, 10, 1, 0, tzinfo=UTC)
    usage = {
        "input_tokens": 10,
        "cache_creation_input_tokens": 100,
        "cache_read_input_tokens": 1000,
        "output_tokens": 50,
    }
    requests, calls_each = 210, 100
    lines = []
    for m in range(requests):
        ids = [f"t{m}-{i}" for i in range(calls_each)]
        last = m == requests - 1
        lines.append(
            _line(
                type="assistant",
                timestamp=(t0 + timedelta(seconds=2 * m)).isoformat(),
                message={
                    "id": f"m{m}",
                    "model": "claude-sonnet-5",
                    "usage": usage,
                    "content": [
                        {"type": "tool_use", "id": i, "name": "Bash", "input": {"command": "true"}}
                        for i in ids
                    ],
                },
            )
        )
        lines.append(
            _line(
                type="user",
                timestamp=(t0 + timedelta(seconds=2 * m + 1)).isoformat(),
                message={
                    "role": "user",
                    "content": [
                        {"type": "tool_result", "tool_use_id": i, "content": "x", "is_error": last}
                        for i in ids
                    ],
                },
            )
        )
    path = tmp_path / "big.jsonl"
    path.write_text("".join(lines))

    doc = sm.build_claude_code_map(path)

    one = sm.estimate_cost_usd("claude-sonnet-5", 10, 100, 1000, 50)
    t = doc["totals"]
    assert t["calls"] == requests * calls_each > sm.MAX_EVENTS
    assert t["requests"] == requests
    assert t["errors"] == calls_each
    assert t["tokens"] == requests * 1160
    assert t["outputTokens"] == requests * 50
    assert t["costUsd"] == pytest.approx(requests * one, abs=1e-3) and t["costUsd"] > 0
    assert doc["session"]["models"] == ["claude-sonnet-5"]
    assert doc["session"]["durationMs"] == 2 * (requests - 1) * 1000
    assert doc["session"]["truncated"] is True
    evs = doc["events"]
    assert len(evs) == sm.MAX_EVENTS
    assert {e["kind"] for e in evs} >= {"llm", "exec"}
    assert evs[-1]["t"] < doc["session"]["durationMs"]


def _span(span_id, name, start, end=None, parent=None, **attrs):
    return SimpleNamespace(
        span_id=span_id,
        name=name,
        start_time=start,
        end_time=end,
        parent_id=parent,
        status_code="OK",
        attributes=attrs,
    )


def test_spans_zero_usage_turn_counts_and_tool_duration():
    from datetime import UTC, datetime, timedelta

    t0 = datetime(2026, 9, 10, 1, 0, tzinfo=UTC)
    spans = [
        _span("t1", "Turn 1", t0, **{"llm.model_name": "cursor-fast"}),
        _span(
            "c1",
            "Shell",
            t0 + timedelta(seconds=1),
            t0 + timedelta(seconds=1 + sm.TOOL_DELAY_MS / 1000 * 2),
            parent="t1",
            **{"tool.name": "Bash", "input.value": json.dumps({"command": "make"})},
        ),
    ]
    doc = sm.build_map_from_spans(spans, session_id="local:cursor:x", agent_tool="cursor")
    assert doc["totals"]["requests"] == 1
    llm = next(e for e in doc["events"] if e["kind"] == "llm")
    assert (llm["in"], llm["out"], llm["model"]) == (0, 0, "cursor-fast")
    tool = next(e for e in doc["events"] if e.get("tool") == "Bash")
    assert tool["dur"] == sm.TOOL_DELAY_MS * 2
    assert any(e["kind"] == "delay" and e.get("cause") == "tool" for e in doc["events"])


def test_spans_all_untimestamped_falls_back_to_started_at_hint():
    """A tiny Cursor/Codex session where no span carries a timestamp (for example a
    3-event Cursor session) must still get a real
    ``startedAt``. Without one the map has no start time, even though the
    build itself "succeeded"."""
    spans = [
        _span("t1", "Turn 1", None, **{"llm.model_name": "default"}),
        _span("c1", "Shell", None, None, parent="t1", **{"tool.name": "Bash", "input.value": "{}"}),
    ]
    hint = 1_757_000_000.0  # arbitrary fixed epoch seconds, stands in for the source file's mtime
    doc = sm.build_map_from_spans(
        spans, session_id="local:cursor:x", agent_tool="cursor", started_at_hint=hint
    )
    assert doc["session"]["startedAt"] == sm._iso(hint)
    # Without the hint the old (broken) behaviour is preserved — never silently
    # invent a timestamp when nothing at all is known about when this happened.
    doc_no_hint = sm.build_map_from_spans(spans, session_id="local:cursor:y", agent_tool="cursor")
    assert doc_no_hint["session"]["startedAt"] is None














def test_estimate_cost_applies_the_long_context_tier_per_request():
    # gpt-6-luna: $0.10 in / $0.50 out / $0.01 read / $0.125 write per 1M;
    # >272K cache-inclusive input bills the WHOLE request at 2x in, 1.5x out.
    at_threshold = sm.estimate_cost_usd("gpt-6-luna", 272_000, 0, 0, 1_000_000)
    assert at_threshold == pytest.approx(0.0272 + 0.5)

    long = sm.estimate_cost_usd("gpt-6-luna", 200_000, 50_000, 30_000, 1_000_000)
    # input 200K*0.20 + write 50K*0.25 + read 30K*0.02 + out 1M*0.75, per 1M
    assert long == pytest.approx(0.04 + 0.0125 + 0.0006 + 0.75)

    # A card without a long-context tier keeps its base rates at any size.
    assert sm.estimate_cost_usd("gpt-5.6-luna", 400_000, 0, 0, 0) == pytest.approx(0.08)


def test_a_turn_aggregate_is_not_billed_at_the_long_context_tier():
    # Two 200K gpt-6-luna requests in one turn: each is below 272K, so neither
    # is long-context -- the 400K turn sum must not trip the tier (review finding).
    events = [
        {"model": "gpt-6-luna", "input_tokens": 200_000, "output_tokens": 0},
        {"model": "gpt-6-luna", "input_tokens": 200_000, "output_tokens": 0},
    ]
    assert sm._cost_from_events("gpt-6-luna", events) == pytest.approx(0.04)
    # Without per-request events, an aggregate is priced at base rates.
    assert sm.estimate_cost_usd(
        "gpt-6-luna", 400_000, 0, 0, 0, single_request=False
    ) == pytest.approx(0.04)
    # One genuinely long request inside the turn still gets the tier.
    events.append({"model": "gpt-6-luna", "input_tokens": 300_000, "output_tokens": 0})
    assert sm._cost_from_events("gpt-6-luna", events) == pytest.approx(0.04 + 0.06)


def test_one_hour_cache_writes_are_priced_at_twice_input():
    # claude-opus-5-5: $4 in / $20 out / $0.20 read / $5 5m write / $8 1h write per 1M.
    assert sm.estimate_cost_usd(
        "claude-opus-5-5", 0, 0, 0, 0, cache_write_1h=1_000_000
    ) == pytest.approx(8.0)
    # The span path keeps the 5m/1h split instead of summing it at the 5m rate.
    events = [
        {
            "model": "claude-opus-5-5",
            "input_tokens": 0,
            "cache_write_5m_tokens": 1_000_000,
            "cache_write_1h_tokens": 1_000_000,
            "output_tokens": 0,
        }
    ]
    assert sm._cost_from_events("claude-opus-5-5", events) == pytest.approx(5.0 + 8.0)


def test_claude_code_cost_reads_the_nested_cache_ttl_split(tmp_path):
    from datetime import UTC, datetime, timedelta

    t0 = datetime(2026, 9, 10, 1, 0, tzinfo=UTC)
    base = {
        "input_tokens": 1_000,
        "cache_creation_input_tokens": 100_000,
        "cache_read_input_tokens": 1_000_000,
        "output_tokens": 10_000,
    }
    usages = [
        # Only 1h writes, the shape current Claude Code transcripts carry.
        {**base, "cache_creation": {"ephemeral_5m_input_tokens": 0, "ephemeral_1h_input_tokens": 100_000}},
        # A 5m/1h mix.
        {**base, "cache_creation": {"ephemeral_5m_input_tokens": 40_000, "ephemeral_1h_input_tokens": 60_000}},
        # No split (older transcripts): every write stays at the 5m rate.
        base,
    ]
    path = tmp_path / "ttl.jsonl"
    path.write_text(
        "".join(
            _line(
                type="assistant",
                timestamp=(t0 + timedelta(seconds=m)).isoformat(),
                message={"id": f"m{m}", "model": "claude-opus-5-5", "usage": u, "content": []},
            )
            for m, u in enumerate(usages)
        )
    )

    doc = sm.build_claude_code_map(path)

    # fresh 1K*$4 + read 1M*$0.20 + out 10K*$20, per 1M, in every request.
    rest = 0.004 + 0.2 + 0.2
    costs = [e["cost"] for e in doc["events"] if e["kind"] == "llm"]
    assert costs == pytest.approx([rest + 0.8, rest + 0.2 + 0.48, rest + 0.5])
    assert doc["totals"]["costUsd"] == pytest.approx(sum(costs), abs=1e-3)


def test_spans_turn_aggregate_prices_its_one_hour_writes():
    from datetime import UTC, datetime

    spans = [
        _span(
            "t1",
            "Turn 1",
            datetime(2026, 9, 10, 1, 0, tzinfo=UTC),
            **{
                "llm.model_name": "claude-opus-5-5",
                "llm.token_count.cache_write": 1_000_000,
                "llm.token_count.cache_write_1h": 1_000_000,
            },
        ),
    ]
    doc = sm.build_map_from_spans(spans, session_id="local:claude_code:x", agent_tool="claude_code")
    llm = next(e for e in doc["events"] if e["kind"] == "llm")
    assert llm["cost"] == pytest.approx(8.0)








@pytest.mark.parametrize(
    ("cmd", "verb"),
    [
        ("for a in 1; do " * 5 + "pytest; " + "done; " * 5, "for"),  # deeper than the walk: no crash
        ("cd a; " * 8 + "pytest -q", "pytest"),  # the walk's last step still reaches the command
        ("A=1; " * 3 + "cd x && make test", "make test"),
    ],
)
def test_shell_verb_survives_deep_nesting_and_long_setup(cmd, verb):
    assert sm._shell_verb(cmd) == verb


def test_hex_named_files_are_still_file_operations():
    ops = sm.file_ops("Bash", {"command": "rm deadbeef1 && echo x > cafe1234"}, "/repo")
    assert ops.get(os.path.normpath("/repo/deadbeef1")) == "delete"
    assert ops.get(os.path.normpath("/repo/cafe1234")) == "create"


def test_claude_transcript_errors_get_classes_from_mcp_server_and_text(tmp_path):
    ts = lambda s: f"2026-09-10T01:00:{s:02d}Z"  # noqa: E731
    calls = [
        ("c1", "mcp__claude-in-chrome__find", {"query": "Start"}, 'The accessibility tree does not contain "Start".'),
        ("c2", "mcp__vercel__get_preview_url", {}, "Project not found"),
        ("c3", "Bash", {"command": "python - <<'PY'"}, "A variable in this command can't be checked before it runs"),
        ("c4", "Bash", {"command": "rm -rf x"}, "Permission to use Bash with command rm -rf x has been denied."),
        ("c5", "mcp__remote-devices__Claude_Browser__click", {}, "Element missing"),
        ("c6", "Bash", {"command": "echo $X"}, "A variable in this command can't be checked before it runs"),
    ]
    rows = [{"type": "user", "timestamp": ts(0), "message": {"role": "user", "content": "go"}}]
    for n, (cid, name, inp, err) in enumerate(calls):
        rows.append({
            "type": "assistant",
            "timestamp": ts(2 * n + 1),
            "message": {
                "id": f"m{n}",
                "model": "claude-sonnet-5",
                "stop_reason": "tool_use",
                "usage": {"input_tokens": 1, "output_tokens": 1},
                "content": [{"type": "tool_use", "id": cid, "name": name, "input": inp}],
            },
        })
        rows.append({
            "type": "user",
            "timestamp": ts(2 * n + 2),
            "message": {
                "role": "user",
                "content": [{"type": "tool_result", "tool_use_id": cid, "content": err, "is_error": True}],
            },
        })
    path = tmp_path / "p" / "s.jsonl"
    path.parent.mkdir(parents=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))
    doc = sm.build_claude_code_map(path)
    got = [e["errClass"] for e in doc["events"] if e.get("err") and e.get("kind") != "error"]
    assert got == ["browser", "not_found", "needs_approval", "permission_denied", "browser", "needs_approval"]


def test_approval_refusal_near_the_end_is_not_a_blocked_outcome():
    # Claude Code asks before running; agents usually rewrite the command and go on.
    evs = [{"kind": "exec", "seq": 0, "err": True, "errClass": "needs_approval"},
           {"kind": "exec", "seq": 1, "err": False}]
    assert sm.classify_outcome(evs, "") != "blocked"
    assert sm.classify_outcome([{**evs[0], "errClass": "permission_denied"}, evs[1]], "") == "blocked"


# ---------------------------------------------------------------- shell file ops (F2)
# A shell command's file changes are read the way the shell reads it: heredoc bodies
# are content, quoted text is one argument, pipes and redirects are operators. Each
# case below once produced fake "edited"/"deleted" files in real sessions.
@pytest.mark.parametrize(
    "cmd, expected",
    [
        # pipes and redirects are not file names
        ("rm -f old.log 2>&1 | tail -5", {"old.log": "delete"}),
        ("mv a.txt b.txt 2>&1 | tail -3", {"a.txt": "rename-from", "b.txt": "rename-to"}),
        ("cp src.txt dst.txt | cat", {"dst.txt": "create"}),
        ("touch a.txt 2>/dev/null", {"a.txt": "create"}),
        ("rm -f a.txt > /dev/null", {"a.txt": "delete"}),
        ("rm -rf .next 2>&1 | tail -1; ls | grep next", {".next": "delete"}),
        ("cp src/x.ts /dev/null", {}),
        # quoted text is one argument, not commands
        ('git commit -m "fix login; rm old banner"', {}),
        ('echo "use a > b to redirect"', {}),
        ('python3 -c "print(1 if x > limit else 0)"', {}),
        ("""node -e "const ev = 1; console.log(Math.floor(ev))" > out.txt""", {"out.txt": "create"}),
        # commands run on another machine or in a container change nothing here
        ("ssh prod 'cd /app && rm -rf cache'", {}),
        ('docker exec web sh -c "cd /app; rm -rf node_modules"', {}),
        ('gcloud compute ssh vm --command "cd /srv; rm -f app.log 2>&1 | tail -3"', {}),
        ("ssh vm 'cat /tmp/x' 2>&1 | tail -3 > local.json", {"local.json": "create"}),
        # a local `bash -c` script does run here
        ('bash -c "rm -f gone.txt"', {"gone.txt": "delete"}),
        # heredoc bodies are file content, not commands
        ("cat > clean.sh <<'EOF'\nrm -rf logs cache\nEOF", {"clean.sh": "create"}),
        ("cat > t.js <<'EOF'\nif (a >b) { x() }\nconsole.log(y)\nEOF", {"t.js": "create"}),
        (
            "cat >> t.py <<'EOF'\ndef f() -> None:\n    pass\nEOF\nrm -f stale.py",
            {"t.py": "modify", "stale.py": "delete"},
        ),
        ("python3 - <<'EOF' > out.json\nprint({'a': 1 > 0})\nEOF", {"out.json": "create"}),
        ("cat <<-EOF > x.txt\n\trm y\n\tEOF\ntouch z", {"x.txt": "create", "z": "create"}),
        # `"$( … )"` is shell again: a heredoc in a commit or PR body is still content
        ("git commit -m \"$(cat <<'EOF'\nTreat \"<\" and \">\" as operators\nEOF\n)\"", {}),
        ("gh pr create --body \"$(cat <<'EOF'\n- Stop recording \"2>&1\" as a file\nEOF\n)\"", {}),
        ("git commit -m \"$(cat <<'EOF'\nHandle \"x > y\"\nEOF\n)\" && rm old.txt", {"old.txt": "delete"}),
        ('echo "today: $(date) > not a file" > log.txt', {"log.txt": "create"}),
        # comparisons are not redirects
        ("if [[ $a > $b ]]; then echo hi; fi", {}),
        ("i=$((i > 2 ? 1 : 0)); echo $i", {}),
        ('python3 -c "print(open(open_p()).read())" > o.txt', {"o.txt": "create"}),
        # quoted or escaped punctuation is text, not syntax
        ('grep -n ">" src/app.ts', {}),
        ("grep -rn '>>' src/ && cut -d '>' -f2 names.txt", {}),
        ("echo ';' rm x; echo \\> y; echo \\; rm z", {}),
        ('grep "[[" f > out.txt', {"out.txt": "create"}),
        ("echo $((1<<2))\ntouch x", {"x": "create"}),
        # quoted brackets, parens and globs are part of the name (Next.js routes)
        ('rm -rf "src/app/[id]/page.tsx"', {"src/app/[id]/page.tsx": "delete"}),
        ("mv 'app/[id]/a.tsx' 'app/[id]/b.tsx'", {"app/[id]/a.tsx": "rename-from", "app/[id]/b.tsx": "rename-to"}),
        ("rm src/app/\\[id\\]/page.tsx", {"src/app/[id]/page.tsx": "delete"}),
        ('git rm -q -r "src/app/api/x/[blockId]/step-b"', {"src/app/api/x/[blockId]/step-b": "delete"}),
        ('rm -f *.log; rm "*.log"', {"*.log": "delete"}),
        ("cat > x.sh <<\\EOF\nrm y\nEOF\ntouch after", {"x.sh": "create", "after": "create"}),
        # case patterns and script wrappers
        ('bash -o pipefail -c "rm a.txt"', {"a.txt": "delete"}),
        ('powershell -ExecutionPolicy Bypass -Command "rm b.txt"', {"b.txt": "delete"}),
        ("case $x in (a|b) rm a.txt ;; *) rm b.txt ;; esac", {"a.txt": "delete", "b.txt": "delete"}),
        ('powershell -Command "echo 1 > b.txt"', {"b.txt": "create"}),
        ('env FOO=1 bash -lc "rm q.txt"', {"q.txt": "delete"}),
        # comments are not commands
        ("npm run build  # then rm -rf dist", {}),
        # `&&` inside `[[ … ]]` doesn't end the test
        ("[[ $a > 1.0 && $b > lim ]] && echo ok", {}),
        # `git rm --cached` only unstages; option values are not files
        ("git rm -r --cached node_modules && git rm old.txt", {"old.txt": "delete"}),
        ('touch -d "2 days ago" x; touch -r ref.txt y', {"x": "create", "y": "create"}),
        ("mv -t dest a b; cp -t dest a b", {}),
    ],
)
def test_shell_file_ops_reads_commands_like_the_shell(cmd, expected):
    got = sm.file_ops("Bash", {"command": cmd}, "/repo")
    assert got == {os.path.normpath(f"/repo/{p}"): op for p, op in expected.items()}


@pytest.mark.parametrize(
    "cmd, expected",
    [
        # `cd` applies to everything after it, redirects included
        ("cd apps/web && cat > scripts/a.ts <<'EOF'\nx\nEOF", {"/repo/apps/web/scripts/a.ts": "create"}),
        ("touch a; cd /tmp; rm b", {"/repo/a": "create", "/tmp/b": "delete"}),
        # a variable set earlier in the same command resolves
        ("S=/tmp/s; cat > $S/sa.py <<'EOF'\nrm -rf x\nEOF", {"/tmp/s/sa.py": "create"}),
        ("D=/a; P=${D}/pr; cd $P && mv 49.jpg 49c.jpg", {"/a/pr/49.jpg": "rename-from", "/a/pr/49c.jpg": "rename-to"}),
        ("export O=/out; cp x $O/y", {"/out/y": "create"}),
        # a quoted or escaped `~` is a literal folder name; only a bare `~` is home
        ('touch "~/notes.md"; rm \\~/x', {"/repo/~/notes.md": "create", "/repo/~/x": "delete"}),
        ('D="~/x"; touch $D/f', {"/repo/~/x/f": "create"}),
        # an unquoted variable with spaces or a glob is split by the shell: unknown
        ('FILES="a.txt b.txt"; rm $FILES; P="*.pyc"; rm -f $P', {}),
        ('FILES="a.txt b.txt"; rm "$FILES"', {"/repo/a.txt b.txt": "delete"}),
        ("rm '$HOME/x'", {"/repo/$HOME/x": "delete"}),
        # copying or moving into a folder changes the files inside it
        ("cp a.py dir/; cp a b out", {"/repo/dir/a.py": "create", "/repo/out/a": "create", "/repo/out/b": "create"}),
        ("mv a.txt b.txt docs", {"/repo/a.txt": "rename-from", "/repo/docs/a.txt": "rename-to",
                                 "/repo/b.txt": "rename-from", "/repo/docs/b.txt": "rename-to"}),
        # `bash -c "…"`: the outer quotes expand `$X` first; unknown ones stay unknown
        ('X=/tmp/d; bash -c "rm \'$X\'/f"', {"/tmp/d/f": "delete"}),
        ("bash -c \"echo > '$(date).log'\"; bash -lc \"cd '$DIR' && rm x\"", {}),
        ('X=/t; rm "${X}/f"', {"/t/f": "delete"}),
        # copying a folder's contents names the destination, not a folder inside it
        ("cp -r src/. dest/", {"/repo/dest": "create"}),
        ("cp -r a/ b/ c/", {}),
        ("cp -rt dest a b; mv -vt dest c d", {}),
        # `=` can be part of a file name; a leading `NAME=value` is still an assignment
        ("touch foo=bar; rm name=with-equals; A=1 rm a.txt", {"/repo/foo=bar": "create", "/repo/name=with-equals": "delete", "/repo/a.txt": "delete"}),
        ('cd $DIR && bash -c "rm a.txt"', {}),
        # a variable holding quoted punctuation keeps it as text
        ('A="src/app/(admin)/admin"; cat > $A/page.tsx', {"/repo/src/app/(admin)/admin/page.tsx": "create"}),
        ('F="report (1).pdf"; mv "$F" out.pdf', {"/repo/report (1).pdf": "rename-from", "/repo/out.pdf": "rename-to"}),
        ('OUT="build;tmp"; echo hi > $OUT/x', {"/repo/build;tmp/x": "create"}),
        # a loop or `read` rebinds the variable, so the earlier literal no longer applies
        ("S=/tmp/a; cp x $S/y; for S in /tmp/b /tmp/c; do rm $S/z; done", {"/tmp/a/y": "create"}),
        ("S=/tmp/a; while read -r S; do rm $S/z; done < list.txt", {}),
        # anything that can't be known from the text records nothing
        ("rm -f $UNSET/x", {}),
        ("X=$(pwd); rm $X/y", {}),
        ("for f in a b; do rm $f; done", {}),
        ("rm -f *.jar dist/{a,b}", {}),
        ("cd $SOMEWHERE && rm local.txt && rm /abs/kept.txt", {"/abs/kept.txt": "delete"}),
        ("echo 'unterminated", {}),
        # `( … )` and `$( … )` are subshells: a `cd` or variable inside doesn't leak out
        ("(cd frontend && npm run build) && rm -f build.log", {"/repo/build.log": "delete"}),
        ("ROOT=$(cd .. && pwd); rm -f build.log", {"/repo/build.log": "delete"}),
        ("x=$(cd sub; ls); rm y", {"/repo/y": "delete"}),
        ("D=/a; (D=/b); rm $D/y", {"/a/y": "delete"}),
        # a `)` glued to a redirect still closes the subshell
        ("(cd sub && make)>build.log 2>&1 && touch done", {"/repo/build.log": "create", "/repo/done": "create"}),
        ("x=$(cd sub && pwd)>/dev/null; touch y", {"/repo/y": "create"}),
        ("(cd sub)<in; touch y", {"/repo/y": "create"}),
        ("echo '(' ; cd sub; echo ')' ; touch f", {"/repo/sub/f": "create"}),
        ("(cd sub && case $1 in a) ;; esac; touch f)", {"/repo/sub/f": "create"}),
        ("echo $((1+2))>out; touch y", {"/repo/out": "create", "/repo/y": "create"}),
        # process substitution is not a file
        ("diff <(sort a) <(sort b) > d.txt; cat <(cd sub; ls) && rm z", {"/repo/d.txt": "create", "/repo/z": "delete"}),
        # nested quotes inside a quoted `$( … )`: the substitution is skipped, the rest is read
        ('echo "$(git log -1 --format="%h > %s")" > last.txt', {"/repo/last.txt": "create"}),
        ('until [ "$(sqlite3 db "select 1")" = 1 ]; do sleep 1; done; touch ok', {"/repo/ok": "create"}),
        # a `C:\` inside quotes or a comment doesn't switch to Windows parsing
        ('python -c "print(\\"x > y\\")" # C:\\Users', {}),
        # arithmetic inside a subshell still closes the subshell
        ("x=$(cd /tmp && echo $((1+2))) && rm f", {"/repo/f": "delete"}),
        ("n=$(cd build && echo $(($(ls | wc -l)+1))) && rm f", {"/repo/f": "delete"}),
        # but a `{ … }` group runs in the same shell
        ("{ cd sub; rm x; }; rm y", {"/repo/sub/x": "delete", "/repo/sub/y": "delete"}),
        # folders the text doesn't name
        ("cd /tmp && cd - && rm x", {}),
        ("pushd sub; rm x; popd; rm z", {"/repo/sub/x": "delete", "/repo/z": "delete"}),
        ("pushd; rm z", {}),
        ("D=/a; D+=b; rm $D/y", {}),
        # a line continuation joins the two lines
        ("echo x > a\\\nb", {"/repo/ab": "create"}),
    ],
)
def test_shell_file_ops_resolves_cd_and_variables(cmd, expected):
    got = sm.file_ops("Bash", {"command": cmd}, "/repo")
    assert got == {os.path.normpath(p): op for p, op in expected.items()}


@pytest.mark.parametrize(
    "argv, expected",
    [
        (["bash", "-lc", "rm -f a.txt 2>&1 | tail -1"], {"a.txt": "delete"}),
        (["bash", "-l", "-c", "rm a.txt"], {"a.txt": "delete"}),
        (["/usr/bin/env", "bash", "-lc", "rm a.txt"], {"a.txt": "delete"}),
        (["pwsh", "-NoProfile", "-Command", "rm a.txt"], {"a.txt": "delete"}),
        (["cmd.exe", "/c", "echo 1 > a.txt"], {"a.txt": "create"}),
        (["bash", "-lc", "echo 1 >> a.txt"], {"a.txt": "modify"}),
        (["bash", "-lc", "cp src.txt a.txt"], {"a.txt": "create"}),
        (["bash", "-lc", "mv a.txt b.txt"], {"a.txt": "rename-from", "b.txt": "rename-to"}),
        (["rm", "a b.txt"], {"a b.txt": "delete"}),
        (["rm a.txt"], {"a.txt": "delete"}),
    ],
)
def test_argv_shell_commands_are_parsed(argv, expected):
    ops = sm.file_ops("shell", {"command": argv}, "/repo")
    assert ops == {os.path.normpath(f"/repo/{p}"): op for p, op in expected.items()}


_SHELL_JUNK = re.compile(r"^(?:\||&|<|>|2>&1|null|None|tail|head|cat)$|[|<>&]")


@pytest.mark.parametrize(
    "cmd",
    [
        "rm -f x 2>&1 | tail -5 | head -2 && cat y | grep z >/dev/null 2>&1",
        "cp a b 2>/dev/null || mv c d >&2; touch e &> /dev/null",
        "cat > f.py <<'EOF'\ndef g() -> None:\n    return a > b and c < d\nEOF",
        "node -e 'x => x > 1 ? console.log(null) : 0' | tail -1",
    ],
)
def test_shell_file_ops_never_records_operators_or_tokens_as_files(cmd):
    for p in sm.file_ops("Bash", {"command": cmd}, "/repo"):
        assert not _SHELL_JUNK.search(os.path.basename(p)), (cmd, p)


def test_shell_file_ops_survives_odd_input():
    assert sm.file_ops("Bash", {"command": "rm x", "workdir": 5}, None) == {"x": "delete"}
    assert sm.file_ops("Bash", {"command": "rm x", "workdir": 5}, "/r") == {os.path.normpath("/r/x"): "delete"}
    # one huge literal word is skipped instead of parsed (shlex is quadratic on it)
    assert sm.file_ops("Bash", {"command": "echo " + "a" * 200_000 + " > o"}, "/r") == {}


def test_shell_file_ops_keeps_windows_backslash_paths(monkeypatch):
    import ntpath
    import types

    fake_os = types.SimpleNamespace(**{k: getattr(os, k) for k in dir(os) if not k.startswith("__")})
    fake_os.path = ntpath
    monkeypatch.setattr(sm, "os", fake_os)
    cwd = r"C:\proj"
    assert sm.file_ops("Bash", {"command": r"rm .\build\out.txt"}, cwd) == {r"C:\proj\build\out.txt": "delete"}
    assert sm.file_ops("Bash", {"command": r"rm C:\proj\old.txt"}, cwd) == {r"C:\proj\old.txt": "delete"}
    assert sm.file_ops("Bash", {"command": r"cp src\a.ts dist\a.ts"}, cwd) == {r"C:\proj\dist\a.ts": "create"}
    # `\\"` inside double quotes is a literal quote
    assert sm.file_ops("Bash", {"command": 'python -c "print(\\"a > b\\")" > res.txt'}, cwd) == {r"C:\proj\res.txt": "create"}
    # Gemini CLI, Antigravity and Cursor spans may carry no cwd at all
    assert sm.file_ops("Bash", {"command": r"rm C:\proj\x.txt"}, None) == {r"C:\proj\x.txt": "delete"}
    assert sm.file_ops("Bash", {"command": r"cd C:\proj && rm x.txt"}, None) == {r"C:\proj\x.txt": "delete"}


@pytest.mark.parametrize(
    "cmd",
    [
        'A="src/app/(admin)/admin"; cat > $A/page.tsx',
        "D='/tmp/a(b)'; touch \"$D/x\"; bash -c 'touch \"/tmp/c;d\"'",
        'echo "<|>&;()[]*?{}" > "o[1](2).txt"',
    ],
)
def test_shell_file_ops_never_leaks_masking_characters(cmd):
    for p in sm.file_ops("Bash", {"command": cmd}, "/repo"):
        assert not any("\ue000" <= ch <= "\uf8ff" for ch in p), (cmd, p)


def test_shell_file_ops_does_not_change_shell_verb():
    # `_shell_verb` keeps its own assignment rule (array subscripts included)
    assert sm._shell_verb("arr[0]=1; npm test") == "npm test"
