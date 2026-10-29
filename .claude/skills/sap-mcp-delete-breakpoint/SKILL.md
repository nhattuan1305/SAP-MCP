---
name: sap-mcp-delete-breakpoint
description: Deletes a debugger breakpoint by the id that SetBreakpoint returned, or every breakpoint this server has set with "*". Use when a debug session is finished, a breakpoint fires too often (inside a loop), the wrong line was chosen, or the user says "remove the breakpoints" or "clean up debugging". Tool `DeleteBreakpoint` of the SAP-MCP server.
---

# DeleteBreakpoint

Removes one breakpoint, or all breakpoints this server set on the system.

**Access:** needs `allow_debug` · **Mode:** focused · **Group:** D

## When to use

- Cleaning up after debugging, so later runs go straight through.
- Replacing a breakpoint on the wrong line: delete it, then `SetBreakpoint`
  again.

## When not to use

- Letting a stopped program finish → `DebuggerDetach`. Deleting does not
  release a session that is already stopped.

## Call

```
DeleteBreakpoint(system, breakpoint_id)
```

- `breakpoint_id`: the `id:` value printed by `SetBreakpoint`, or `"*"` for
  all breakpoints this server has set on that system.

## Example

```
DeleteBreakpoint("DEV", "*")
  OK: deleted 2 breakpoints
```

## Gotchas

- Only ids set by this server are accepted. An unknown id returns an error
  that lists the ids the server knows.
- A session already attached still stops at the old breakpoints until
  `DebuggerDetach`.
- Breakpoints left behind are deleted when the server shuts down, but delete
  them yourself when done: a forgotten breakpoint stops the next run that
  hits it.

## Related

`SetBreakpoint` (before), `DebuggerDetach`. Full flow: `docs/debugging.md`.
