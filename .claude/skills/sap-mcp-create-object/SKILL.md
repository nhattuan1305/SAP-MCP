---
name: sap-mcp-create-object
description: Creates an empty object shell (no source) in a package, expert mode only. Use when an object must exist before its source is written by hand, or for types that need extra creation data such as a service binding (SRVB with its service definition and OData V2 or V4). Prefer `WriteSource`, which creates the object and writes its source in one call. Tool `CreateObject` of the SAP-MCP server.
---

# CreateObject

Creates the object with name, package and description only. No source, no
activation.

**Access:** writes to SAP (needs `allow_write`, package in `write_packages`,
`transport` for non-local packages; ask the user first) · **Mode:** expert
only · **Group:** none

## When to use

- Service binding (SRVB): it has no source, it needs `service_definition`.
  Activate it, then `PublishServiceBinding`.
- An empty shell for the manual `LockObject` → `UpdateSource` flow.

## When not to use

- Anything with source (PROG, CLAS, INTF, FUNC, DDLS…) → `WriteSource`
  creates and fills it in one step and removes the object again if the code
  does not compile. In focused mode this is the tool you have.
- Packages → `CreatePackage`. Domains, data elements, table types, lock
  objects, message classes → `WriteDomain`, `WriteDataElement`,
  `WriteTableType`, `WriteLockObject`, `WriteMessageClass`.

## Call

```
CreateObject(system, object_type, name, package, description="",
             transport=None, service_definition=None, parent=None,
             binding_version="V2")
```

- `transport`: required for a non-local package while `require_transport`
  is on.
- `service_definition`: required for SRVB.
- `binding_version`: SRVB only, `V2` or `V4` (OData version). The binding
  is created as a UI binding.
- `parent`: the function group, for FUNC and FUGR/I (function group
  include). INCL `LZDEMOF01` is created as FUGR/I of group `ZDEMO` without
  `parent`.

## Example

```
CreateObject("DEV", "INTF", "ZIF_DEMO", "$TMP", description="Demo interface")
  OK: created INTF ZIF_DEMO in $TMP
```

## Gotchas

- The shell stays behind if you never write it. Remove it with
  `DeleteObject` if the plan changes.
- SAP standard names are always refused.

## Related

`WriteSource` (normal path), `UpdateSource`, `Activate`,
`PublishServiceBinding`, `DeleteObject`.
