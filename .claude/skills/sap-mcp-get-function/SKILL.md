---
name: sap-mcp-get-function
description: Reads the source of a function module by name, looking up its function group if not given, a thin wrapper around `GetSource` available only in expert mode. Use when the server runs in expert mode and the user asks to show a function module such as Z_DEMO_FM or BAPI_USER_GET_DETAIL. Prefer `GetSource` with object_type FUNC, which is always available and can return a line window. Tool `GetFunction` of the SAP-MCP server.
---

# GetFunction

Returns the full source of one function module.

**Access:** read-only · **Mode:** expert only · **Group:** none

## When to use

- Expert mode, reading a whole function module whose name you know.

## When not to use

- Any normal case → `GetSource("DEV", "FUNC", name)`. Same automatic group
  lookup, always available, supports a line window.
- All modules of a group → `GetFunctionGroup`.
- Name unknown → `SearchObject`.

## Call

```
GetFunction(system, name, function_group='')
```

- `function_group`: leave empty and the server finds the group in TFDIR.

## Example

```
GetFunction("DEV", "Z_DEMO_FM")
  FUNCTION z_demo_fm
    IMPORTING
      iv_bukrs TYPE bukrs.
  ...
  ENDFUNCTION.
```

## Gotchas

- The TFDIR lookup fails with "not found in TFDIR" when the name is wrong;
  check it with `SearchObject`.
- Only the module itself. The group's TOP include and form routines are
  separate includes.

## Related

`GetSource`, `GetFunctionGroup`, `SearchObject` (before).
