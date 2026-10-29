---
name: sap-mcp-get-table-contents
description: Shows the rows of one SAP table with an optional WHERE condition and column list, without writing SQL. Use when the user asks to show, look into or check entries of a table ("show me T001", "what is in ZDEMO_TABLE for company 1000"), like SE16. Prefer `RunQuery` for joins, aggregates or COUNT, and `GetTableStructure` first when column names are unknown. Tool `GetTableContents` of the SAP-MCP server.
---

# GetTableContents

Builds `SELECT <columns> FROM <table> WHERE <where>` for you and returns the
rows.

**Access:** read-only · **Mode:** focused · **Group:** none

## When to use

- Quick look at a table, SE16 style.
- Simple filter on one table.

## When not to use

- Joins, `GROUP BY`, `COUNT( * )`, sorting → `RunQuery`.
- Column names unknown → `GetTableStructure` first.

## Call

```
GetTableContents(system, table, max_rows=50, where='', columns='')
```

- `table`: one table or view name.
- `where`: Open SQL condition without the `WHERE` keyword, e.g.
  `"land1 = 'DE'"`. Must not contain `;`.
- `columns`: comma-separated list, default `*`. Narrow it on wide tables.
- `max_rows`: default 50, hard limit 500.

## Example

```
GetTableContents("DEV", "T001", where="land1 = 'DE'", columns="bukrs, butxt, waers")
  BUKRS  BUTXT            WAERS
  -----  ---------------  -----
  1000   Demo Company DE  EUR
  1/1 rows — SAP 2.1 ms
```

## Gotchas

- Same endpoint as `RunQuery`: SAP accepts only SELECT, so `allow_write` is not
  needed. The SAP user's authorizations are the only fence on what can be read.
- Data is client-dependent. Empty result where data is expected → check the
  client (`DEV:200`) before concluding.
- Amounts (CURR) get the currency's real decimals only when the currency
  column is selected too (always true with the default `*`); otherwise a note
  says the value is as stored.
- "(more rows available …)" means `max_rows` cut the result.
- Error in Japanese or German → call again with `DEV:EN`.

## Related

`GetTableStructure` (before), `RunQuery`.
