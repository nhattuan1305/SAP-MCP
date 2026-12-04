---
name: admin
description: Check this machine, install what sap-mcp needs (asks first), then open the sap-mcp web admin to add or edit SAP systems. Use when the user asks to set up sap-mcp, open its admin, add a SAP system, change a SAP password, or when SAP tools fail because no system is configured.
allowed-tools: Bash, PowerShell, AskUserQuestion
---

Set up sap-mcp on this machine and open its web admin. Config lives in
`~/.sap-mcp/systems.json`. Talk to the user in their language, short. Follow the steps in order.

In every command below, `ROOT` means `"${CLAUDE_PLUGIN_ROOT}"`, quotes included.
If ROOT above is not a full folder path (GitHub Copilot leaves the variable as is), ROOT is
the quoted full path of the plugin folder: two levels above this `SKILL.md` (it holds
`src/sap_mcp/admin.py`). If this file's path is unknown, look for `src/sap_mcp/admin.py` under
`~/.copilot/installed-plugins/`, then `~/.vscode` and `~/.claude/plugins`; take the newest.
`UV` means `uv`, or the full path from step 1 when uv was just installed.

## 1. uv

Run `uv --version`. If it fails, ask the user (AskUserQuestion) whether to install uv,
the tool that downloads Python and the packages. On yes:

- Windows: `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"`
- macOS/Linux: `curl -LsSf https://astral.sh/uv/install.sh | sh`

This shell's PATH does not see it yet, so use the full path:
`%USERPROFILE%\.local\bin\uv.exe` (Windows) or `~/.local/bin/uv`. Check it with `--version`.
On no: stop and say sap-mcp cannot run without uv.

## 2. Check

Run in the foreground (the first run downloads Python and the packages, allow 5 minutes):

```
UV run --no-project --with-editable ROOT python -m sap_mcp.admin --check
```

- `OK: ready` → step 3.
- Anything else (network, proxy): show the error and stop.

## 3. Open the admin

Run in the background (it keeps running; do not wait for it to exit):

```
UV run --no-project --with-editable ROOT python -m sap_mcp.admin
```

It opens http://127.0.0.1:8767 in the browser by itself. If it prints
`ADMIN ALREADY RUNNING`, an admin was already up: it is reused and opened again.
If it prints `OLD ADMIN RUNNING ... (PID n)`, an admin from an older plugin version is
still up and would show the old page. Ask the user (AskUserQuestion) whether to stop it.
On yes run `taskkill /PID n /F` (Windows) or `kill n` (macOS/Linux), then run step 3 again.
On no: stop and tell the user to stop that process themselves.
Port 8767, not 8766: 8766 is used by `run.bat` and by the adt-mcp admin.

## 4. Tell the user

- Add each SAP system in the page ("Thêm system": name, URL, client, user, password),
  then press "Test kết nối".
- To let the agent change code or debug, open the system and turn on "Cho phép agent
  ghi code" / "Cho phép agent debug", with the packages it may write to.
- Then reconnect the SAP tools server if it shows failed: Claude Code `/mcp`, server
  `plugin:sap-mcp:sap-abap`; Copilot CLI `/mcp`; VS Code "MCP: List Servers", restart `sap-abap`.
  Systems added later are picked up without a restart.
- If uv was installed in step 1: restart Claude Code, Copilot CLI or VS Code once, so the SAP tools server finds uv.
- The admin can be stopped when done; the SAP tools keep working.
