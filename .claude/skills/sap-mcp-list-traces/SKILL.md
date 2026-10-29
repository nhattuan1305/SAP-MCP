---
name: sap-mcp-list-traces
description: Lists the recorded ABAP runtime measurements (traces) on an SAP system with time, title and trace id. Use after `StartTrace` or `RunReport` with trace=True to find the new measurement, or when the user asks which traces exist or wants to clean them up. Prefer `GetTrace` once you have the trace id. Tool `ListTraces` of the SAP-MCP server.
---

# ListTraces

Returns the measurements already recorded, with the id that `GetTrace` and
`DeleteTrace` need.

**Access:** read-only · **Mode:** focused · **Group:** P

## When to use

- After the traced code ran, to pick up the trace id.
- Before cleaning up old measurements with `DeleteTrace`.

## When not to use

- Reading the timing itself → `GetTrace`.
- Checking whether an ST05 SQL trace is switched on → `GetSQLTraceState`.

## Call

```
ListTraces(system, max_rows=20)
```

- `max_rows`: how many traces to show, default 20.

## Example

```
ListTraces("DEV")
  TIME                 TITLE                       ID
  2026-10-28 10:20:11  ZDEMO_REPORT                9F8E7D6C5B4A3F2E1D0C
  1 traces
```

## Gotchas

- An empty list right after `StartTrace` is normal: nothing is recorded until
  the traced object actually runs.
- This lists measurements, not pending trace requests. Request ids come from
  `StartTrace` output.
- A trace whose hitlist is full of ADT/HTTP internals was not restricted to
  your object. See `StartTrace`.

## Related

`StartTrace`, `RunReport` (before), `GetTrace`, `DeleteTrace` (after).
