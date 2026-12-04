---
name: sap-mcp-get-badi
description: Reads a new-style BAdI of the enhancement framework by name - a BAdI implementation (ENHO with BAdI definition, implementing class, active flag, filter values), a BAdI enhancement spot (ENHS with its BAdI definitions, interface, single or multiple use, filters) or one BAdI definition - and lists the implementations of the spot or BAdI with their active state. Use when the user asks which implementations of a BAdI exist or are active, which class implements it, what interface or filters a BAdI has, or before creating an implementation with `WriteBadiImplementation`. Prefer `FindExitRegistrations` for classic BAdIs (SE18/SE19), BTEs and customer exits, and `GetSource` with object_type ENHO for source-code enhancements. Tool `GetBadi` of the SAP-MCP server.
---

# GetBadi

Reads what SE18/SE19 show for a new-style BAdI: the spot, its BAdI
definitions and every implementation with its state.

**Access:** read-only · **Mode:** focused · **Group:** none

## When to use

- "Which implementations of BAdI X are active?" → `GetBadi(system, "X")`.
- "What does enhancement implementation Y do?" → class, filter values,
  active flag; then `GetSource` on the class.
- Before `WriteBadiImplementation`: learn the interface and the filter
  names the BAdI expects.

## When not to use

- Classic BAdI (SE18 classic, `CL_EXITHANDLER`), BTE or customer exit →
  `FindExitRegistrations`.
- Source-code plug-in enhancements (ENHO of tool type `HOOK_IMPL`) →
  `GetSource(object_type="ENHO")`.
- Every class implementing the BAdI interface, active or not →
  `GetTypeHierarchy` on the interface.

## Call

```
GetBadi(system, name)
```

- `name`: an enhancement implementation, an enhancement spot or a BAdI
  definition. The tool tries them in that order.

## Example

```
GetBadi("DEV", "ZDEMO_BADI")
  BAdI definition in spot ZDEMO_SPOT — Demo spot (package ZDEMO)

    BAdI ZDEMO_BADI [multiple use]  Precheck
      interface: ZIF_DEMO_BADI
      filters: ACTION

  Implementations (1):
    active    ZDEMO_BADI   ZDEMO_ENHO   (enhancement ZDEMO_ENHO)
```

## Gotchas

- The implementation list comes from table `BADIIMPL_ENH` (at most 100
  rows, total shown). "active" there is the implementation's own switch,
  not whether the ENHO object is activated.
- A name that is none of the three answers with an error that names the
  right tool for classic BAdIs and source-code enhancements.

## Related

`WriteBadiImplementation`, `FindExitRegistrations`, `GetTypeHierarchy`,
`GetSource`, `GetApiReleaseState` (is the BAdI released for ABAP Cloud).
