---
name: sap-mcp-compare-source
description: Shows a unified diff between the active sources of any two objects on one system. Use when the user asks how two programs, classes or function modules differ, how a Z copy differs from its standard original, or to check a clone against its source. Prefer `GetObjectInfo` plus `GetSource` with a version uri to compare against an older version of the same object. Tool `CompareSource` of the SAP-MCP server.
---

# CompareSource

Reads both sources and returns a unified diff, or a line saying they are
identical.

**Access:** read-only · **Mode:** focused · **Group:** none

## When to use

- A customer copy versus the SAP original (`ZDEMO_REPORT` vs `RSPARAM`).
- Two similar objects, before merging or cleaning one up.
- Checking what `CloneObject` changed.

## When not to use

- Two versions of one object → `GetObjectInfo` lists versions with a uri,
  read the old one with `GetSource(uri=...)`.
- Different systems: both objects are read from the same `system`.

## Call

```
CompareSource(system, left_type, left_name, right_type, right_name,
              left_parent=None, right_parent=None, context=3)
```

- `left_type` / `right_type`: may differ (e.g. PROG vs INCL).
- `left_parent` / `right_parent`: function group, for FUNC (optional).
- `context`: unchanged lines shown around each change.

## Example

```
CompareSource("DEV", "CLAS", "ZCL_DEMO", "CLAS", "ZCL_DEMO_OLD")
  --- CLAS ZCL_DEMO
  +++ CLAS ZCL_DEMO_OLD
  @@ -12,3 +12,3 @@
  -    rv_total = 1.
  +    rv_total = 0.
```

## Gotchas

- For classes only the main source is compared, not the local includes.
- Large objects produce long diffs; lower `context` to `0` or `1`.
- Identical → `The two objects are identical: …`.

## Related

`GetSource`, `CloneObject`, `GetObjectInfo`.
