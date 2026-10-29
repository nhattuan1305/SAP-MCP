---
name: sap-mcp-activate-package
description: Mass-activates every inactive object of the logged-on user in one package, or with preview=True only lists what would be activated. Use when the user asks to activate a whole package, after writing several related objects inactive, or to see what is still pending in a package. Prefer `Activate` for a single object and `GetInactiveObjects` for all pending objects across packages. Tool `ActivatePackage` of the SAP-MCP server.
---

# ActivatePackage

Collects the user's inactive objects that belong to `package` and activates
them in one go.

**Access:** `preview=True` is read-only; activating writes to SAP (needs
`allow_write`; ask the user first) · **Mode:** focused · **Group:** none

## When to use

- Several objects were written with `activate=False` and must be activated
  together (class plus interface, table plus data elements).
- Cleaning up after a series of edits in one package.

## When not to use

- One object → `Activate`.
- Pending objects across all packages → `GetInactiveObjects`.

## Call

```
ActivatePackage(system, package, preview=False)
```

- `package`: the package whose inactive objects you want.
- `preview`: `True` lists the objects only, without activating anything.

## Example

```
ActivatePackage("DEV", "ZDEMO", preview=True)
  Would activate 2 object(s): ZCL_DEMO, ZIF_DEMO

ActivatePackage("DEV", "ZDEMO")
  OK: activated 2 objects: ZCL_DEMO, ZIF_DEMO
```

## Gotchas

- Only the logged-on SAP user's inactive objects are picked up. Other
  users' work is left alone.
- In a shared package such as `$TMP`, run `preview=True` first and show the
  list to the user: it may contain unrelated work in progress.
- Only `allow_write` is checked, not `write_packages`.
- Nothing pending → `No inactive objects in this package.` (preview) or
  `OK: no objects needed activation`.
- Errors come back as one list; fix them and call again.

## Related

`GetInactiveObjects`, `Activate`, `WriteSource` (with `activate=False`).
