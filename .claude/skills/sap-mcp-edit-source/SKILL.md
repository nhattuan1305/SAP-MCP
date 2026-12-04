---
name: sap-mcp-edit-source
description: Replaces one exact piece of text in an existing object's ABAP source, then activates it. Use when the user asks to fix, change, add or remove a few lines in an existing program, class, include or function module without rewriting the whole source. Prefer `WriteSource` to create an object or replace its entire source. Tool `EditSource` of the SAP-MCP server.
---

# EditSource

Finds `old` in the current source, swaps it for `new`, syntax-checks, writes
and activates.

**Access:** writes to SAP (needs `allow_write`, package in `write_packages`,
`transport` for non-local packages; ask the user first) · **Mode:** focused ·
**Group:** none

## When to use

- Small, targeted change in existing code: a bug fix, a new line, a renamed
  variable.
- Large objects, where resending the whole source wastes context and risks
  losing code.

## When not to use

- Object does not exist yet → `WriteSource`.
- Rewriting most of the source → `WriteSource`.

## Call

```
EditSource(system, object_type, name, old, new, transport=None,
           activate=True, parent=None, include=None)
```

- `old`: copied verbatim from `GetSource`, indentation included. It must
  occur exactly once; add surrounding lines until it is unique.
- `new`: the replacement. `""` deletes `old`.
- `transport`: required for a non-local package while `require_transport` is
  on.
- `parent`: function group for FUNC. `include`: class include, as in
  `WriteSource`.
- Function group include: INCL `LZDEMOF01`. Main program of group `ZDEMO`:
  FUGR `ZDEMO` (or INCL/PROG `SAPLZDEMO`).

## Example

```
EditSource("DEV", "CLAS", "ZCL_DEMO", old="rv_total = 0.", new="rv_total = 1.",
           transport="DEVK900123")
  OK: edited CLAS ZCL_DEMO and activated it
```

## Gotchas

- Not found → re-read with `GetSource` and copy the text exactly. Found more
  than once → the error says how often; widen `old`.
- Line endings are normalised, so a multi-line `old` matches SAP's CRLF source.
- Syntax errors → nothing is written. Activation errors after a good syntax
  check → the change is saved as an inactive version.
- The permission check runs before the source is read: a standard object is
  refused up front.
- Only the first and only match is replaced; it never does a "replace all".

## Related

`GetSource` (before), `SyntaxCheck`, `Activate`, `WriteSource`.
