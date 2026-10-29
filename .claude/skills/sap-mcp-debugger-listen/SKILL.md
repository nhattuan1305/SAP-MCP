---
name: sap-mcp-debugger-listen
description: Starts a background listener that waits for ABAP code to stop at a breakpoint, and returns immediately. Use right after SetBreakpoint and before running the code with RunClass, RunReport or RunUnitTests, whenever the user wants to debug, step through or inspect variables. Without a waiting listener, breakpoints do not fire. Tool `DebuggerListen` of the SAP-MCP server.
---

# DebuggerListen

Starts waiting for a debuggee in the background and returns at once, so you
can run the code in the next call.

**Access:** needs `allow_debug` · **Mode:** focused · **Group:** D

## When to use

- Step 2 of every debug session:
  `SetBreakpoint` → **`DebuggerListen`** → `RunClass` / `RunReport` /
  `RunUnitTests` → `DebuggerAttach` → inspect / step → `DebuggerDetach`.

## When not to use

- Checking whether something was caught → `DebuggerPoll`.
- A listener is already running → `DebuggerPoll` or `DebuggerStopListener`;
  a second `DebuggerListen` is an error.

## Call

```
DebuggerListen(system, seconds=0)
```

- `seconds`: how long to wait. `0` = the system's `debug_listen_seconds`
  (default 300).

## Example

```
DebuggerListen("DEV")
  OK: waiting for a debuggee on system DEV (up to 300s).
  → run code with RunClass, then call DebuggerPoll
```

## Gotchas

- Returning at once is intentional. A blocking listen would leave you
  unable to run the code it waits for.
- The call only returns once SAP has the listener registered, so it is safe
  to run the code right after it.
- While a listener is waiting or a debuggee is held, the run tools use the
  longer `debug_timeout` (default 1800 s) instead of the normal HTTP
  timeout, so a stop at a breakpoint is not cut off.
- Fails if the system is still attached to a debuggee: `DebuggerDetach`
  first.
- If the wait ends with nothing caught, `DebuggerPoll` shows `timeout`:
  check that the breakpoint is on an executable line.

## Related

`SetBreakpoint` (before), `RunReport` / `RunClass` / `RunUnitTests` (next),
`DebuggerPoll`. Full flow: `docs/debugging.md`.
