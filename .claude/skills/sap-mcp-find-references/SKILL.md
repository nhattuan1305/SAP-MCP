---
name: sap-mcp-find-references
description: Returns the where-used list of an ABAP object (class, interface, program, function module, table, data element and others) with the code line at each usage. Use when the user asks who calls or uses something, what breaks if it changes, or whether an object is still needed. Prefer `FindExitRegistrations` when nothing calls the object but it still runs (BTE, BAdI, customer exit). Tool `FindReferences` of the SAP-MCP server.
---

# FindReferences

Lists the places that use an object, grouped by the containing object, with
the code line at each usage.

**Access:** read-only · **Mode:** focused · **Group:** none

## When to use

- Impact analysis before changing or deleting an object.
- "Who calls `Z_DEMO_FM`?", "where is `ZDEMO_TABLE` read?".

## When not to use

- Dynamic calls (BTE, BAdI, customer exit, `CALL FUNCTION lv_name`) are not
  found → `FindExitRegistrations`.
- What a symbol is → `FindDefinition`.

## Call

```
FindReferences(system, object_type, name, max_results=100, snippets=True)
```

- `object_type`: `CLAS`, `INTF`, `PROG`, `FUNC`, `TABL`, `DTEL`… For `FUNC`
  the function group is looked up automatically.
- `max_results`: usages shown, default 100. When more exist the output lists
  the busiest callers.
- `snippets`: `True` prints the code line at each usage (one extra SAP call for
  all of them). Usually enough to skip `GetSource` per caller.

## Example

```
FindReferences("DEV", "CLAS", "ZCL_DEMO")
  Where-used list for ZCL_DEMO
    PROG/P     ZDEMO_REPORT [DEVUSER]
        → ZDEMO_REPORT
            42: DATA(lo_demo) = NEW zcl_demo( ).
  1 actual usages; SAP reported 9 results across 9 nodes
```

## Gotchas

- SAP returns a tree: grouping nodes (package, function group) and the
  object's own components (`gradeComponent`) besides real usages
  (`gradeDirect`). Only real usages are counted, so SAP's total is usually
  higher than the "actual usages" count.
- "Not used anywhere" covers static calls only. Check `FindExitRegistrations`
  before calling an object dead.
- If the snippet call fails, the list is still returned without code lines.

## Related

`FindExitRegistrations`, `GetSource` (after), `FindDefinition`.
