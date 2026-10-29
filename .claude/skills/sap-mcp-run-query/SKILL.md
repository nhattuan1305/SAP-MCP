---
name: sap-mcp-run-query
description: Runs an Open SQL SELECT on an SAP system and returns the result table (max 500 rows). Use when the user asks for data, counts or checks in SAP tables ("how many orders…", "is there a row in T001 for…", "which BTEs are active"), or to verify customizing. Prefer `GetTableContents` for a plain table dump without writing SQL, and call `GetTableStructure` first when column names are unknown. Tool `RunQuery` of the SAP-MCP server.
---

# RunQuery

Runs one Open SQL `SELECT` (or `WITH`) and returns the rows as a table.

**Access:** read-only · **Mode:** focused · **Group:** none

## When to use

- Answering a data question with filters, joins, `COUNT( * )`, `GROUP BY`.
- Checking customizing or registrations stored in tables.

## When not to use

- Column names unknown → `GetTableStructure` first; guessing wastes a call.
- Just "show me table X" → `GetTableContents` builds the SELECT for you.
- Exit / BTE / BAdI registrations → `FindExitRegistrations` queries all the
  right tables in one call.

## Call

```
RunQuery(system, sql, max_rows=50)
```

- `sql`: SAP **Open SQL**, not native DB SQL. Comma-separated field list.
- `max_rows`: default 50, hard limit 500. To count, use `COUNT( * )` /
  `GROUP BY` instead of fetching rows.

## Example

```
RunQuery("DEV", "SELECT bukrs, butxt FROM t001 WHERE land1 = 'DE'")
  BUKRS | BUTXT
  1000  | Demo Company DE
```

## Gotchas

- SAP itself rejects any write statement at this endpoint
  (`Only SELECT statement is allowed`), so `allow_write` is not needed.
  The real fence is the SAP user's authorizations: anything that user can
  read, the agent can read.
- Data is client-dependent. `DEV:200` reads client 200. An empty result
  where data is expected usually means the wrong client.
- SAP rejects literals containing line breaks and a column or alias that
  appears twice in the SELECT list.
- Amounts (CURR) get the currency's real decimals only when the matching
  currency column is in the SELECT (e.g. `WSL` together with `RWCUR`);
  otherwise the result carries a note.
- Error in Japanese or German → call again with `DEV:EN`.

## Related

`GetTableStructure` (before), `GetTableContents`, `FindExitRegistrations`.
