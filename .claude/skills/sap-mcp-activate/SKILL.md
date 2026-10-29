---
name: sap-mcp-activate
description: Activates one inactive ABAP or DDIC object and returns the activation errors if it fails. Use when the user asks to activate an object, after a write done with activate=False, after `UpdateSource` or `CreateObject`, or when `GetInactiveObjects` lists something pending. Prefer `ActivatePackage` to activate everything inactive in a package at once. Tool `Activate` of the SAP-MCP server.
---

# Activate

Activates a single object and reports `OK` or SAP's activation messages.

**Access:** writes to SAP (needs `allow_write`; ask the user first) ·
**Mode:** focused · **Group:** none

## When to use

- After `WriteSource`/`EditSource` with `activate=False`, or after
  `UpdateSource`, which never activates.
- After fixing the cause of an earlier activation error.
- An object shows up in `GetInactiveObjects`.

## When not to use

- Several objects in one package → `ActivatePackage` (activates them
  together, so they can see each other).
- Just checking whether code compiles → `SyntaxCheck` changes nothing.

## Call

```
Activate(system, object_type, name, parent=None)
```

- `object_type`: e.g. PROG, CLAS, INTF, FUNC, DOMA, DTEL, DDLS.
- `parent`: the function group, for FUNC.

## Example

```
Activate("DEV", "CLAS", "ZCL_DEMO")
  OK: activated CLAS ZCL_DEMO

Activate("DEV", "PROG", "ZDEMO_REPORT")
  Error: activation of PROG ZDEMO_REPORT failed:
    - Field "LV_X" is unknown.
```

## Gotchas

- Only `allow_write` is checked here, not `write_packages`. Activate only
  objects the user asked you to touch.
- Activating publishes the inactive version: from then on it is what runs.
- Objects that depend on each other (a class and the interface it
  implements) may need to be activated together → `ActivatePackage`.
- Error in Japanese or German → call again with `DEV:EN`.

## Related

`GetInactiveObjects` (before), `SyntaxCheck`, `ActivatePackage`.
