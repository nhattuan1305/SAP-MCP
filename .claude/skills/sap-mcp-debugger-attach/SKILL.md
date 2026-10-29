---
name: sap-mcp-debugger-attach
description: Attaches the debugger to ABAP code that has stopped at a breakpoint, so its stack and variables can be read and it can be stepped. Use when DebuggerPoll shows state caught, or when RunClass, RunReport or RunUnitTests answered "Stopped at breakpoint". Tool `DebuggerAttach` of the SAP-MCP server.
---

# DebuggerAttach

Takes control of the caught debuggee and returns the debug state with the
stop position.

**Access:** needs `allow_debug` · **Mode:** focused · **Group:** D

## When to use

- A run tool returned `Stopped at breakpoint: … line N` or `DebuggerPoll`
  shows `caught`. Attach before any `DebuggerGetStack`,
  `DebuggerGetVariables`, `DebuggerSetValue`, `DebuggerSetWatchpoint` or
  `DebuggerStep`; they all fail with "not attached" otherwise.

## When not to use

- Nothing caught yet → run the code first, then `DebuggerPoll`.
- You only want the run to finish → `DebuggerDetach` (works on a caught,
  not attached debuggee too).

## Call

```
DebuggerAttach(system)
```

## Example

```
DebuggerAttach("DEV")
  Debug state: attached
    PROG ZDEMO_REPORT stopped at line 42
    uri: /sap/bc/adt/programs/programs/zdemo_report/source/main#start=42
    debuggee: <debuggee id>
  → use DebuggerGetStack, DebuggerGetVariables, DebuggerStep
```

## Gotchas

- Errors if the listener is still waiting (poll until `caught`), if nothing
  was caught, or if SAP marks the debuggee as not attachable.
- A stopped program holds an SAP work process. Always end with
  `DebuggerDetach`, also when something goes wrong.
- One debug session per system: while attached, new runs and a new
  `DebuggerListen` are refused until `DebuggerDetach`.

## Related

`DebuggerPoll` (before), `DebuggerGetStack`, `DebuggerGetVariables`,
`DebuggerStep`, `DebuggerDetach` (end). Full flow: `docs/debugging.md`.
