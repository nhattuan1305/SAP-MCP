---
name: sap-mcp-debugger-get-variables
description: Reads the values of named ABAP variables, structure fields, attributes and internal table rows at the point where debugged code is stopped. Use after DebuggerAttach when the user asks what a variable holds, why a condition is false, how many rows a table has, or what row 3 of a table contains. Variables must be named; there is no "list all". Tool `DebuggerGetVariables` of the SAP-MCP server.
---

# DebuggerGetVariables

Returns name, value and type for each variable you name, at the current
stop.

**Access:** needs `allow_debug` · **Mode:** focused · **Group:** D

## When to use

- Inspecting state after `DebuggerAttach` or a `DebuggerStep`.
- Checking an internal table: row count first, then a slice of rows.

## When not to use

- Changing a value → `DebuggerSetValue`.
- Data in the database, not in memory → `RunQuery`.

## Call

```
DebuggerGetVariables(system, names)
```

- `names`: list of variable names:
  - `LV_TOTAL`, `LS_ROW-BUKRS`, `ME->MV_X`, `LT_TAB[1]`
  - `LT_TAB`: row count / size of the table
  - `LT_TAB[1:20]`: rows 1 to 20 (at most 100 rows per range)
  - `LT_TAB[3]-BUKRS`: a single cell

## Example

```
DebuggerGetVariables("DEV", ["LV_TOTAL", "LT_T001", "LT_T001[1]-BUKRS"])
  LV_TOTAL                       12                       I
  LT_T001                        Standard Table[2]        TT_T001
  LT_T001[1]-BUKRS               1000                     BUKRS
```

## Gotchas

- There is no way to list every variable in scope (`@ROOT` returns nothing
  on NW 7.58). Read the source around the stop (`GetSource`) to get the
  names.
- Values are real data from memory, sensitive data included. Read only what
  the task needs.
- Needs an attached session (`DebuggerAttach` first).

## Related

`DebuggerAttach` (before), `DebuggerGetStack`, `DebuggerSetValue`,
`DebuggerStep`. Full flow: `docs/debugging.md`.
