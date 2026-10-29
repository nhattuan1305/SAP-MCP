---
name: sap-mcp-get-system-info
description: Returns basic facts about one SAP system (SID, ABAP release, kernel, database, DB host, application host, operating system). Use when the user asks "which release is DEV on", "what database does it run", or before choosing syntax or features that depend on the ABAP release. Prefer `GetConnectionInfo` to test reachability of all systems at once. Tool `GetSystemInfo` of the SAP-MCP server.
---

# GetSystemInfo

Reads SAP's public system info page and returns SID, ABAP release, kernel,
database, DB host, application host and OS.

**Access:** read-only · **Mode:** focused · **Group:** none

## When to use

- Deciding whether newer ABAP syntax or an ADT feature is available on
  that release.
- The user asks about the system landscape: SID, database, host.

## When not to use

- Checking login and missing ADT features → `GetConnectionInfo`.
- Listing system names → `ListSystems`.

## Call

```
GetSystemInfo(system)
```

- `system`: name from `ListSystems`; suffixes such as `DEV:200` are accepted
  but do not change the answer.

## Example

```
GetSystemInfo("DEV")
  System DEV:
    SID: DEV
    ABAP release: 758
    Kernel: 793
    Database: HDB
    Application host: sap.example.com
    Operating system: Linux
```

## Gotchas

- Lines are only shown for fields SAP returns. If the page answers with no
  readable data, the tool returns an error instead of an empty block.
- The page is `/sap/public/info`; if the system blocks it, use
  `GetConnectionInfo` for at least the release.

## Related

`ListSystems`, `GetConnectionInfo`.
