---
name: sap-mcp-debugger-set-value
description: Changes the value of an ABAP variable in code that is stopped in the debugger; the program continues with the new value. Use when the user wants to test a branch without changing the code ("what if LV_TOTAL were 99"), force a condition, or skip past bad data during a debug session. Tool `DebuggerSetValue` of the SAP-MCP server.
---

# DebuggerSetValue

Sets one variable at the current stop and returns the value SAP accepted.

**Access:** needs `allow_debug` · **Mode:** focused · **Group:** D

## When to use

- Forcing a branch: set the flag, then `DebuggerStep` and watch the path.
- Trying a value without editing and activating the code.

## When not to use

- Reading values → `DebuggerGetVariables`.
- A permanent fix → change the source (`EditSource`).

## Call

```
DebuggerSetValue(system, variable, value)
```

- `variable`: the variable name, e.g. `LV_TOTAL`. The name is sent in upper
  case.
- `value`: the new value as text, e.g. `'99'`.

## Example

```
DebuggerSetValue("DEV", "LV_TOTAL", "99")
  OK: LV_TOTAL = 99
```

## Gotchas

- Needs an attached session (`DebuggerAttach` first).
- The change only lives in this run. It affects the run's result that
  `DebuggerDetach` returns, so say so when you report that result.
- This changes program behaviour on the SAP system. A value that leads to a
  database update is a real update. Ask the user before forcing a path that
  writes data.

## Related

`DebuggerGetVariables`, `DebuggerStep`, `DebuggerDetach`. Full flow:
`docs/debugging.md`.
