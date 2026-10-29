---
name: sap-mcp-delete-trace
description: Deletes one recorded ABAP runtime measurement (trace) from an SAP system. Use when the user wants to clean up old or useless traces, or after reading a measurement that is no longer needed. Prefer `DeleteTraceRequest` to cancel a pending trace request that has not measured anything yet. Tool `DeleteTrace` of the SAP-MCP server.
---

# DeleteTrace

Removes one measurement listed by `ListTraces`.

**Access:** needs `allow_debug` (deletes data on SAP; confirm with the user
first) · **Mode:** focused · **Group:** P

## When to use

- Cleaning up after a performance analysis: accumulated traces take space on
  the system.
- Removing a trace that measured the wrong thing (ADT internals instead of your
  code).

## When not to use

- Cancelling a request that is still waiting for a run → `DeleteTraceRequest`.
  Deleting a measurement does not stop the request from recording again.

## Call

```
DeleteTrace(system, trace_id)
```

- `trace_id`: the `ID` from `ListTraces` (the full trace URI also works).

## Example

```
DeleteTrace("DEV", "9F8E7D6C5B4A3F2E1D0C")
  OK: deleted measurement 9F8E7D6C5B4A3F2E1D0C
```

## Gotchas

- Gated by `allow_debug`, not by `allow_write` / `allow_delete`. Without the
  switch the tool returns an error and deletes nothing.
- The deletion cannot be undone. Read the trace with `GetTrace` first if there
  is any doubt.

## Related

`ListTraces`, `GetTrace` (before), `DeleteTraceRequest`.
