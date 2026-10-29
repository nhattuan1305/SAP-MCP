---
name: sap-mcp-grep-object
description: Searches a regular expression in the source of a single ABAP object given by uri, available only in expert mode. Use when the server runs in expert mode and the user asks to find a string or pattern in one known object ("where does ZCL_DEMO read MARA"). Prefer `GrepObjects`, which does the same for one or many uris and is always available, or `GetSource` with around= to read the code around the first match. Tool `GrepObject` of the SAP-MCP server.
---

# GrepObject

Returns `NAME:line: text` for every matching line in one object.

**Access:** read-only · **Mode:** expert only · **Group:** none

## When to use

- Expert mode, all match lines of a pattern in one object.

## When not to use

- Any normal case → `GrepObjects(system, [uri], pattern)`. Same result,
  always available, takes several uris.
- Reading the code around the first match → `GetSource(..., around=...)`.
- Searching a package → `GrepPackages`.

## Call

```
GrepObject(system, uri, pattern, ignore_case=False)
```

- `uri`: one uri from `SearchObject` / `GetPackage`, as printed in `[ ]`.
- `pattern`: Python regular expression, matched per line.
- `ignore_case`: `True` is usually right for ABAP.

## Example

```
GrepObject("DEV", "/sap/bc/adt/programs/programs/zdemo_report", "authority-check", ignore_case=True)
  ZDEMO_REPORT:31: AUTHORITY-CHECK OBJECT 'S_TCODE'
  — 1 matches in 1 objects scanned
```

## Gotchas

- A bad uri is reported under a ⚠ line with the HTTP error, not as
  "no matching lines".
- Comment lines match too.

## Related

`GrepObjects`, `SearchObject` (before), `GetSource` (after).
