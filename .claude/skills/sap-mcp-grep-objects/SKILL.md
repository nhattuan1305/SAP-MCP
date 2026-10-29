---
name: sap-mcp-grep-objects
description: Searches a regular expression line by line in the source of several ABAP objects given by uri, and returns object, line number and line text per match. Use when you already have uris from `SearchObject` or `GetPackage` and the user asks "where in these classes is table MARA read", "which of these programs call Z_DEMO_FM", "find the SELECT on T001". Prefer `GrepPackages` to search a whole package without collecting uris, and `FindReferences` for a real where-used list. Tool `GrepObjects` of the SAP-MCP server.
---

# GrepObjects

Reads each object's source and returns `NAME:line: text` for every matching
line, plus how many objects were scanned.

**Access:** read-only · **Mode:** focused · **Group:** none

## When to use

- Searching a hand-picked set of objects for a string or pattern.
- Finding line numbers before a `GetSource` window or a breakpoint.

## When not to use

- A whole package → `GrepPackages` (lists the package for you).
- Where-used of a class, method or FM → `FindReferences` (understands the
  code, not just text).

## Call

```
GrepObjects(system, uris, pattern, ignore_case=False)
```

- `uris`: list of uris from `SearchObject` / `GetPackage`, as printed in `[ ]`.
- `pattern`: Python regular expression, matched on each line separately.
- `ignore_case`: ABAP is case-insensitive, so `True` is usually what you want.

## Example

```
GrepObjects("DEV", ["/sap/bc/adt/oo/classes/zcl_demo"], "from\\s+mara", ignore_case=True)
  ZCL_DEMO:57: SELECT matnr FROM mara INTO TABLE @lt_mara.
  — 1 matches in 1 objects scanned
```

## Gotchas

- Unreadable uris are listed under a ⚠ line, not silently skipped. An empty
  result with failures does not mean "not used".
- Comment lines match too; check the hit before drawing conclusions.
- Objects are read one after the other, so many uris take a while.
- An invalid regex fails at once with the error, before any object is read.

## Related

`SearchObject` (before), `GetPackage` (before), `GetSource` (after),
`GrepPackages`, `FindReferences`.
