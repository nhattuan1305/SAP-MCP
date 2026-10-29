---
name: sap-mcp-get-include
description: Reads the full source of an ABAP include program (type INCL) by name, a thin wrapper around `GetSource` available only in expert mode. Use when the server runs in expert mode and the user asks to read an include such as a TOP or F01 include of a report or function group. Prefer `GetSource` with object_type INCL, which is always available and can return a line window. Tool `GetInclude` of the SAP-MCP server.
---

# GetInclude

Returns the full source of one include program.

**Access:** read-only · **Mode:** expert only · **Group:** none

## When to use

- Expert mode, reading an include whose name you know (for example one
  found in an `INCLUDE` statement or listed by `GetFunctionGroup`).

## When not to use

- Any normal case → `GetSource("DEV", "INCL", name)`. Same result, always
  available, supports `around` / `from_line` / `to_line`.
- Class includes (definitions, test classes) → `GetClassInclude`; those are
  not INCL objects.
- Searching which include holds some code → `GrepPackages` or
  `GrepObjects`.

## Call

```
GetInclude(system, name)
```

- `name`: include program name.

## Example

```
GetInclude("DEV", "ZDEMO_REPORT_TOP")
  DATA gt_data TYPE STANDARD TABLE OF t001.
  ...
```

## Gotchas

- Always the whole include; use `GetSource` with a window for long ones.
- Line numbers are relative to the include, not to the main program.

## Related

`GetSource`, `GetProgram`, `GrepObjects`.
