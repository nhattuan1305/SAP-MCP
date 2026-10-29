---
name: sap-mcp-get-connection-info
description: Tests the connection to every configured SAP system and reports the logged-in user, ABAP release and which ADT features are missing. Use when a tool fails with a connection, login or SSL error, after the system configuration changed, or when the user asks "can you reach DEV", "is SAP up", "which features does this system support". Prefer `ListSystems` when you only need the system names. Tool `GetConnectionInfo` of the SAP-MCP server.
---

# GetConnectionInfo

Logs on to every system in `systems.json`, reads the ADT discovery document
and reports connected / cannot connect per system, with user, release and
missing ADT features.

**Access:** read-only · **Mode:** focused · **Group:** none

## When to use

- A tool returned a connection, authentication or certificate error.
- Checking whether a feature a tool needs exists on that system.
- After the user changed the system configuration in the web admin.

## When not to use

- Just the system names and write status → `ListSystems` (no SAP call).
- SID, kernel, database, host → `GetSystemInfo`.

## Call

```
GetConnectionInfo()
```

No parameters. It always checks all systems, in parallel, with the client
configured for each (no `:200` suffix here).

## Example

```
GetConnectionInfo()
  Connection status:
  - DEV: ✅ connected | user DEVUSER | https://sap.example.com:44300 (client 100, release 758)
```

A failing system shows `❌ cannot connect` with the error after the URL, and
a reachable one with gaps gets an extra `missing features:` line.

## Gotchas

- "ADT discovery is empty. Is ADT enabled?" means the login worked but the
  ADT services do not answer; that is a system setup issue, not a tool bug.
- Self-signed certificates fail unless the system has `verify_ssl: false`
  (or a `ca_bundle`) in its configuration. SAP GUI working does not prove
  ADT works.
- The call refreshes the cached feature list, so run it again after SAP
  services were activated.

## Related

`ListSystems` (before), `GetSystemInfo`.
