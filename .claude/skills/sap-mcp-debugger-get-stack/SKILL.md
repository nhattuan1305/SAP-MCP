---
name: sap-mcp-debugger-get-stack
description: Returns the ABAP call stack at the point where the debugged code is stopped (program, line, event or method per frame). Use after DebuggerAttach or DebuggerStep when the user asks "where are we", "who called this", or "how did the code get here". Tool `DebuggerGetStack` of the SAP-MCP server.
---

# DebuggerGetStack

Lists the call stack of the attached debuggee, one frame per line.

**Access:** needs `allow_debug` · **Mode:** focused · **Group:** D

## When to use

- Right after `DebuggerAttach`, to see the stop position in context.
- After `DebuggerStep`, which only returns the current line.
- Finding the caller chain of a method stopped by an exception or message
  breakpoint.

## When not to use

- Static "who calls this" without running code → `FindReferences`.
- Variable values → `DebuggerGetVariables`.

## Call

```
DebuggerGetStack(system)
```

Needs an attached session (`DebuggerAttach` first).

## Example

```
DebuggerGetStack("DEV")
  1. ZDEMO_REPORT                     :42    FORM GET_DATA
  2. ZDEMO_REPORT                     :18    EVENT START-OF-SELECTION
```

## Gotchas

- Fails with "not attached" if `DebuggerAttach` was not called or the
  session was already released.
- Use the program and line from a frame with `GetSource` to read the code
  around the stop.

## Related

`DebuggerAttach` (before), `DebuggerGetVariables`, `DebuggerStep`,
`GetSource`. Full flow: `docs/debugging.md`.
