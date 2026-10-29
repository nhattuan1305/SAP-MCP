---
name: sap-mcp-create-gui-status
description: Adds a GUI status (application toolbar with optional icons, F3, Shift+F3, F12 and Ctrl+S functions, a menu) and optionally a title to an existing ABAP program, then reads it back. Use when a new dynpro needs its toolbar and title, or the user wants to add or replace buttons of a status (SE41). Tool `CreateGuiStatus` of the SAP-MCP server.
---

# CreateGuiStatus

Merges one new status (and title) into the program's GUI and writes it
back. Other statuses stay as they are.

**Access:** writes to SAP (needs `allow_write` and `allow_debug`, the
program's package in `write_packages`, a transport if the package is not
local; ask the user first) · **Mode:** focused · **Group:** D

## When to use

- A new screen from `CreateScreen` needs `SET PF-STATUS` / `SET TITLEBAR`
  targets.
- Replacing a status's buttons: `replace=True`.

## When not to use

- Only reading statuses → `GetGuiStatus`.

## Call

```
CreateGuiStatus(system, program, spec, transport='', replace=False)
```

`spec`:

```
{status: "STATUS_0100", description?,
 back?: "BACK", exit?: "EXIT", cancel?: "CANCEL", save?: "SAVE",
 buttons: [{fcode, text, icon?: "ICON_REFRESH"}],
 menu?: "Edit", title_code?: "0100", title?: "Screen title"}
```

- `back` / `exit` / `cancel` / `save`: fcodes for F3 / Shift+F3 / F12 /
  Ctrl+S. The first three default to `BACK`, `EXIT`, `CANCEL`; `save` is
  only added when given. `""` drops that key.
- `buttons`: application toolbar, at most 35. Each gets a free function key
  automatically (F5–F9, then Shift/Ctrl+F…). `icon` must exist in table
  ICON.
- `title`: adds a title under `title_code` (default: the status name).
- Names and fcodes: up to 20 characters `A-Z0-9_`.

## Example

```
CreateGuiStatus("DEV", "ZDEMO_REPORT", {"status": "STATUS_0100",
  "buttons": [{"fcode": "REFRESH", "text": "Refresh", "icon": "ICON_REFRESH"}],
  "title_code": "0100", "title": "Demo"})
  OK: added status STATUS_0100 for ZDEMO_REPORT
  (status drawing)
```

## Gotchas

- Exit and Cancel are type E functions: handle them in
  `MODULE ... AT EXIT-COMMAND`.
- In PBO: `SET PF-STATUS 'STATUS_0100'. SET TITLEBAR '0100'.`
- An existing status name is an error unless `replace=True`, which
  replaces that status entirely.
- Runs through `ZCL_MCP_RUNNER` (RS_CUA_INTERNAL_WRITE) in `$TMP`, since
  ADT has no endpoint for GUI statuses.

## Related

`GetGuiStatus` (before), `CreateScreen`, `EditSource`.
