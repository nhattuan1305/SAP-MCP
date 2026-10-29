---
name: sap-mcp-create-screen
description: Creates or overwrites a classic dynpro screen of an existing ABAP program from a JSON spec (fields, buttons, checkboxes, radio groups, table controls, tabstrips, subscreens, custom controls, flow logic), then reads it back and draws it. Use when the user wants a new SE51 screen, a changed layout or flow logic, or a copy of an existing screen. Read the current screen with `GetScreen` first when changing one. Tool `CreateScreen` of the SAP-MCP server.
---

# CreateScreen

Builds a screen from `spec`, checks the layout, inserts it, and returns the
drawing of the result.

**Access:** writes to SAP (needs `allow_write` and `allow_debug`, the
program's package in `write_packages`, a transport if the package is not
local; ask the user first) · **Mode:** focused · **Group:** D

## When to use

- Adding screen 0100 to a module-pool or report program.
- Changing a screen: `GetScreen(as_json=True)` → edit → `CreateScreen`
  with `replace=True`.

## When not to use

- Toolbar / F-keys / title → `CreateGuiStatus`.
- The program does not exist yet → create it first (`WriteSource`).

## Call

```
CreateScreen(system, spec, transport='', replace=False)
```

- `spec`: see `references/spec.md` for every key. Minimal shape:
  `{program, screen, description, elements: [...], okcode, flow_logic}`.
- `transport`: required when the program's package is not local.
- `replace=True`: overwrite an existing screen. Without it SAP answers
  `ALREADY_EXISTS` and nothing changes.

## Example

```
CreateScreen("DEV", {
  "program": "ZDEMO_REPORT", "screen": "0100", "description": "Demo",
  "lines": 10, "columns": 60, "okcode": "OK_CODE",
  "elements": [
    {"type": "text",  "name": "TXT_BUKRS", "line": 2, "column": 2, "text": "Company"},
    {"type": "input", "name": "GV_BUKRS",  "line": 2, "column": 20, "length": 4}],
  "flow_logic": "PROCESS BEFORE OUTPUT.\n  MODULE status_0100.\nPROCESS AFTER INPUT.\n  MODULE user_command_0100."})
  OK: created screen ZDEMO_REPORT 0100
  (drawing)
```

## Gotchas

- Fields must be global variables already declared in the activated
  program (or `dict: true` for DDIC `TABLE-FIELD` names). Undeclared fields
  stop the call before anything is created.
- Elements must fit the screen and must not overlap; table controls and
  subscreens need the matching `LOOP` / `CALL SUBSCREEN` in the flow logic.
  The error names the element and position.
- A new screen that fails to generate is removed again automatically.
- The read and write go through `ZCL_MCP_RUNNER` (RPY_DYNPRO_INSERT) in
  `$TMP`, because ADT has no dynpro endpoint.

## Related

`GetScreen` (before), `CreateGuiStatus`, `WriteSource`, `Activate`.
