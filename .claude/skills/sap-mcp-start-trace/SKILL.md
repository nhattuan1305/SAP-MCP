---
name: sap-mcp-start-trace
description: Creates an ABAP runtime trace request (SAT/ATRA) restricted to one report, transaction, function module or other object, so its next run is measured. Use when the user asks why something is slow, wants a performance measurement or wants to see which calls or tables cost the most time. Prefer `RunReport` with trace=True to measure one report run in a single step. Tool `StartTrace` of the SAP-MCP server.
---

# StartTrace

Places a measurement request on the system. The next matching run is recorded
and later shows up in `ListTraces`.

**Access:** needs `allow_debug` · **Mode:** focused · **Group:** P

## When to use

- Measuring a report, transaction or function module that is run separately
  (by the user, a job, `RunClass`).

## When not to use

- Measuring one run of a report you start yourself → `RunReport(...,
  trace=True)` restricts the request to exactly that run.
- Looking for a forgotten ST05 trace → `GetSQLTraceState`.

## Call

```
StartTrace(system, object_name, object_type='any', process_type='')
```

- `object_name`: required. See Gotchas for why.
- `object_type`: `any` | `report` | `transaction` | `functionmodule` | `url`
  | `sharedobjectsarea` | `sqlservice`.
- `process_type`: empty, or `any` | `dialog` | `batch` | `rfc` | `http` |
  `smtp` | `sharedobjectsarea` | `sqlservice`.

## Example

```
StartTrace("DEV", "ZDEMO_REPORT", "report")
  OK: trace request created (A1B2C3D4E5F6).
  → run RunClass or RunReport, then call ListTraces
     (1 request(s) currently on the system: A1B2C3D4E5F6. ...)
```

Sequence: `StartTrace` → run the code → `ListTraces` → `GetTrace`.

## Gotchas

- An unrestricted request captures the very ADT call that created it. You get
  a convincing table of ADT internals (`ICFSERVICE`, `HTTP_HEADER_REG`), not
  your code. With a name, the measurement lands on the next real run.
- SAP answers 200 even when it creates nothing, so the tool re-reads the
  request list and reports an error if no new request appeared.
- A request stays on the system and will measure a later run. Remove it with
  `DeleteTraceRequest` once you have the measurement or change your mind.

## Related

`ListTraces`, `GetTrace` (after), `DeleteTraceRequest`, `DeleteTrace`
(cleanup), `RunReport`.
