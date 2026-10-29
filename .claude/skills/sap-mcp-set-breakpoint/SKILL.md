---
name: sap-mcp-set-breakpoint
description: Sets an external debugger breakpoint on SAP, either on a source line (found by line number or by statement text) or on every statement of a type, an exception or a message. Use when the user wants to debug ABAP, stop at a line, see why a SELECT returns nothing, find which line raises an exception or sends a message, or catch every AUTHORITY-CHECK or COMMIT WORK in a run. This is the first step of a debug session, before `DebuggerListen`. Tool `SetBreakpoint` of the SAP-MCP server.
---

# SetBreakpoint

Adds one breakpoint and returns its id. Breakpoints set earlier stay active.

**Access:** needs `allow_debug` · **Mode:** focused · **Group:** D

## When to use

- Start of every debug session: set the stop point, then `DebuggerListen`.
- "Which line raises CX_SY_ZERODIVIDE / sends message 00 001?" → stop by
  exception or message, no object needed.

## When not to use

- Watching a variable change → attach first, then `DebuggerSetWatchpoint`.

## Call

```
SetBreakpoint(system, object_type='', name='', line=0, statement='',
              occurrence=1, condition='', kind='line', exception='',
              msg_id='', msg_no='', msg_type='', include='', parent='')
```

- `kind`: `line` (default), `statement`, `exception`, `message`.
- `line` kind needs `object_type` + `name`, plus `line` or `statement`.
  `statement="SELECT"` lets the server find the line (comments ignored) and
  report it; `occurrence=2` takes the 2nd hit. Prefer it over guessing a
  line number.
- `condition`: stop only when true, e.g. `"lv_x > 3"`.
- `include`: class include for local classes / RAP handlers, e.g.
  `"implementations"` (CLAS only).
- `parent`: function group of a FUNC; empty = looked up automatically.
- `kind="statement"`: `statement="AUTHORITY-CHECK"`, `"COMMIT WORK"`,
  `"CALL FUNCTION"`, `"SELECT"`… stops at every statement of that type.
- `kind="exception"`: `exception="CX_SY_ZERODIVIDE"`.
- `kind="message"`: `msg_id`, `msg_no`, `msg_type`; empty `msg_no` = any
  number.

## Example

```
SetBreakpoint("DEV", "PROG", "ZDEMO_REPORT", statement="SELECT")
  line       /sap/bc/adt/programs/programs/zdemo_report/source/main
    id: <breakpoint id>
  matched 'SELECT' at line 42: SELECT bukrs FROM t001 INTO TABLE @lt_t001.
```

## Gotchas

- The line must be an executable statement. SAP rejects `DATA`, `TYPES`,
  `METHODS` lines.
- Breakpoints only fire for code started by `RunClass`, `RunReport` or
  `RunUnitTests` while a listener is waiting. A report started with F8 in
  SE38 is not caught.
- The server deletes the breakpoints it set when it shuts down.

## Related

`DebuggerListen` (next), `DeleteBreakpoint`, `RunReport`, `RunClass`.
Full flow: `docs/debugging.md`.
