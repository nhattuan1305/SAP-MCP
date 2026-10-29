---
name: sap-mcp-get-interface
description: Reads the source of a global ABAP interface by name, a thin wrapper around `GetSource` available only in expert mode. Use when the server runs in expert mode and the user asks to show the definition of an interface such as ZIF_DEMO. Prefer `GetSource` with object_type INTF, which is always available and can return a line window. Tool `GetInterface` of the SAP-MCP server.
---

# GetInterface

Returns the full source of one global interface.

**Access:** read-only · **Mode:** expert only · **Group:** none

## When to use

- Expert mode, reading an interface definition whose name you know.

## When not to use

- Any normal case → `GetSource("DEV", "INTF", name)`. Same result, always
  available.
- Only the method list → `GetObjectStructure`.
- Classes implementing it → `GetTypeHierarchy(..., object_type="INTF")`.

## Call

```
GetInterface(system, name)
```

- `name`: global interface name.

## Example

```
GetInterface("DEV", "ZIF_DEMO")
  INTERFACE zif_demo PUBLIC.
    METHODS run RETURNING VALUE(rv_ok) TYPE abap_bool.
  ENDINTERFACE.
```

## Gotchas

- Passing a class name fails; this reads interfaces only. `GetClassInfo`
  accepts either.

## Related

`GetSource`, `GetObjectStructure`, `GetTypeHierarchy`.
