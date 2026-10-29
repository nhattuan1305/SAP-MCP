---
name: sap-mcp-find-exit-registrations
description: Finds where a name is registered as a BTE, classic BAdI, enhancement or customer exit, in both directions (function module to event, event to function module, BAdI to class). Use when code runs but where-used shows no caller, or the user asks which BTE or BAdI calls something, what is attached to an event, or which project activates an exit. Prefer `FindReferences` for normal static callers. Tool `FindExitRegistrations` of the SAP-MCP server.
---

# FindExitRegistrations

Queries all registration tables in one call and shows the matching rows per
table.

**Access:** read-only · **Mode:** focused · **Group:** none

## When to use

- `FindReferences` finds no caller but the code clearly runs: it is probably
  called dynamically.
- "Which function module is registered for BTE 00001120?"
- "Which class implements this classic BAdI?"

## When not to use

- Static calls (`CALL FUNCTION 'X'`, method calls) → `FindReferences`.

## Call

```
FindExitRegistrations(system, name, max_rows=50)
```

- `name`: function module, class, BTE event or process, BAdI definition or
  implementation, enhancement. `*` is a wildcard (`Z_FI_*`).
- `max_rows`: rows per table, default 50.

Tables checked: `TBE31/32/34`, `TPS31/32/34` (BTE), `SXC_EXIT`, `SXC_CLASS`
(classic BAdI), `ENHOBJ` (enhancements), `MODSAP`, `MODACT` (customer exits).

## Example

```
FindExitRegistrations("DEV:200", "Z_DEMO_FM")
  Registrations of Z_DEMO_FM:
  ## TBE34 — BTE P/S, customer (FIBF)
  EVENT     ...  FUNCT
  00001120  ...  Z_DEMO_FM
  Not in: TBE32, TBE31, TPS34, ...
```

## Gotchas

- BTE and customizing tables are client-dependent. Empty result → call again
  with another client (`DEV:200`).
- A table that fails (missing on the system, no authorization) is reported on
  its own; the others still run.
- Columns shorter than the name are skipped, since the name cannot be there.
- BTE registered but not running → check the application is active in
  `TBE11`, then break in `OPEN_FI_PERFORM_<event>_E` (P/S) or `_P` (process).

## Related

`FindReferences` (before), `GetSource`, `RunQuery`.
