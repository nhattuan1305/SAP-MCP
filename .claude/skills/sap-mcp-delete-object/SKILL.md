---
name: sap-mcp-delete-object
description: Permanently deletes a customer object after SAP's own deletion check agrees, and verifies it is gone. Use only when the user explicitly asks to delete a named object such as a test program, a class, a DDIC object, a CDS view or an empty package. Prefer `FindReferences` first to see who still uses the object. Tool `DeleteObject` of the SAP-MCP server.
---

# DeleteObject

Asks SAP whether the object may be deleted, deletes it, then checks that it
no longer exists. This cannot be undone.

**Access:** deletes in SAP (needs `allow_write` **and** `allow_delete`,
package in `write_packages`, `transport` for non-local packages; ask the
user first, naming the exact object) · **Mode:** focused · **Group:** none

## When to use

- Removing an object the user names: a throw-away report, an object created
  by mistake, a shell left behind by a failed run.

## When not to use

- Removing code inside an object → `EditSource`.
- Unsure whether it is still used → `FindReferences` first.

## Call

```
DeleteObject(system, object_type, name, transport=None, parent=None)
```

- `object_type`: PROG, INCL, CLAS, INTF, FUGR (with its modules), FUNC,
  TABL, STRU, DTEL, DOMA, TTYP, ENQU, MSAG, DDLS, DDLX, DCLS, BDEF, SRVD,
  SRVB, ENHO, DEVC. TRAN is not supported. ENHO covers both a source-code
  enhancement and a BAdI implementation (`ENHO/XHB`); the tool finds out
  which. Unpublish an SRVB first with
  `PublishServiceBinding(unpublish=True)`.
- `parent`: the function group, for FUNC; looked up when omitted.
- `transport`: required for a non-local package while `require_transport`
  is on. DEVC is checked against its own name.

## Example

```
DeleteObject("DEV", "PROG", "ZDEMO_REPORT")
  OK: deleted PROG ZDEMO_REPORT

DeleteObject("DEV", "DOMA", "ZDO_STATUS")
  Error: SAP refuses to delete DOMA ZDO_STATUS. Nothing was deleted:
    - still used by 1 other objects
```

## Gotchas

- Only customer objects (`Z*`, `Y*`, `$*`, own namespace) in
  `write_packages`. SAP standard is always refused.
- SAP refuses objects still used by DDIC objects, packages that are not
  empty and modified standard objects. The reasons come back and nothing is
  deleted.
- A very large where-used list can make SAP's check time out; nothing is
  deleted then.
- An `OK` may carry warnings about weak references that need fixing.
- `allow_delete` off → the error names the switch. Do not ask the user to
  turn it on just to finish a task.

## Related

`FindReferences` (before), `ListTransports`, `GetInactiveObjects`.
