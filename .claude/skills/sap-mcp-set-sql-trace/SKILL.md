---
name: sap-mcp-set-sql-trace
description: Switches the ST05 SQL trace on for one user or off again and returns the new trace state with the link to the trace records. Use when the user wants the SQL statements a transaction, Fiori app or RFC really sends, which StartTrace cannot reach, or to switch off a forgotten trace. Prefer `StartTrace` with `GetTrace` to measure one ABAP program run from here, and `GetSQLTraceState` only to look. Tool `SetSQLTrace` of the SAP-MCP server.
---

# SetSQLTrace

Switches the ST05 SQL trace of the application server on (for one user) or
off.

**Access:** changes the system's trace state (needs `allow_debug`; tell
the user, a running trace slows the server) · **Mode:** focused ·
**Group:** P

## When to use

- Recording the SQL of something run outside this server: a Fiori app, a
  SAP GUI transaction, an inbound RFC or OData call.
- `GetSQLTraceState` shows a trace left on: switch it off.

## When not to use

- Measuring one program run from here → `StartTrace` + `GetTrace`.
- Only checking the state → `GetSQLTraceState`.

## Call

```
SetSQLTrace(system, on, user='')
```

- `on`: `True` switches on, `False` off.
- `user`: whose statements to record; empty = the logged-on user.

## Example

```
SetSQLTrace("DEV", True, "DEVUSER")
  SQL trace on DEV_00 (sap.example.com)
    active: sqlOn
    filtered by: traceUser=DEVUSER
    ...
```

## Gotchas

- Always switch it off when done: the trace slows the whole application
  server and fills the trace files.
- Every application server is switched; the reply lists the others as
  "also switched on", which is this call's doing, not someone else's trace.
- The records are not served over ADT on NetWeaver 7.58: open the Fiori
  link in the reply (SQL Trace Analysis) or ST05.

## Related

`GetSQLTraceState`, `StartTrace`, `GetTrace`, `FindUser`.
