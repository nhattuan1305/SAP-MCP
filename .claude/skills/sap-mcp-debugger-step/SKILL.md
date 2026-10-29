---
name: sap-mcp-debugger-step
description: Moves debugged ABAP code forward one step (step into, step over, step return, continue to the next stop, run to a line, jump to a line) and returns the new stop position. Use after DebuggerAttach when the user wants to step through code, follow a call, leave a method, or continue to the next breakpoint or watchpoint. Tool `DebuggerStep` of the SAP-MCP server.
---

# DebuggerStep

Takes one step and returns the frame where execution stopped. If the
program finishes, returns the run's output instead.

**Access:** needs `allow_debug` · **Mode:** focused · **Group:** D

## When to use

- Walking through code after `DebuggerAttach`, reading variables between
  steps.
- `stepContinue` to go to the next breakpoint or watchpoint hit.

## When not to use

- Letting the program finish without further stops → `DebuggerDetach`.
  `stepContinue` only goes to the next stop, which inside a loop can be
  many calls.

## Call

```
DebuggerStep(system, step_type='stepOver', target_uri='')
```

- `step_type`: `stepInto`, `stepOver` (default), `stepReturn`,
  `stepContinue`, `stepRunToLine`, `stepJumpToLine`.
- `target_uri`: required for `stepRunToLine` and `stepJumpToLine`; empty
  for the others.

## Example

```
DebuggerStep("DEV", "stepOver")
  1. ZDEMO_REPORT                     :43    FORM GET_DATA
```

When the last stop is passed:

```
  The program has finished; there are no more stops.
  Run output:
  Report ZDEMO_REPORT: 2 rows ...
```

## Gotchas

- Needs an attached session (`DebuggerAttach` first).
- Returns only the top frame. Call `DebuggerGetStack` for the full stack.
- When the program ends on a step, the tool releases the session itself;
  no `DebuggerDetach` needed for that run.

## Related

`DebuggerAttach` (before), `DebuggerGetVariables`, `DebuggerGetStack`,
`DebuggerSetWatchpoint`, `DebuggerDetach`. Full flow: `docs/debugging.md`.
