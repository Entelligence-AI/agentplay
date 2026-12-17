# agentplay

> Replay coding-agent sessions (Claude Code, Codex, Cursor, Copilot, OpenCode, Kiro) as a map and a timeline. Local only: it reads transcripts already on disk and serves a viewer on 127.0.0.1.

I want you to set up agentplay on this machine and open it with my sessions mapped. Work through the steps yourself and stop to ask me only where a step says to, or if something fails.

OBJECTIVE: the agentplay viewer is running locally and shows the coding-agent sessions on this machine.

DONE WHEN: The current build has `built + unchanged > 0` and `by_agent` includes each requested agent. The viewer reports `"available": true` and `mapCount > 0` at `/api/status`. Give me the URL and note any partial results.

## TODO

- [ ] Pick a way to run agentplay
- [ ] Confirm the version
- [ ] Find the agents with sessions on this machine
- [ ] Build the session maps
- [ ] Start the viewer
- [ ] Verify it and hand over

## Ground rules

- Ask me before installing anything system-wide (uv, pipx, a Python).
- Do not change any agent's settings or files. agentplay only reads them.
- Do not upload anything. agentplay makes no network calls with session data. The viewer may offer an optional email signup; leave that to me.

## Pick a way to run agentplay

Use the first that is already available. Each needs nothing else installed:

1. **uv:** run commands as `uvx agentplay@latest <command>`. uv brings its own Python. `@latest` stops uv reusing an older cached copy.
2. **pipx:** `pipx run agentplay <command>`.
3. **pip:** Python 3.11 or newer in a virtual environment, then `pip install -U agentplay` and run `agentplay <command>`.

If none of these is available, ask me before installing uv with its official installer: `curl -LsSf https://astral.sh/uv/install.sh | sh` on macOS and Linux, or `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"` on Windows.

Below, `agentplay` means whichever form you picked.

## Confirm the version

Run `agentplay --version` and tell me the version.

## Find the agents with sessions on this machine

Run `agentplay agents`. A filled mark (`●`) means that agent's folder exists on this machine, not that it holds sessions; the build step below confirms that.

If no agent is marked, or the build finds no sessions, ask me where my sessions live and set the matching variable for the remaining commands: `AGENTPLAY_CLAUDE_HOMES`, `AGENTPLAY_CODEX_HOMES`, `AGENTPLAY_CURSOR_HOMES`, `AGENTPLAY_COPILOT_HOMES`, `AGENTPLAY_COPILOT_VSCODE_HOMES`, `AGENTPLAY_OPENCODE_HOMES`, `AGENTPLAY_KIRO_HOMES`, `AGENTPLAY_GEMINI_HOMES`, `AGENTPLAY_ANTIGRAVITY_HOMES`, `AGENTPLAY_COMMANDCODE_HOMES` or `AGENTPLAY_GOOSE_HOMES` (comma-separated paths). On WSL, Windows-side sessions are under `/mnt/c/Users/<name>/`.

## Build the session maps

Run `agentplay build --json`. Report counts for `found`, `built`, `unchanged`, `skipped` and `failed`, plus the counts in `by_agent`. Keep paths, IDs, titles and raw errors private.

- A repeat scan can succeed with zero new maps. Count both new and unchanged sessions.
- If both counts are zero or a requested agent is missing from `by_agent`, stop. Check `skip_reasons` locally and ask me to confirm the session folders. An old map can keep the viewer available even when the new folder is empty.
- Flag skipped or failed sessions as partial results. If I asked for a specific session, verify it locally with `agentplay list --json` before claiming success.

If a retry disagrees with the original log, check for an imported map with the same session ID. In 0.2.6, a build can keep the imported result. Ask before creating a second copy. Set `AGENTPLAY_HOME` to a new empty folder for the build, list and viewer, keep the same input folders and filters, and check the outcome again. Leave the original maps intact. If only the import is available, report that the local outcome is unknown.

## Start the viewer

Start it in the background, because it keeps running: `agentplay view --no-build`. It serves on `http://127.0.0.1:7317` and opens my browser. If port 7317 is busy, it picks a free port and says so; either way it prints the URL it is serving on (`Viewer → http://127.0.0.1:<port>/`). Use that URL from here on.

## Verify it and hand over

Check `/api/status` on the port the viewer printed, for example `http://127.0.0.1:7317/api/status` (with `curl -s` on macOS and Linux, `curl.exe -s` or `Invoke-RestMethod` on Windows). It should return `"available": true` with a `mapCount` above 0.

Then tell me the URL, how to stop the server and how to reuse the same launcher and folder settings.

EXECUTE NOW: complete the TODO list above until the DONE WHEN condition holds.
