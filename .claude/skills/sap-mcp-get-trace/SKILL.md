---
name: sap-mcp-get-trace
description: Reads one ABAP runtime measurement as a time profile per call (hitlist) or as database accesses per table. Use when the user wants to know what is slow, which call or method takes the most time or how many database reads a run made, after `ListTraces` gave the trace id. Prefer `ListTraces` when no trace id is known yet. Tool `GetTrace` of the SAP-MCP server.
---

# GetTrace

Returns the content of one measurement in one of two views.

**Access:** read-only · **Mode:** focused · **Group:** P

## When to use

- Finding the slowest calls in a traced run.
- Comparing database time and buffer use per table.

## When not to use

- No trace id yet → `ListTraces`.
- Nothing measured yet → `StartTrace` or `RunReport(..., trace=True)`.

## Call

```
GetTrace(system, trace_id, view='hitlist')
```

- `trace_id`: the `ID` from `ListTraces`.
- `view`:
  - `hitlist` (default): time per call, sorted by net time descending, the 25
    most expensive rows. This is where you see what is slow.
  - `db`: database accesses per table: statement, count, buffered count,
    total and DB time.

## Example

```
GetTrace("DEV", "9F8E7D6C5B4A3F2E1D0C")
  Total net time: 7420 µs across 310 calls (25 most expensive rows)
     NET µs      %  GROSS µs  HITS  CALLED FROM                     OPERATION
       3800   51.2      3800     1  ZDEMO_REPORT                    DB: Open Cursor T001
        368    5.0      4185     1  ZCL_DEMO=======================CP Call M. ZCL_DEMO=>RUN
```

## Gotchas

- With default trace parameters, the program's own Open SQL is merged into the
  `<DB Access from Kernel>` row of `view='db'`. Use it to compare total DB time,
  not to pinpoint which SELECT is responsible.
- Net and gross time are different measures. Net is time spent in the call
  itself, gross includes everything it called.
- Rows dominated by `ICFSERVICE` / `HTTP_HEADER_REG` mean the trace measured
  the ADT call, not your code. Restart with a named `StartTrace`.

## Related

`ListTraces` (before), `DeleteTrace` (after), `GetSource`.
