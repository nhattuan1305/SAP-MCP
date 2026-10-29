---
name: sap-mcp-debugger-set-watchpoint
description: Sets a watchpoint in an attached debug session so the program stops when a variable changes value, optionally only when a condition is true. Use when the user asks "where does this variable get changed", "stop when LV_X goes above 10", or a value is wrong and the line that sets it is unknown. Prefer `SetBreakpoint` when the line is known. Tool `DebuggerSetWatchpoint` of the SAP-MCP server.
---

# DebuggerSetWatchpoint

Adds a watchpoint on a variable and lists all watchpoints of the session
with their current values.

**Access:** needs `allow_debug` · **Mode:** focused · **Group:** D

## When to use

- A variable ends up wrong and you do not know which line sets it.
- Stopping only once a value crosses a limit.

## When not to use

- The line is known → `SetBreakpoint` (with `condition` if needed).
- No session attached yet → it cannot be set before `DebuggerAttach`.

## Call

```
DebuggerSetWatchpoint(system, variable, condition='')
```

- `variable`: e.g. `LV_TOTAL`.
- `condition`: optional, e.g. `'LV_TOTAL > 10'`.

Order: `DebuggerAttach` → `DebuggerSetWatchpoint` →
`DebuggerStep("stepContinue")` → the program stops where the value changes.

## Example

```
DebuggerSetWatchpoint("DEV", "LV_TOTAL", "LV_TOTAL > 10")
  watchpoint <id>: LV_TOTAL (GET_DATA) when LV_TOTAL > 10  current = 3
DebuggerStep("DEV", "stepContinue")
```

## Gotchas

- Needs an attached session. You need a first stop (a breakpoint) to
  attach, then the watchpoint takes over.
- The watchpoint lives with the debug session. `DebuggerDetach` removes it;
  a new session needs it set again.

## Related

`DebuggerAttach` (before), `DebuggerStep` (next), `DebuggerGetVariables`,
`SetBreakpoint`. Full flow: `docs/debugging.md`.
