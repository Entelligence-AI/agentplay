# agentplay

agentplay is an open source session viewer from Entelligence. Replay Claude Code and Codex CLI sessions locally to see which files the agent edited, which commands failed and what changed between retries. It also supports Cursor, Copilot, OpenCode and Kiro.

## Replay a session

With [uv](https://docs.astral.sh/uv/) installed, run this on the machine where you used your coding agent. agentplay requires Python 3.11 or newer and has no runtime dependencies.

```bash
uvx agentplay@latest
```

Wait for the scan to finish, then pick a session in the local viewer. Click **Jump to start** to replay it from the beginning. Press `X` to jump to the next error, `E` for the next edit or `R` for the next retry. Press Ctrl+C in the terminal to stop the viewer.

For a worked example, [follow a Claude Code retry loop](https://github.com/Entelligence-AI/agentplay#replay-a-claude-code-session-and-spot-a-retry-loop) or [replay a single Codex JSONL file](https://github.com/Entelligence-AI/agentplay#replay-a-codex-cli-rollout-from-jsonl). Both use synthetic data.

## List and export maps

`uvx` runs the tool in an isolated environment. Keep the `uvx` prefix for each command. To build maps without opening the viewer and list the sessions in your local index, run

```bash
uvx agentplay@latest build
uvx agentplay@latest list
```

Replace `SESSION_ID` with the full ID from the list. Choose a new output filename because export overwrites existing files.

```bash
uvx agentplay@latest export SESSION_ID -o replay.json
```

Review the JSON before sharing it. Redacted maps can still contain repository names and file paths. Keep the original transcripts private.

## Privacy

No account is required. agentplay keeps session data on your machine. The optional email signup in the viewer sends your email, a random install ID kept in `~/.agentplay/account.json`, the event, the version and a timestamp. Set `AGENTPLAY_NO_NETWORK=1` or `DO_NOT_TRACK=1` to disable signup and its network requests.

[Full documentation](https://github.com/Entelligence-AI/agentplay#readme) · [Privacy details](https://github.com/Entelligence-AI/agentplay#privacy)
