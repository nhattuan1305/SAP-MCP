---
name: sap-mcp-get-program
description: Reads the full source of an ABAP program (report) by name, a thin wrapper around `GetSource` available only in expert mode. Use when the server runs in expert mode and the user asks to show or read a program such as ZDEMO_REPORT. Prefer `GetSource` with object_type PROG, which is always available and can also return a line window. Tool `GetProgram` of the SAP-MCP server.
---

# GetProgram

Returns the full source of one program (type PROG).

**Access:** read-only · **Mode:** expert only · **Group:** none

## When to use

- Expert mode, reading a whole report whose name you know.

## When not to use

- Any normal case → `GetSource("DEV", "PROG", name)`. It does the same,
  exists in focused mode, and can return only a window (`around`,
  `from_line`, `to_line`).
- Includes of the program → `GetInclude` or `GetSource(..., "INCL", ...)`.
- Name unknown → `SearchObject`.

## Call

```
GetProgram(system, name)
```

- `name`: program name.

## Example

```
GetProgram("DEV", "ZDEMO_REPORT")
  REPORT zdemo_report.
  PARAMETERS p_bukrs TYPE bukrs.
  ...
```

## Gotchas

- Always the whole program. On long reports this costs a lot of context;
  use `GetSource` with a window instead.
- The main program text only. Code in `INCLUDE` statements must be read
  separately.

## Related

`GetSource`, `GetInclude`, `SearchObject` (before).
