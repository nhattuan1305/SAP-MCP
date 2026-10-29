---
name: sap-mcp-unlock-object
description: Releases this server session's lock on an object and verifies from a separate session that the object is really unlocked. Use after `LockObject` / `UpdateSource`, or when a write tool warns that the lock could NOT be released, or when the user says an object is locked by the agent. Prefer checking SM12 in SAP GUI when the lock belongs to another user. Tool `UnlockObject` of the SAP-MCP server.
---

# UnlockObject

Releases the lock and then tries to lock the object from a second session to
prove it is free.

**Access:** changes lock state only (no permission switch is checked) ·
**Mode:** focused · **Group:** none

## When to use

- Closing a manual `LockObject` → `UpdateSource` sequence.
- A `WriteSource`, `EditSource` or DDIC write returned "the lock … could NOT
  be released".

## When not to use

- Locks held by another user or session → this tool cannot release them; the
  user checks SM12.

## Call

```
UnlockObject(system, object_type, name, lock_handle, parent=None)
```

- `lock_handle`: the value from `LockObject`. SAP does not check it, so any
  value releases this session's lock.
- `parent`: the function group, for FUNC.

## Example

```
UnlockObject("DEV", "PROG", "ZDEMO_REPORT", "4C0A1B2C3D4E5F60")
  OK: PROG ZDEMO_REPORT is unlocked (verified from a separate session)
```

## Gotchas

- Use the same system and client suffix as the lock (`DEV:200` lock →
  `DEV:200` unlock); each one is its own session.
- `Error: … is still locked (by another session or user). Check SM12` means
  the lock is not ours. Do not retry in a loop; tell the user.
- `Error: SAP did not confirm the lock release` → report it; the user can
  check SM12 before anything is written again.

## Related

`LockObject` (before), `UpdateSource`.
