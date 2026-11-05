---
name: sap-mcp-list-systems
description: Lists the SAP systems configured in the SAP-MCP server with URL, client, language and whether writing is enabled. Use at the start of any SAP task to learn the exact system names, or when the user asks "which systems are there", "is writing on for DEV", "what client does DEV use". Prefer `GetConnectionInfo` to check that a system is actually reachable. Tool `ListSystems` of the SAP-MCP server.
---

# ListSystems

Returns the systems from `systems.json`: name, URL, default client, language
and write status. It does not contact SAP.

**Access:** read-only · **Mode:** focused · **Group:** none

## When to use

- First call in a session: every other tool needs a valid `system` name.
- Checking whether `allow_write` is on before planning a change.
- An `unknown system` error: the error lists the configured names too.

## When not to use

- Is the system up, does the login work → `GetConnectionInfo`.
- SID, release, kernel, database → `GetSystemInfo`.

## Call

```
ListSystems()
```

No parameters.

## Example

```
ListSystems()
  Configured SAP systems:
  - DEV: https://sap.example.com:44300 (client 100, language EN, write: off)
  Override client/language for a single call with a system-name suffix: ...
```

## Gotchas

- The `system` parameter of every other tool takes a per-call suffix:
  `DEV:200` (client 200), `DEV:EN` (English messages), `DEV:200:EN`. No new
  entry in `systems.json` is needed. If the user says "DEV-200", use `DEV:200`.
- Documents, BTEs and customizing are client-dependent. A query in the wrong
  client still returns rows, just another client's rows.
- Only the write switch is shown. `allow_delete` and `allow_debug` are not
  listed; a tool that needs them says so when it is refused.
- "No systems configured" means nobody added one yet. The user adds it in the
  web admin (`/sap-mcp:admin` when installed as a plugin) or edits
  `systems.json`. The server picks up the change without a restart.

## Related

`GetConnectionInfo` (after), `GetSystemInfo`.
