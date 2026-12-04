---
name: sap-mcp-get-cds-dependencies
description: Returns the whole SQL dependency tree of a CDS view as Eclipse's Dependency Analyzer computes it - every FROM and JOIN source on every level with its type and whether it has an access control (DCL). Use when the user asks what a CDS view reads from, which database tables are behind it, why it is slow, how deep the view stack is, or what a change to a base view affects upwards. Prefer `GetSource` with object_type DDLS for the view's own code and `FindReferences` for who uses the view. Tool `GetCdsDependencies` of the SAP-MCP server.
---

# GetCdsDependencies

Draws the SQL dependency tree of one CDS view, down to the database tables.

**Access:** read-only · **Mode:** focused · **Group:** none

## When to use

- "Which tables does `I_PRODUCT` read?", "why is this view slow?" (many
  levels, many joins), "is there a DCL somewhere below?".
- Before changing a base view, to see the stack it belongs to.

## When not to use

- The view's own definition, associations, annotations → `GetSource`
  (`DDLS`), `GetAnnotationChain`.
- Who uses the view → `FindReferences`.

## Call

```
GetCdsDependencies(system, ddls, max_lines=300)
```

- `ddls`: DDL source name (usually the CDS entity name).
- `max_lines`: cut for very deep stacks.

## Example

```
GetCdsDependencies("DEV", "ZDEMO_I_ITEM")
  ZDEMO_I_ITEM (DDLS) [DCL]
    FROM ZDEMO_R_ITEM (DDLS)
      FROM ZDEMO_TABLE (TABL)
      LEFT OUTER JOIN T001 (TABL)
```

## Gotchas

- Associations are not in the tree: they become SQL sources only where a
  consumer uses them.
- A node met twice is listed again with `[see above]` and not expanded.

## Related

`GetSource`, `GetAnnotationChain`, `FindReferences`, `GetTableStructure`.
