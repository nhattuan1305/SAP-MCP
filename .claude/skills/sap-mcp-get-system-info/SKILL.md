---
name: sap-mcp-get-system-info
description: Returns basic facts about one SAP system (SID, ABAP release, kernel, database, DB host, application host, operating system) and the release and support package of its main software components (SAP_BASIS, S4CORE, SAP_UI...). Use when the user asks "which release is DEV on", "is it S/4HANA", "which SP", "what database does it run", or before choosing syntax or features that depend on the ABAP release. Prefer `GetConnectionInfo` to test reachability of all systems at once. Tool `GetSystemInfo` of the SAP-MCP server.
---

# GetSystemInfo

Reads ADT's system information and installed-components feeds and returns
SID, ABAP release, kernel, database, DB host, application host, OS, and the
release/SP of the main software components.

**Access:** read-only · **Mode:** focused · **Group:** none

## When to use

- Deciding whether newer ABAP syntax or an ADT feature is available on
  that release.
- The user asks about the system landscape: SID, database, host.
- Telling S/4HANA (an `S4CORE` line, e.g. `108` = 2023) from ECC, or
  checking the support package before applying a note.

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
    Kernel: 916 patch 100
    Database: HDB 2.00.076
    Application host: sapdev
    Operating system: Linux
    Software components:
      SAP_BASIS  758 SP 1  SAP Basis Component
      S4CORE     108 SP 1  S/4HANA Core Applications 1
      (+84 more components)
```

## Gotchas

- Lines are only shown for fields SAP returns. If the page answers with no
  readable data, the tool returns an error instead of an empty block.
- Sources: `/sap/bc/adt/system/information` and `/system/components`.
  `/sap/public/info` is only a fallback for releases without them, because
  many systems switch it off in SICF (404).
- Only the main components are listed; the count of the others is shown.

## Related

`ListSystems`, `GetConnectionInfo`.
