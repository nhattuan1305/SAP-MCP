---
name: sap-mcp-grep-package
description: Searches a regular expression in the source of every object in one ABAP package, optionally with subpackages, available only in expert mode. Use when the server runs in expert mode and the user asks to find a string or pattern in one package ("where in ZDEMO is T001 read"). Prefer `GrepPackages`, which does the same for one or many packages and is always available. Tool `GrepPackage` of the SAP-MCP server.
---

# GrepPackage

Lists one package, reads every object with source and returns
`NAME:line: text` per matching line.

**Access:** read-only · **Mode:** expert only · **Group:** none

## When to use

- Expert mode, text search in a single package.

## When not to use

- Any normal case → `GrepPackages(system, [package], pattern)`. Same result,
  always available, takes several packages.
- Known list of objects → `GrepObjects`.
- Where-used of a class, method or FM → `FindReferences`.

## Call

```
GrepPackage(system, package, pattern, recursive=False, ignore_case=False, max_objects=100)
```

- `recursive`: also walk subpackages.
- `ignore_case`: `True` is usually right for ABAP.
- `max_objects`: cap counting only objects that have source.

## Example

```
GrepPackage("DEV", "ZDEMO", "from\\s+t001", ignore_case=True)
  ZDEMO_REPORT:57: SELECT bukrs, butxt FROM t001
  — 1 matches in 18 objects scanned
```

## Gotchas

- Hitting the cap adds a ⚠ line naming the package: coverage is partial.
- A missing package is reported as a failure, not as "no matching lines".
- Only objects with source are searched; BAdI implementations,
  transactions, data elements, domains and views are skipped.
- Comment lines match too.

## Related

`GrepPackages`, `GetPackage`, `GetSource` (after).
