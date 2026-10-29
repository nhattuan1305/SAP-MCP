---
name: sap-mcp-delete-trace-request
description: Cancels a pending ABAP trace request created by `StartTrace`, so it does not measure a later run. Use when a trace request is no longer wanted, was created for the wrong object, or after the measurement has been read. Prefer `DeleteTrace` to remove a measurement that was already recorded. Tool `DeleteTraceRequest` of the SAP-MCP server.
---

# DeleteTraceRequest

Cancels one trace request. Measurements already recorded stay.

**Access:** needs `allow_debug` · **Mode:** focused · **Group:** P

## When to use

- You changed your mind after `StartTrace`.
- Cleanup after reading the measurement: a request stays on the system and
  would silently measure someone's later run.

## When not to use

- Removing a recorded measurement → `DeleteTrace`.

## Call

```
DeleteTraceRequest(system, request_id)
```

- `request_id`: an id printed by `StartTrace` (in "trace request created" or
  in the list of requests currently on the system).

## Example

```
DeleteTraceRequest("DEV", "A1B2C3D4E5F6")
  OK: cancelled trace request A1B2C3D4E5F6
```

## Gotchas

- SAP answers a malformed id with a bare 400. The tool turns that into
  "invalid trace request id" and points back to `StartTrace`.
- Used requests remain on the system too. `StartTrace` output lists every
  request currently there, so you can see what is left to clean up.

## Related

`StartTrace` (before), `ListTraces`, `DeleteTrace`.
