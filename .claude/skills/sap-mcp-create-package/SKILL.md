---
name: sap-mcp-create-package
description: Creates a new ABAP package (development class) under a parent package, or as a root package. Use when the user asks to create a package, a local $ package for experiments, or a sub-package to group new objects. Prefer `GetPackage` to inspect an existing package and `SearchObject` to check whether a package name is already taken. Tool `CreatePackage` of the SAP-MCP server.
---

# CreatePackage

Creates package `name` under `parent` and returns `OK: created package …`.

**Access:** writes to SAP (needs `allow_write`; `name` and `parent` in
`write_packages`; `transport` for a non-local package; ask the user first) ·
**Mode:** focused · **Group:** none

## When to use

- A new local package (`$...`) for throw-away work.
- A new customer sub-package before creating objects in it.

## When not to use

- Inspect contents of an existing package → `GetPackage`.

## Call

```
CreatePackage(system, name, description, parent="$TMP", transport=None)
```

- `name`: `Z*`, `Y*`, `$*` or a customer namespace; local packages start
  with `$`.
- `description`: short text of the package.
- `parent`: default `$TMP`. `""` creates a root package with no parent.
- `transport`: required when `name` is not local and `require_transport`
  is on.

## Example

```
CreatePackage("DEV", "$ZDEMO_TEST", "Scratch objects for tests")
  OK: created package $ZDEMO_TEST under $TMP

CreatePackage("DEV", "ZDEMO_SUB", "Demo sub-package", parent="ZDEMO",
              transport="DEVK900123")
  OK: created package ZDEMO_SUB under ZDEMO
```

## Gotchas

- `name` and `parent` must both match `write_packages`. This is checked up
  front because a package outside that list could be created but nothing
  could ever be written into it.
- SAP standard names are always refused.
- A transportable package records itself in the transport; ask the user
  which request to use (`ListTransports`).
- To remove a package later, empty it, then `DeleteObject` with type DEVC.

## Related

`ListTransports` (before), `WriteSource`, `GetPackage`, `DeleteObject`.
