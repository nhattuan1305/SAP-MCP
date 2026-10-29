---
name: sap-mcp-grep-packages
description: Searches a regular expression in the source of every object in one or more ABAP packages, optionally including subpackages, and returns object, line number and line text per match. Use when the user asks "where in ZDEMO do we read table T001", "find all calls of Z_DEMO_FM in our packages", "which program uses this message". Prefer `GrepObjects` when you already have the uris, and `FindReferences` for a real where-used list. Tool `GrepPackages` of the SAP-MCP server.
---

# GrepPackages

Lists each package, reads every object that has source and returns
`NAME:line: text` per matching line, merged over all packages.

**Access:** read-only · **Mode:** focused · **Group:** none

## When to use

- Text or pattern search across a development (one or several packages).
- Finding dynamic calls (names in strings) that `FindReferences` cannot see.

## When not to use

- A known short list of objects → `GrepObjects`.
- Where-used of a class, method or FM → `FindReferences` first.

## Call

```
GrepPackages(system, packages, pattern, recursive=False, ignore_case=False, max_objects=100)
```

- `packages`: list of package names, e.g. `["ZDEMO", "ZDEMO_SUB"]`.
- `pattern`: Python regular expression, matched on each line separately.
- `recursive`: also walk subpackages.
- `ignore_case`: ABAP is case-insensitive, so `True` is usually right.
- `max_objects`: cap per package, counting only objects that have source.

## Example

```
GrepPackages("DEV", ["ZDEMO"], "z_demo_fm", recursive=True, ignore_case=True)
  ZDEMO_REPORT:88: CALL FUNCTION 'Z_DEMO_FM'
  — 1 matches in 42 objects scanned
```

## Gotchas

- When the cap is hit, a ⚠ line names the package: coverage is partial.
  Raise `max_objects` or grep each subpackage.
- A missing package is reported as a failure; the other packages still run.
- Objects that could not be read are listed under ⚠, so an empty result is
  only trustworthy without those lines.
- Only objects with source are searched (programs, classes, interfaces,
  includes, function modules, tables, CDS, hook enhancements). BAdI
  implementations, transactions, data elements, domains, views and message
  classes are skipped.
- Comment lines match too. Large packages take a while: each object is one
  SAP request.

## Related

`GetPackage`, `GrepObjects`, `GetSource` (after), `FindReferences`.
