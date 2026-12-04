---
name: sap-mcp-get-sql-trace-state
description: Shows the ST05 trace state of an SAP system, which trace types (SQL, buffer, enqueue, RFC, HTTP and others) are on, who they filter on and who last switched them. Use when the system feels slow for everyone, to check for a forgotten ST05 trace, or when the user asks whether an SQL trace is running. Prefer `StartTrace` and `GetTrace` to measure the SQL of a specific program. Tool `GetSQLTraceState` of the SAP-MCP server.
---

# GetSQLTraceState

Returns which ST05 trace types are active, the filter (user, transaction,
program…), who changed the state last and a link to the trace records.

**Access:** read-only · **Mode:** focused · **Group:** P

## When to use

- The whole system is slow with no obvious cause: a trace left on slows down
  everything without any visible sign from outside.
- Confirming a colleague switched their ST05 trace off.

## When not to use

- Seeing the actual SQL statements of a program → `StartTrace` + `GetTrace`.
- Listing ABAP runtime measurements → `ListTraces`.

## Call

```
GetSQLTraceState(system)
```

## Example

```
GetSQLTraceState("DEV")
  SQL trace on DEV_00 (sap.example.com)
    active: sqlOn, bufOn
    filtered by: traceUser=DEVUSER
    last changed by: DEVUSER at 2026-10-27T08:12:00Z
    ⚠ a running trace slows down the whole system: turn it off in ST05 ...

  Trace records are not served over ADT REST on NetWeaver 758. View them at:
    https://sap.example.com:44300/...
```

## Gotchas

- Read only. The tool cannot switch a trace on or off. Tell the user to do it
  in ST05.
- Trace records themselves are not available over ADT REST on NetWeaver 758,
  only the Fiori link returned at the end.
- The details are those of the application server the session runs on. A
  trace switched on on another server of the same system is listed as
  "also on, other application server", since it slows that server too.

## Related

`StartTrace`, `GetTrace`, `ListTraces`.
