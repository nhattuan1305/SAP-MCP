---
name: sap-mcp-get-table-structure
description: Lists the columns of a DDIC table, structure or view, or a CDS view or entity, with key flag, type, length, data element, check table and description, and says whether it is client-dependent. Use before writing SQL, when the user asks what fields a table has, which column holds something, or whether data differs per client. Prefer `GetSource` with DDLS for the full CDS definition. Tool `GetTableStructure` of the SAP-MCP server.
---

# GetTableStructure

Returns the column list of a table, structure or CDS entity, plus whether its
data is client-dependent.

**Access:** read-only · **Mode:** focused · **Group:** none

## When to use

- Before `RunQuery` or `GetTableContents`, so you never guess column names.
- Error "Unknown column" or a wrong field name in your SQL.
- Deciding whether to switch client (`DEV:200`) to find data.

## When not to use

- Name of the table unknown → `SearchObject('ZDEMO*')` first.
- Annotations, associations or parameters of a CDS view → `GetSource('DDLS',
  ...)`.

## Call

```
GetTableStructure(system, table)
```

- `table`: DDIC table, structure, view, or CDS view/entity name.

## Example

```
GetTableStructure("DEV", "T001")
  Table T001 — Company Codes
  Client-dependent: YES. Data differs between clients; ...
  FIELD  KEY  TYPE  LEN  DEC  DATA ELEMENT  CHECK TABLE  DESCRIPTION
  MANDT  X    CLNT  3         MANDT         T000         Client
  BUKRS  X    CHAR  4         BUKRS                      Company Code
  BUTXT       CHAR  25        BUTXT_PRE                  Name of Company Code
```

## Gotchas

- Descriptions are in English when available, otherwise the logon language.
- `.INCLUDE` / `.APPEND` rows show the included structure in the data element
  column.
- For CDS entities only data-element descriptions appear; `@EndUserText`
  labels are not shown.
- Read through the same endpoint as `RunQuery`, so the SAP user needs read
  access to the DDIC tables (`DD03L`, `DD03ND`, text tables).
- Not found in either place → the tool suggests checking the name with
  `SearchObject`.

## Related

`RunQuery`, `GetTableContents` (after), `SearchObject` (before).
