---
name: sap-mcp-syntax-check
description: Runs the ABAP syntax check on an object, either on the version stored in SAP or on source text you pass in, and returns errors and warnings with line numbers. Use before writing new or changed code to SAP, after an activation error, or when the user asks "does this compile", "check the syntax of ZDEMO_REPORT". Prefer `RunATC` for quality and performance findings beyond syntax. Tool `SyntaxCheck` of the SAP-MCP server.
---

# SyntaxCheck

Asks SAP to check ABAP source and returns `OK: no syntax errors` or a list
of errors and warnings with line numbers.

**Access:** read-only · **Mode:** focused · **Group:** none

## When to use

- Checking a draft before `WriteSource`: pass it as `source` and nothing is
  saved in SAP.
- Finding why an object does not activate.

## When not to use

- Code quality, performance, naming, unit tests → `RunATC`.
- Types without source (DTEL, DOMA, VIEW, FUGR) → they return an error;
  check the function modules or includes instead of a FUGR.

## Call

```
SyntaxCheck(system, object_type, name, source=None, parent=None)
```

- `object_type`: PROG, CLAS, INTF, INCL, FUNC, DDLS, ...
- `source`: full source text to check. `None` reads and checks the version
  currently on the system.
- `parent`: function group, **required** for FUNC here (no automatic
  lookup, unlike `GetSource`).

## Example

```
SyntaxCheck("DEV", "PROG", "ZDEMO_REPORT")
  1 error(s), 0 warning(s):
    ERROR   (line 42): Field "LV_TOTAL" is unknown.
```

## Gotchas

- The source is sent with the request. SAP checks what was sent, not what is
  saved, so a passed draft is really checked.
- Pass the full source. A window from `GetSource(around=...)` is only part
  of the program, so the check reports errors that are not real.
- Only the main source of a class is checked; there is no include
  parameter, so test classes are not checked separately.
- Only errors and warnings are reported; information messages are dropped.
- Error text in Japanese or German → call again with `DEV:EN`.

## Related

`GetSource` (before), `WriteSource`, `Activate` (after), `RunATC`.
