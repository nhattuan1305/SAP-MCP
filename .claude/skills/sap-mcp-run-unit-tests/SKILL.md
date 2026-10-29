---
name: sap-mcp-run-unit-tests
description: Runs the ABAP Unit tests of a class or program and returns PASS or FAIL per test method with the failure message, plus a total. Use after changing code, when the user asks to run the tests, check that tests pass, or debug a failing test (set a breakpoint and start a listener first). Tool `RunUnitTests` of the SAP-MCP server.
---

# RunUnitTests

Runs ABAP Unit for one object and lists each test method's result.

**Access:** needs `allow_debug` · **Mode:** focused · **Group:** D

## When to use

- Verifying a change: `WriteSource` / `EditSource` → `Activate` →
  `RunUnitTests`.
- Debugging a failing test: `SetBreakpoint` → `DebuggerListen` →
  **`RunUnitTests`** → `DebuggerAttach` → inspect / step →
  `DebuggerDetach`.

## When not to use

- Static code checks → `RunATC` or `SyntaxCheck`.
- Running a console class → `RunClass`.

## Call

```
RunUnitTests(system, object_type, name)
```

- `object_type`: e.g. `CLAS`, `PROG`.
- `name`: e.g. `ZCL_DEMO`.

## Example

```
RunUnitTests("DEV", "CLAS", "ZCL_DEMO")
  PASS  TEST_TOTAL_OK
  FAIL  TEST_EMPTY_INPUT — Expected [0] but was [1]

  2 tests, 1 failed
```

## Gotchas

- Runs tests of every risk level and duration, without coverage.
- Only critical or fatal alerts count as a failure. A tolerable alert (for
  example a missing RISK LEVEL) does not fail a test.
- "No test methods in …" means the object has no test classes that SAP
  selected.
- Like `RunClass`, it runs in the background: a breakpoint hit returns at
  once (result via `DebuggerDetach`), a long run says "still running"
  (result via `DebuggerPoll`), and one run per system at a time.

## Related

`Activate` (before), `RunATC`, `DebuggerListen`, `DebuggerDetach`. Full
flow: `docs/debugging.md`.
