---
name: sap-mcp-get-class
description: Reads the main source of a global ABAP class by name, a thin wrapper around `GetSource` available only in expert mode. Use when the server runs in expert mode and the user asks to show the code of a class such as ZCL_DEMO. Prefer `GetSource` with object_type CLAS, which is always available, can read class includes and can return a line window. Tool `GetClass` of the SAP-MCP server.
---

# GetClass

Returns the main source of one global class (definition and
implementation sections).

**Access:** read-only · **Mode:** expert only · **Group:** none

## When to use

- Expert mode, reading a whole class whose name you know.

## When not to use

- Any normal case → `GetSource("DEV", "CLAS", name)`. Same result, always
  available, supports `around` / `from_line` / `to_line` and `include`.
- Local classes, macros, test classes → `GetClassInclude` or
  `GetSource(..., include=...)`.
- Only the method list → `GetObjectStructure`.

## Call

```
GetClass(system, name)
```

- `name`: global class name.

## Example

```
GetClass("DEV", "ZCL_DEMO")
  CLASS zcl_demo DEFINITION PUBLIC FINAL CREATE PUBLIC.
    PUBLIC SECTION.
      METHODS run.
  ...
```

## Gotchas

- Local helper classes and test classes are not in the main source; read
  the `implementations` or `testclasses` include.
- Always the whole class; use `GetSource` with a window on large classes.

## Related

`GetSource`, `GetClassInclude`, `GetObjectStructure`.
