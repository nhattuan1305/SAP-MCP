---
name: sap-mcp-pretty-print
description: Formats ABAP source text with the system's pretty printer settings and syntax-checks it, without writing anything to an object. Use when the user asks to format, beautify or indent ABAP code, or before writing generated code so it matches the system's keyword case and indentation. Prefer `SyntaxCheck` when you only need errors for an existing object. Tool `PrettyPrint` of the SAP-MCP server.
---

# PrettyPrint

Returns the formatted source. If the code has syntax errors, a Warning with
the errors comes first and the formatted text follows anyway.

**Access:** read-only (nothing is written to any object) · **Mode:** focused
· **Group:** none

## When to use

- Formatting code you generated before `WriteSource`.
- Formatting a snippet the user pasted.
- A quick compile check of a standalone snippet.

## When not to use

- Errors of an existing object with its real context → `SyntaxCheck`.

## Call

```
PrettyPrint(system, source)
```

- `source`: ABAP text. A whole program, a global class or interface, or a
  fragment.

## Example

```
PrettyPrint("DEV", "report zdemo_report.\ndata lv_x type i.\nwrite lv_y.")
  Warning: the source has syntax errors (formatted anyway):
    - Field "LV_Y" is unknown. (line 3)

  REPORT zdemo_report.
  DATA lv_x TYPE i.
  WRITE lv_y.
```

## Gotchas

- Keyword case and indentation follow the system's pretty printer
  settings, so the same code can format differently per system.
- A fragment is checked as if it were a small program. Names it uses from
  elsewhere (attributes of a class, globals of the real program) are
  reported as unknown; treat those as noise.
- A global class or interface is checked under its own name; when that
  object does not exist yet, no errors are reported.
- If the check itself cannot run, you get the formatted text without any
  warning. That is not proof the code compiles.

## Related

`WriteSource` (after), `SyntaxCheck`.
