---
name: sap-mcp-run-report
description: Runs a classic ABAP report with selection-screen values or a variant and returns its ALV data or the text of its WRITE list; it is also the only way to debug a report. Use when the user wants to run a report, see what a report outputs for given selections, measure it with trace, or stop inside a report at a breakpoint (F8 in SE38 is not caught by the debugger). Prefer `RunQuery` for plain table data and `RunClass` for console classes. Tool `RunReport` of the SAP-MCP server.
---

# RunReport

Runs a report in its own session, captures the ALV table (or the first
lines of a classic list) and returns it.

**Access:** writes to SAP (helper objects in `$TMP`), needs `allow_write`
and `allow_debug` · **Mode:** focused · **Group:** D

## When to use

- Getting a report's output for given selections.
- Debugging a report: `SetBreakpoint` → `DebuggerListen` →
  **`RunReport`** → `DebuggerAttach` → inspect / step → `DebuggerDetach`.
- Measuring one run: `trace=True`, then `ListTraces` + `GetTrace`.

## When not to use

- The data is in a table you can query → `RunQuery` is cheaper.
- A class implementing `IF_OO_ADT_CLASSRUN` → `RunClass`.

## Call

```
RunReport(system, name, parameters=None, variant='', max_rows=100, trace=False)
```

- `parameters`: selection-screen names to values.
  `{"S_BUKRS": "1000"}` single value, `{"S_BUKRS": ["1000", "2000"]}` a
  from/to range, a value with `*` or `+` is a pattern
  (`{"S_MATNR": "AB*"}`). Unknown names are rejected.
- `variant`: a saved variant. Do not combine with `parameters`.
- `max_rows`: rows (or list lines) returned; default 100, capped at 5000.
  The reply says when it was truncated.
- `trace=True`: records a performance trace of exactly this run.

## Example

```
RunReport("DEV", "ZDEMO_REPORT", {"S_BUKRS": ["1000", "2000"]})
  Report ZDEMO_REPORT: 2 rows
  BUKRS	BUTXT
  1000	Demo Company DE
  2000	Demo Company FR
```

## Gotchas

- Each value is at most 45 characters and has no line breaks. Longer values
  are refused, because SAP would cut them silently and filter wrong.
- An error message (type E/A) comes back as an error. Status messages
  (type S, e.g. "no data found") are dropped by SAP in this session, so an
  empty result may hide one: check the selections with `RunQuery`.
- The server installs `ZCL_MCP_RUNNER` (once, updated when outdated) and
  rewrites the comment-only program `ZMCP_RUNNER_ARGS` before every run,
  both in `$TMP`. Each run carries a token; if another server or user
  overwrote the parameters meanwhile, you get an error instead of wrong
  data. These writes pass the normal write gate, so `$TMP` must be in
  `write_packages` (it is by default).
- When a breakpoint hits, the call returns `Stopped at breakpoint` at once.
  The report's data then comes from `DebuggerDetach`.
- A long run returns "still running in the background": collect it with
  `DebuggerPoll`.
- No SAP GUI is attached. A report that calls its own screen with a custom
  container or ALV grid control dumps (`CNTL_ERROR`). When a run dumps,
  the error names the short dump and its id for `GetDump`, and says when
  the cause is a GUI control. Run such reports in SAP GUI instead.

## Related

`DebuggerListen` (before, to debug), `DebuggerDetach`, `RunQuery`,
`ListTraces`, `GetTrace`. Full flow: `docs/debugging.md`.
