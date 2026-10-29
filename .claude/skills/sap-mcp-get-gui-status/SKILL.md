---
name: sap-mcp-get-gui-status
description: Reads the GUI statuses and titles of an ABAP program (SE41) showing the application toolbar, the F3, Shift+F3 and F12 functions, other function keys, menus and active functions. Use when the user asks which buttons or function codes a screen has, what a toolbar button does, which status a program sets, or before adding a status with CreateGuiStatus. Tool `GetGuiStatus` of the SAP-MCP server.
---

# GetGuiStatus

Lists a program's GUI statuses (or one of them) and its titles.

**Access:** reads only your objects, but runs through helper objects in
`$TMP`, so needs `allow_write` and `allow_debug` · **Mode:** focused ·
**Group:** D

## When to use

- Finding the function code behind a toolbar button, to locate its
  handling in `USER_COMMAND` (then `GrepObjects` / `GetSource`).
- Checking which status names exist before `CreateGuiStatus`.

## When not to use

- The screen layout and its fields → `GetScreen`.
- Which status the program sets at runtime → search the source for
  `SET PF-STATUS` (`GrepObjects`).

## Call

```
GetGuiStatus(system, program, status='')
```

- `program`: e.g. `ZDEMO_REPORT`.
- `status`: one status name, e.g. `STATUS_0100`. Empty = all statuses.

## Example

```
GetGuiStatus("DEV", "ZDEMO_REPORT", "STATUS_0100")
  GUI of ZDEMO_REPORT

  Status STATUS_0100 (type D)
    Toolbar: REFRESH "Refresh" ICON_REFRESH
    Standard keys: F3=BACK, Shift+F3=EXIT, F12=CANCEL
    Other keys: 05→REFRESH "Refresh" ICON_REFRESH
    Menu Edit: BACK, EXIT, CANCEL, REFRESH
    Active functions (4): BACK, EXIT, CANCEL, REFRESH

  Title: 0100 "Demo"
```

## Gotchas

- ADT has no endpoint for GUI statuses, so the read goes through
  `ZCL_MCP_RUNNER` (RS_CUA_INTERNAL_FETCH). The server installs it and
  rewrites `ZMCP_RUNNER_ARGS` in `$TMP`; that is why `allow_write` is
  needed.

## Related

`CreateGuiStatus` (next), `GetScreen`, `GrepObjects`.
