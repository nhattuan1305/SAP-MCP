---
name: sap-mcp-list-dumps
description: Lists the most recent ABAP short dumps (ST22) on an SAP system, optionally filtered by user, error, program or date. Use when the user reports a crash, a runtime error or a dump ("my report dumped", "any ST22 today", "what is crashing in ZDEMO_REPORT"), or before reading one dump in detail. Prefer `GetDump` once you have a dump id. Tool `ListDumps` of the SAP-MCP server.
---

# ListDumps

Returns the newest short dumps with time, user, runtime error, program, title
and the dump id that `GetDump` needs.

**Access:** read-only · **Mode:** focused · **Group:** P

## When to use

- Starting point for any "program error" question: find the dump, then read it.
- Checking whether a fix stopped a recurring dump (`since` = today).

## When not to use

- You already have the dump id → `GetDump`.
- Performance problems with no crash → `StartTrace` / `GetTrace`.

## Call

```
ListDumps(system, user='', error='', program='', since='', max_rows=20)
```

- `user`, `error`, `program`: case-insensitive "contains" matches
  (`error='ZERODIVIDE'`, `program='ZDEMO'`).
- `since`: a date, `YYYY-MM-DD` (also `YYYYMMDD`, `DD.MM.YYYY`, `DD/MM/YYYY`).
  Anything else is rejected rather than silently matching nothing.
- `max_rows`: default 20, capped at 100.

## Example

```
ListDumps("DEV", program="ZDEMO_REPORT", since="2026-10-28")
  TIME                 USER        ERROR                             PROGRAM
  2026-10-28 10:15:30  DEVUSER     COMPUTE_INT_ZERODIVIDE            ZDEMO_REPORT
      Division by 0 (type I or INT8)
      id: /sap/bc/adt/runtime/dump/20261028101530...
  1 matched out of 100 checked, more exist: narrow the filter
```

## Gotchas

- SAP ignores filters on this endpoint and always sends the full list, so the
  MCP server filters itself. With any filter it scans only the 100 newest
  dumps. "more exist: narrow the filter" means older dumps were not checked.
- Pass the `id` to `GetDump` exactly as printed: it contains encoded spaces,
  and re-encoding it makes SAP answer 404.

## Related

`GetDump` (after), `GetSource`, `FindReferences`.
