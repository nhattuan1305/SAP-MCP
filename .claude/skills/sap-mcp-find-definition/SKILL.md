---
name: sap-mcp-find-definition
description: Resolves a symbol in an ABAP source (variable, type, class, method, function module) and returns its kind, name, declared type, short description and components. Use when the user asks what something in the code is, where it is defined, what type a variable has or which methods a referenced class offers (go to definition, F3). Prefer `GetSource` to read the body, and `FindReferences` for where-used. Tool `FindDefinition` of the SAP-MCP server.
---

# FindDefinition

Asks SAP what the symbol at a position in a source is, like F3 in Eclipse.

**Access:** read-only · **Mode:** focused · **Group:** none

## When to use

- "What is `lt_data`?", "what type is this?", "which methods does
  `CL_SALV_TABLE` have?".
- Understanding a symbol before reading or changing code around it.

## When not to use

- Reading the definition's body → `GetSource`.
- Who uses an object → `FindReferences`.

## Call

```
FindDefinition(system, object_type, name, symbol='', line=0, column=0, occurrence=1)
```

- `object_type`, `name`: the source that *contains* the symbol (`PROG`,
  `INCL`, `CLAS`, `INTF`, `FUNC`…). For `FUNC` the function group is looked
  up automatically.
- `symbol`: easiest way. The server finds its `occurrence`-th appearance in
  the source, skipping comment lines, and resolves it there.
- `line`, `column`: use instead of `symbol` when you know the exact position
  (line from 1, column from 0).

## Example

```
FindDefinition("DEV", "CLAS", "ZCL_DEMO", symbol="cl_salv_table")
  CLAS/OC  CL_SALV_TABLE
    Basis Class for Simple Tables
    (resolved from line 12, column 18)
    components (40):
      METH       FACTORY
      METH       DISPLAY
      ...
```

## Gotchas

- `symbol` is a case-insensitive text match. A short name can match inside a
  longer one (`lv_a` in `lv_amount`); raise `occurrence` or pass line/column.
- "Could not resolve a symbol" means SAP found nothing at that exact spot,
  usually a keyword, literal or blank. Check the position with `GetSource`.
- Only the first 40 components are listed.

## Related

`GetSource` (before and after), `FindReferences`.
