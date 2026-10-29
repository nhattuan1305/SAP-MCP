---
name: sap-mcp-lock-object
description: Acquires an SAP modification lock on a customer object and returns the lock handle. Use only for the manual lock, write, unlock sequence with `UpdateSource` (expert mode), or when the user explicitly asks to lock an object. Prefer `WriteSource` or `EditSource`, which lock and unlock by themselves. Tool `LockObject` of the SAP-MCP server.
---

# LockObject

Locks the object for modification and returns `OK: lock handle = …`.

**Access:** writes to SAP (needs `allow_write`, package in `write_packages`;
no transport needed to lock; ask the user first) · **Mode:** focused ·
**Group:** none

## When to use

- Manual flow: `LockObject` → `UpdateSource` → `Activate` → `UnlockObject`.

## When not to use

- Normal writing → `WriteSource` / `EditSource` lock, write and unlock in one
  call. Locking by hand only adds a way to leave the object locked.

## Call

```
LockObject(system, object_type, name, parent=None)
```

- `parent`: the function group, for FUNC.

## Example

```
LockObject("DEV", "PROG", "ZDEMO_REPORT")
  OK: lock handle = 4C0A1B2C3D4E5F60
```

## Gotchas

- Same rules as writing: only customer objects in `write_packages`; SAP
  standard objects are always refused.
- The lock lives in this server's session for that system and client. A
  handle taken on `DEV:200` must be used with `DEV:200` again; `DEV` is a
  different session.
- Always finish with `UnlockObject`. Otherwise the object stays locked, also
  for real users in SE80, until the lock expires.

## Related

`UpdateSource` (after), `UnlockObject` (always after), `WriteSource`.
