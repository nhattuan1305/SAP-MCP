---
name: sap-mcp-debugger-detach
description: Releases code stopped in the debugger so it runs to the end, clears the debug session, and returns the result of the run that stopped. Use to finish every debug session, when the user says "continue", "let it finish" or "stop debugging", when a run tool reports the system is stopped at a debuggee, or to clean up after a debug error. This is the only way to get the output of a RunReport or RunClass that stopped at a breakpoint. Tool `DebuggerDetach` of the SAP-MCP server.
---

# DebuggerDetach

Releases the debuggee (caught or attached), stops the listener and waits up
to 10 s for the run's output.

**Access:** needs `allow_debug` · **Mode:** focused · **Group:** D

## When to use

- Last step of every debug session. A stopped program keeps an SAP work
  process busy until it is released.
- `RunReport` / `RunClass` / `RunUnitTests` returned `Stopped at
  breakpoint`: their data comes back here, not from the run call.
- A run tool says the system is stopped at a debuggee, or `DebuggerPoll`
  shows `error`.

## When not to use

- Moving to the next stop while staying in the debugger →
  `DebuggerStep("stepContinue")`.
- Only stopping a waiting listener → `DebuggerStopListener`.

## Call

```
DebuggerDetach(system)
```

## Example

```
DebuggerDetach("DEV")
  OK: released the debuggee on system DEV

  Run output:
  Report ZDEMO_REPORT: 2 rows
  BUKRS	BUTXT
  1000	Demo Company DE
```

## Gotchas

- If the code needs more than 10 s to finish, the reply says it is still
  finishing. Call `DebuggerPoll` to collect the result.
- Safe to call when nothing is attached: it says there was nothing to
  detach.
- Watchpoints die with the session. Breakpoints stay; remove them with
  `DeleteBreakpoint`.

## Related

`DebuggerAttach`, `DebuggerPoll` (late results), `DeleteBreakpoint`.
Full flow: `docs/debugging.md`.
