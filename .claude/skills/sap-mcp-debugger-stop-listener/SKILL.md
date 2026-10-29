---
name: sap-mcp-debugger-stop-listener
description: Stops the background debug listener of a system without releasing a debuggee that is already attached. Use when a listener was started by mistake, the user gave up on the debug run, or DebuggerListen fails because a listener is already running. Prefer `DebuggerDetach` to end a whole debug session and get the run result. Tool `DebuggerStopListener` of the SAP-MCP server.
---

# DebuggerStopListener

Stops the listener started by `DebuggerListen`. An attached debuggee stays
attached.

**Access:** needs `allow_debug` · **Mode:** focused · **Group:** D

## When to use

- A listener is waiting but you no longer want to catch anything.
- `DebuggerListen` says a listener is already running and you want a fresh
  one.

## When not to use

- Ending a debug session where code is stopped or attached →
  `DebuggerDetach`. It releases the debuggee, stops the listener and
  returns the run output.

## Call

```
DebuggerStopListener(system)
```

## Example

```
DebuggerStopListener("DEV")
  OK: stopped the listener on system DEV
```

## Gotchas

- The listener waits in rounds of up to 30 s; the stop takes effect when
  the current round ends, so the call can take that long.
- While the listener runs, the run tools use the long `debug_timeout`.
  Stopping it brings back the normal timeout for later runs (unless a
  debuggee is still held).

## Related

`DebuggerListen`, `DebuggerPoll`, `DebuggerDetach`. Full flow:
`docs/debugging.md`.
