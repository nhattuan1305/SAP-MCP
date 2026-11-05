---
name: sap-mcp-write-lock-object
description: Creates or updates a lock object (EZ or EY name) on one custom table and activates it, so SAP generates the ENQUEUE_ and DEQUEUE_ function modules. Use when the user asks for a lock object, or code must lock rows of a Z table before changing them so two users cannot edit the same record. Prefer an existing lock object when FindReferences shows one on the table. Tool `WriteLockObject` of the SAP-MCP server.
---

# WriteLockObject

Writes the lock object (SE11), activates it and returns the names of the
generated lock modules.

**Access:** writes to SAP (needs `allow_write`, package in `write_packages`,
`transport` for non-local packages; ask the user first) · **Mode:** focused
· **Group:** none

## When to use

- A new Z table whose rows are edited by programs or dialogs.
- Changing which key fields the ENQUEUE_/DEQUEUE_ modules take.

## When not to use

- Locks over several tables (secondary tables): not supported, use SE11.

## Call

```
WriteLockObject(system, name, description, table, parameters=None,
                lock_mode="E", allow_rfc=False, package=None, transport=None)
```

- `name`: must start with `EZ` or `EY`.
- `table`: the primary table. Its key fields are read from the system and
  become the lock parameters.
- `parameters`: key fields the lock modules expose. Default: all keys.
- `lock_mode`: `E` write lock (default), `S` read lock, `X` exclusive not
  cumulative, `O` optimistic.
- `package`: required only to create.
- `transport`: required for a non-local package while `require_transport`
  is on.

## Example

```
WriteLockObject("DEV", "EZDEMO", "Lock demo rows", "ZDEMO_TABLE",
                package="$TMP")
  OK: created ENQU EZDEMO and activated it
    Lock modules: ENQUEUE_EZDEMO, DEQUEUE_EZDEMO
```

## Gotchas

- The table must exist and be active first. Otherwise nothing is written.
- An update replaces the whole definition and clears secondary tables.
- Call the modules with `_scope = '2'` (default) and always DEQUEUE in the
  same LUW, or the lock stays until the session ends.

## Related

`WriteSource` (the table), `GetSource` (FUNC `ENQUEUE_<name>`),
`DeleteObject`.
