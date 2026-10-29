---
name: sap-mcp-get-inactive-objects
description: Lists the logged-on SAP user's inactive objects (saved but not yet activated) across all packages. Use when the user asks what is still inactive, why a change has no effect at runtime, or before activating after a series of writes. Prefer `ActivatePackage` with preview=True to see only one package's pending objects. Tool `GetInactiveObjects` of the SAP-MCP server.
---

# GetInactiveObjects

Returns one line per inactive object: type, name and ADT uri.

**Access:** read-only · **Mode:** focused · **Group:** none

## When to use

- A change "does not work": the new code may still be inactive, so the old
  active version is what runs.
- After writes with `activate=False`, a failed activation, or `UpdateSource`.
- Before `ActivatePackage`, to see the whole picture.

## When not to use

- Pending objects of one package only → `ActivatePackage(..., preview=True)`.
- Another user's inactive objects: this tool cannot show them.

## Call

```
GetInactiveObjects(system)
```

No parameters besides `system`. Use the `DEV:200` suffix if the work was
done in another client.

## Example

```
GetInactiveObjects("DEV")
  CLAS/OC    ZCL_DEMO	[/sap/bc/adt/oo/classes/zcl_demo]
  PROG/P     ZDEMO_REPORT	[/sap/bc/adt/programs/programs/zdemo_report]
```

Nothing pending → `(no objects)`.

## Gotchas

- The list belongs to the SAP user configured for the system, not to the
  person chatting. Everything the server wrote shows up under that user.
- The uri can go straight into `GetSource(uri=...)`.

## Related

`Activate`, `ActivatePackage`, `GetSource`.
