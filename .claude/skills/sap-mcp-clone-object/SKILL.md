---
name: sap-mcp-clone-object
description: Copies an object to a new name in a package, renaming references to the old name inside the source, and activates the copy. For a class every non-empty include is copied too. Use when the user asks to copy, duplicate or make a Z copy of a program, class or interface. Prefer `GetSource` plus `WriteSource` when the copy also needs other changes. Tool `CloneObject` of the SAP-MCP server.
---

# CloneObject

Reads the source, swaps the old name for the new one, writes the target and
activates it.

**Access:** writes to SAP (needs `allow_write`, target package in
`write_packages`, `transport` for non-local packages; ask the user first) ·
**Mode:** focused · **Group:** none

## When to use

- A copy of a customer object or of a standard program/class as a starting
  point (the source may be standard, the target must be customer).
- Copying a class with its local definitions, implementations, macros and
  test classes.

## When not to use

- The target already exists → the tool refuses; use `EditSource` or
  `WriteSource` on it.
- Function modules: there is no `parent` parameter → `GetSource` +
  `WriteSource`.

## Call

```
CloneObject(system, object_type, source_name, target_name, package,
            transport=None, activate=True)
```

- `package`: where the copy goes.
- `transport`: required for a non-local package while `require_transport`
  is on.
- `activate=False`: leave the copy inactive.

## Example

```
CloneObject("DEV", "CLAS", "ZCL_DEMO", "ZCL_DEMO_V2", "$TMP")
  OK: copied CLAS ZCL_DEMO → ZCL_DEMO_V2 in $TMP (main, implementations, testclasses)
```

## Gotchas

- Renaming is whole-word and case-insensitive: `ZCL_DEMO` becomes
  `ZCL_DEMO_V2`, `ZCL_DEMO_X` is left alone. It also hits comments and
  string literals with that word.
- Only the object's own name is renamed. References to other objects (a
  companion interface, a helper class) still point to the originals.
- The copy goes through the `WriteSource` path: syntax errors → nothing
  written. For a class, includes already written stay inactive if a later
  one fails; the error says which.

## Related

`CompareSource` (after), `WriteSource`, `DeleteObject`.
