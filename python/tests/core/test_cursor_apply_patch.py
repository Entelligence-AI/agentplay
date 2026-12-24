"""Cursor's ApplyPatch passes a raw patch, not JSON args, so its files are
only in the patch headers. Both Cursor parsers must still name them."""

from __future__ import annotations

import json

from agentplay import builder
from agentplay._core.ingestion.coding_agent._sources.local.parsers.cursor_agent_transcript import (
    parse_cursor_agent_transcript,
)
from agentplay._core.ingestion.coding_agent._sources.local.parsers.cursor_store import (
    parse_cursor_store,
)
from agentplay._core.ingestion.coding_agent.file_paths import extract_all_file_paths

PATCH = "*** Begin Patch\n*** Update File: /w/repo/src/app.py\n@@\n-a = 1\n+a = 2\n*** End Patch"
# Two files, and long enough that the 2,000-character cut lands in the body.
LONG_PATCH = (
    "*** Begin Patch\n"
    "*** Update File: /w/repo/src/app.py\n"
    "@@\n"
    "-a = 1\n"
    "+a = 2\n"
    "*** Add File: /w/repo/src/new.py\n" + "+b = 1\n" * 400 + "*** End Patch"
)


def _transcript_spans(patch: str):
    lines = [
        {"role": "user", "message": {"content": "go"}},
        {
            "role": "assistant",
            "message": {"content": [{"type": "tool_use", "id": "t1", "name": "ApplyPatch", "input": patch}]},
        },
    ]
    data = "\n".join(json.dumps(x) for x in lines).encode()
    return parse_cursor_agent_transcript(data, "local:cursor:agent-1")[1]


def _store_spans(patch: str):
    lines = [
        {"type": "cursor_store_session", "agentId": "agent-1", "createdAt": 1_000_000, "updatedAt": 1_010_000},
        {"role": "user", "content": "go"},
        {
            "role": "assistant",
            "content": [{"type": "tool-call", "toolCallId": "t1", "toolName": "ApplyPatch", "args": patch}],
        },
        {"role": "tool", "content": [{"type": "tool-result", "toolCallId": "t1", "result": "ok"}]},
    ]
    data = "\n".join(json.dumps(x) for x in lines).encode()
    return parse_cursor_store(data, "local:cursor:agent-1")[1]


def _edit(spans):
    return next(s for s in spans if s.attributes.get("tool.name") == "Edit")


def test_transcript_apply_patch_keeps_every_file_past_the_cut():
    value = _edit(_transcript_spans(LONG_PATCH)).attributes["input.value"]
    assert extract_all_file_paths(value) == {"/w/repo/src/app.py", "/w/repo/src/new.py"}


def test_store_apply_patch_keeps_every_file_past_the_cut():
    span = _edit(_store_spans(LONG_PATCH))
    assert extract_all_file_paths(span.attributes["input.value"]) == {"/w/repo/src/app.py", "/w/repo/src/new.py"}
    # Line evidence is still read from the raw patch.
    assert span.attributes["code.edit_evidence"]["status"] == "captured"


def test_apply_patch_edit_reaches_the_map_with_its_file():
    for spans in (_transcript_spans(PATCH), _store_spans(PATCH)):
        doc = builder.build_map_from_spans(spans, session_id="local:cursor:agent-1", agent_tool="cursor")
        edit = next(e for e in doc["events"] if e["kind"] == "edit")
        assert edit.get("targets")


def test_apply_patch_names_every_file_it_edits():
    # The builder's json.loads keeps only the last repeated "file_path" key, so the
    # map must still read each file and its change from the patch headers.
    patch = PATCH.replace("*** End Patch", "*** Add File: /w/repo/src/new.py\n+b = 1\n*** End Patch")
    for spans in (_transcript_spans(patch), _store_spans(patch)):
        span = _edit(spans)
        inp = json.loads(span.attributes["input.value"])
        assert builder.file_ops(span.attributes["tool.name"], inp, None) == {
            "/w/repo/src/app.py": "modify",
            "/w/repo/src/new.py": "create",
        }


def test_apply_patch_move_marks_both_sides_of_the_rename():
    patch = "*** Begin Patch\n*** Update File: /w/repo/src/old.py\n*** Move to: /w/repo/src/new.py\n@@\n-a\n+b\n*** End Patch"
    want = {"/w/repo/src/old.py": "rename-from", "/w/repo/src/new.py": "rename-to"}
    for spans in (_transcript_spans(patch), _store_spans(patch)):
        span = _edit(spans)
        assert builder.file_ops(span.attributes["tool.name"], json.loads(span.attributes["input.value"]), None) == want
    assert builder.file_ops("apply_patch", {"input": patch}, None) == want
