---
name: sap-mcp-debugger-poll
description: Shows the debug session state of a system (idle, listening, caught, attached, timeout, error), where the code is stopped, and the result of a background run that has finished. Use after running code under a listener to see if a breakpoint was hit, when a run tool said it is still running in the background, or after DebuggerDetach when the result was not ready yet. Tool `DebuggerPoll` of the SAP-MCP server.
---

# DebuggerPoll

Reports the current debug state and the next step to take. Also hands back
the output of a finished background run that nobody has collected yet.

**Access:** needs `allow_debug` · **Mode:** focused · **Group:** D

## When to use

- After `DebuggerListen` + a run tool, to see whether the code stopped.
- A run tool answered "still running in the background" → poll until the
  result appears.
- `DebuggerDetach` said "code is still finishing" → poll for the result.

## When not to use

- Reading the call stack of an attached session → `DebuggerGetStack`.

## Call

```
DebuggerPoll(system)
```

## Example

```
DebuggerPoll("DEV")
  Debug state: caught
    PROG ZDEMO_REPORT stopped at line 42
    uri: /sap/bc/adt/programs/programs/zdemo_report/source/main#start=42
    debuggee: <debuggee id>
  → call DebuggerAttach to start inspecting the stack and variables
```

## States

- `idle`: nothing running. `DebuggerListen`, then run code.
- `listening`: waiting. Run the code, then poll again.
- `caught`: code stopped at a breakpoint. `DebuggerAttach` next.
- `attached`: inspect with `DebuggerGetStack` / `DebuggerGetVariables` /
  `DebuggerStep`.
- `timeout`: the wait ended and nothing stopped. Check the breakpoint is on
  an executable line, then listen again.
- `error`: the session failed. `DebuggerDetach` to clean up, then retry.

## Gotchas

- A run's result is handed out once. If `Run output:` appears here, it will
  not appear again anywhere else.

## Related

`DebuggerListen`, `DebuggerAttach` (next when caught), `DebuggerDetach`.
Full flow: `docs/debugging.md`.
