---
name: sap-mcp-quick-fix
description: Lists the quick fixes SAP proposes at a line of an ABAP source (Eclipse Ctrl+1), or applies one - SAP computes the edits, they are written to every object they touch (also other includes or the behavior pool) and activated. Use after a syntax error or warning such as an undeclared variable, a method declared but not implemented, a missing RAP handler or a missing local class, when the user says "fix it like Eclipse would", or when a WriteSource attempt failed the syntax check. Prefer `EditSource` when the fix is already known and touches one place. Tool `QuickFix` of the SAP-MCP server.
---

# QuickFix

Asks SAP for its quick fixes at one line and, with `apply=N`, writes the
chosen fix. SAP's own edits are safer than a guessed patch, especially when
one fix spans several includes.

**Access:** listing is read-only; `apply` writes to SAP (needs
`allow_write`, package in `write_packages`; ask the user first) ·
**Mode:** focused · **Group:** none

## When to use

- `SyntaxCheck` or `WriteSource` reported an error SAP can fix itself:
  undeclared variable, unimplemented method, missing `METHODS` declaration,
  RAP handler or saver method missing for a BDEF.
- The user asks for the Eclipse quick fix at a line.

## When not to use

- You already know the exact replacement → `EditSource`.
- Rewriting most of the object → `WriteSource`.

## Call

```
QuickFix(system, object_type, name, line, column=None, apply=0, source=None,
         transport=None, activate=True, parent=None, include=None)
```

- `line`: 1-based line of the error, as `SyntaxCheck` reports it.
- `column`: 0-based column on the faulty word. Empty tries the start of
  every word on the line (one request each), which is what you want unless
  the line is long.
- `apply`: `0` lists; `N` applies the N-th fix of the list. List first, then
  apply with the same arguments: the numbering comes from SAP each time.
- `source`: code to evaluate instead of the saved source, e.g. the text a
  failed `WriteSource` tried to write. With `apply`, the fixed version of
  this text is written to the object (which must exist).
- `include` (CLAS): `implementations`, `definitions`, `testclasses`...
- `parent`: function group of a `FUNC`; empty = looked up.

## Example

```
QuickFix("DEV", "CLAS", "ZCL_DEMO", 12)
  Quick fixes at CLAS ZCL_DEMO line 12 (apply=N runs one):
  1. Declare local variable lv_total [declare_local_variable]
  2. Declare attribute lv_total [declare_attribute]

QuickFix("DEV", "CLAS", "ZCL_DEMO", 12, apply=1, transport="DEVK900123")
  OK: applied 'Declare local variable lv_total', wrote CLAS ZCL_DEMO and activated
```

## Gotchas

- SAP only answers for a position on the faulty word; "No quick fix" with
  an empty `column` usually means the error is reported on another line.
- Edits are written without a syntax check per include (a fix that adds a
  declaration and an implementation is only valid once both are written);
  activation at the end reports what is still wrong.
- A fix that edits an object other than the source itself or a class
  include is refused before anything is written.
- `create_global_bil_class` (create a behavior pool) is run by Eclipse as a
  wizard: create the class with `WriteSource` instead.

## Related

`SyntaxCheck` (before), `WriteSource`, `EditSource`, `Activate`.
