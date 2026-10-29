---
name: sap-mcp-get-transport
description: Shows one transport request with its header and the objects recorded in it, expert mode only. Use when the user asks what is inside a transport request, before releasing it, or to check that a change was recorded. Prefer `ListTransports` to find open request numbers and `GetObjectInfo` to see which request holds a given object. Tool `GetTransport` of the SAP-MCP server.
---

# GetTransport

Returns number, type/status, description, owner, target and the object list
of one request.

**Access:** read-only · **Mode:** expert only · **Group:** C

## When to use

- Reviewing the content of a request before the user releases it.
- Checking that a write was recorded in the expected request.

## When not to use

- Finding open request numbers → `ListTransports` (focused mode).
- "Which request is object X in" → `GetObjectInfo` (focused mode), which
  covers most transport questions without expert mode.

## Call

```
GetTransport(system, number)
```

- `number`: the request number, e.g. `DEVK900123`.

## Example

```
GetTransport("DEV", "DEVK900123")
  DEVK900123 [K/D] Demo enhancement
    owner: DEVUSER
    objects (2):
      CLAS   ZCL_DEMO — Demo class
      PROG   ZDEMO_REPORT
```

## Gotchas

- `(no objects yet)` is normal for a freshly created request.
- Requests are per client; use the same client suffix as the work.
- On a system without the CTS service the tool returns an error.

## Related

`ListTransports` (before), `ReleaseTransport`, `GetObjectInfo`.
