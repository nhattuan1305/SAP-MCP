---
name: sap-mcp-run-class
description: Runs an ABAP class that implements IF_OO_ADT_CLASSRUN (Eclipse F9) and returns its console output, or stops at a breakpoint when a debug listener is waiting. Use to execute a console class, try out ABAP logic, or start code under the debugger. Prefer `RunReport` for a classic report with a selection screen and `RunUnitTests` for ABAP Unit. Tool `RunClass` of the SAP-MCP server.
---

# RunClass

Runs `IF_OO_ADT_CLASSRUN~MAIN` of a class and returns what it wrote to
`out`.

**Access:** needs `allow_debug` (it runs arbitrary ABAP) · **Mode:**
focused · **Group:** D

## When to use

- Executing a console class (`ZCL_DEMO` implementing
  `IF_OO_ADT_CLASSRUN`).
- Step 3 of a debug session:
  `SetBreakpoint` → `DebuggerListen` → **`RunClass`** → `DebuggerAttach` →
  inspect / step → `DebuggerDetach`.

## When not to use

- A report with a selection screen → `RunReport`. ADT REST has no endpoint
  to run classic reports.
- Unit tests → `RunUnitTests`.

## Call

```
RunClass(system, name)
```

- `name`: class name, e.g. `ZCL_DEMO`.

## Example

```
RunClass("DEV", "ZCL_DEMO")
  Hello from ZCL_DEMO
  3 rows processed
```

Stopped at a breakpoint:

```
  Stopped at breakpoint: ZCL_DEMO======CP line 12.
  RunClass is still running in the background and will only finish after you release it.
  → DebuggerAttach to inspect the stack/variables, then DebuggerDetach to continue and get the result
```

## Gotchas

- When a breakpoint hits, the call returns at once. The output then comes
  from `DebuggerDetach` (or `DebuggerPoll` if it finishes late).
- A run that outlasts the wait limit returns "still running in the
  background". Collect the result with `DebuggerPoll`.
- One run per system at a time. Another unfinished run, or a debuggee still
  held, makes the call fail: `DebuggerPoll` / `DebuggerDetach` first.
- The class runs for real with the configured SAP user: any database
  changes it makes are real.

## Related

`DebuggerListen` (before, to debug), `DebuggerAttach`, `DebuggerDetach`,
`RunReport`, `RunUnitTests`. Full flow: `docs/debugging.md`.
