---
name: sap-mcp-update-source
description: Writes raw source with a lock handle you manage yourself (from `LockObject`), without syntax check and without activation, expert mode only. Use only when the user explicitly wants to control the lock, write, unlock sequence by hand. Prefer `WriteSource` or `EditSource` for every normal write, since they check syntax, lock, unlock and activate for you. Tool `UpdateSource` of the SAP-MCP server.
---

# UpdateSource

PUTs the given source over the current one, using your lock handle. The new
version stays inactive.

**Access:** writes to SAP (needs `allow_write`, package in `write_packages`,
`transport` for non-local packages; ask the user first) · **Mode:** expert
only · **Group:** none

## When to use

- A manual sequence: `LockObject` → `UpdateSource` → `Activate` →
  `UnlockObject`.

## When not to use

- Normal writes → `WriteSource` (whole source) or `EditSource` (one change).
  Both exist in focused mode and cover nearly every job.

## Call

```
UpdateSource(system, object_type, name, source, lock_handle,
             transport=None, parent=None, include=None)
```

- `source`: the **complete** source. It replaces everything.
- `lock_handle`: from `LockObject`, on the same system and client suffix.
- `parent`: the function group, for FUNC. `include`: class include.

## Example

```
UpdateSource("DEV", "PROG", "ZDEMO_REPORT", full_source,
             "4C0A1B2C3D4E5F60")
  OK: wrote PROG ZDEMO_REPORT (not activated)
```

## Gotchas

- No syntax check: broken code is written as is. Run `SyntaxCheck` first.
- Never send an excerpt from `GetSource` (`around`, `from_line`/`to_line`):
  writing a window back deletes the rest of the object.
- Not activated → call `Activate`, then `UnlockObject`.
- A lock handle from `DEV:200` only works with `DEV:200`.

## Related

`LockObject` (before), `Activate`, `UnlockObject` (after), `WriteSource`.
