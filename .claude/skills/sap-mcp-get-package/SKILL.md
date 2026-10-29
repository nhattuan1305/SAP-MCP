---
name: sap-mcp-get-package
description: Lists the objects and subpackages in an ABAP package, optionally the whole subtree, each with a uri for further reading. Use when the user asks "what is in package ZDEMO", "list the classes of this package", or to collect uris for `GrepObjects` or `GetSource`. Prefer `GrepPackages` to search text inside a package and `SearchObject` to find an object by name. Tool `GetPackage` of the SAP-MCP server.
---

# GetPackage

Returns one line per object: type, name and uri in `[ ]`. Subpackages appear
as `DEVC/K` lines.

**Access:** read-only · **Mode:** focused · **Group:** none

## When to use

- Getting an inventory of a development before reviewing it.
- Collecting uris to pass to `GetSource(uri=...)` or `GrepObjects`.

## When not to use

- Searching code text in a package → `GrepPackages` does the listing itself.
- Finding an object by name pattern → `SearchObject`.

## Call

```
GetPackage(system, package, recursive=False, max_objects=500)
```

- `recursive`: walk all subpackages. Each subpackage is one more SAP request.
- `max_objects`: cap on output lines. When reached, the output ends with a
  "stopped at N objects" note.

## Example

```
GetPackage("DEV", "ZDEMO")
  CLAS/OC    ZCL_DEMO	[/sap/bc/adt/oo/classes/zcl_demo]
  PROG/P     ZDEMO_REPORT	[/sap/bc/adt/programs/programs/zdemo_report]
  DEVC/K     ZDEMO_SUB	[/sap/bc/adt/packages/zdemo_sub]
```

## Gotchas

- Descriptions are left out on purpose: SAP shifted them between rows in
  mixed packages, and a wrong label misleads more than none.
  `SearchObject` returns correct descriptions.
- With `recursive=True` a package is listed fully before its subpackages, so
  the cap cuts subpackages, not the top level.
- A missing package gives `package X not found`, not an empty list.

## Related

`SearchObject`, `GrepPackages`, `GetSource` (after), `RunATC`.
