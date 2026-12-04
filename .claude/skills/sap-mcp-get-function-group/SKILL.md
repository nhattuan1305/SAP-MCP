---
name: sap-mcp-get-function-group
description: Lists the function modules of an ABAP function group, each with a uri for reading. Use when the user asks "which function modules are in ZDEMO_FG", "show me the FMs of this group", or before reading one module of a group. Prefer `GetSource` with object_type FUNC to read one module's code, and `SearchObject` when only the module name is known. Tool `GetFunctionGroup` of the SAP-MCP server.
---

# GetFunctionGroup

Returns the content of a function group as type, name and uri lines.

**Access:** read-only · **Mode:** focused · **Group:** none

## When to use

- Seeing what a function group offers before choosing a module.
- Collecting uris for `GetSource(uri=...)` or `GrepObjects`.

## When not to use

- Reading a function module → `GetSource("DEV", "FUNC", name)`; the group
  is looked up automatically.
- Finding a module by name pattern → `SearchObject`.

## Call

```
GetFunctionGroup(system, name)
```

- `name`: function group name, without the `SAPL` prefix.

## Example

```
GetFunctionGroup("DEV", "ZDEMO_FG")
  FUGR/FF    Z_DEMO_FM — Read demo data	[/sap/bc/adt/functions/groups/zdemo_fg/fmodules/z_demo_fm]
```

## Gotchas

- A missing group gives `function group X not found`, not an empty list.
- `GetSource` with FUGR reads only the main program (`SAPL<group>`, its
  `INCLUDE` lines). Read the modules or includes (INCL `L<group>TOP`,
  `L<group>F01`) one by one.

## Related

`SearchObject` (before), `GetSource` (after), `GrepObjects`.
