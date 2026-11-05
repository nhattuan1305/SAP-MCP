---
name: sap-mcp-write-table-type
description: Creates or updates a DDIC table type (row type from a structure, table or data element, or a predefined type; standard, sorted or hashed; primary key) and activates it. Use when the user asks for a table type, or a method, function module or structure parameter needs a global internal table type. Prefer a local TYPES declaration when only one program uses the table. Tool `WriteTableType` of the SAP-MCP server.
---

# WriteTableType

Writes the whole table type definition, then activates it.

**Access:** writes to SAP (needs `allow_write`, package in `write_packages`,
`transport` for non-local packages; ask the user first) · **Mode:** focused
· **Group:** none

## When to use

- A global table type for a class method, function module or RFC parameter.
- Changing the row type, table kind or key of an existing table type.

## When not to use

- A table used by one program only → declare it with `TYPES` in the code.
- The row structure does not exist yet → create it first with
  `WriteSource("STRU", ...)` or `WriteSource("TABL", ...)`.

## Call

```
WriteTableType(system, name, description, row_type=None, data_type=None,
               length=None, decimals=0, access="standard", key_fields=None,
               unique=False, package=None, transport=None)
```

- Give either `row_type` (structure, table or data element), or
  `data_type` + `length` (e.g. CHAR 10).
- `access`: `standard`, `sorted` or `hashed`.
- `key_fields`: key columns of the row type. Empty = standard key.
- `unique`: only for `sorted`. `hashed` is always unique, `standard` never.
- `package`: required only to create. On update the table type keeps its own
  package.
- `transport`: required for a non-local package while `require_transport`
  is on.

## Example

```
WriteTableType("DEV", "ZTT_DEMO", "Demo rows", row_type="ZDEMO_TABLE",
               access="sorted", key_fields=["ID"], unique=True,
               package="$TMP")
  OK: created TTYP ZTT_DEMO and activated it
```

## Gotchas

- A key field that is not a column of the row type fails at activation.
  A new table type that fails is deleted again.
- An update replaces the whole definition: secondary keys and range-table
  settings are cleared. Warn the user before updating a table type that has
  them.

## Related

`WriteSource` (row structure), `GetTableStructure`, `DeleteObject`.
