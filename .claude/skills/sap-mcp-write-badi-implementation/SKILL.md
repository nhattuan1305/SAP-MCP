---
name: sap-mcp-write-badi-implementation
description: Creates or updates one implementation of a new-style BAdI (enhancement framework, SE19) - the enhancement implementation (ENHO), the BAdI implementation inside it with filter values and active switch, and the implementing class with empty methods of the BAdI interface when it does not exist - then activates it. Use when the user wants to implement a BAdI, set or change its filter values, change the implementing class, or switch an implementation on or off. Read the BAdI with `GetBadi` first, then fill the methods with `EditSource` or `WriteSource`. Prefer SE19 in SAP GUI for classic BAdIs, which this tool does not support. Tool `WriteBadiImplementation` of the SAP-MCP server.
---

# WriteBadiImplementation

Upserts one BAdI implementation and its class skeleton, the clean-core way
to change standard behaviour without modifying SAP code.

**Access:** writes to SAP (needs `allow_write`, package in
`write_packages`; ask the user first) · **Mode:** focused · **Group:** none

## When to use

- Implement a BAdI: `GetBadi` → `WriteBadiImplementation` → `EditSource`
  on the generated class → `RunUnitTests` or a functional test.
- Change filter values, the implementing class or the active switch of an
  existing implementation.

## When not to use

- Classic BAdIs (SE18 classic) and customer exits: not supported.
- Only the method code changes → `EditSource` on the class.

## Call

```
WriteBadiImplementation(system, enhancement, badi, implementation='',
                        class_name='', package=None, transport=None,
                        description='', active=True, filters=None)
```

- `enhancement`: the ENHO name. Created in `package` if it does not exist;
  an existing one keeps its package.
- `badi`: the BAdI definition (not the spot).
- `implementation`: BAdI implementation name inside the ENHO; default =
  `enhancement`. Another existing implementation in the same ENHO is kept.
- `class_name`: default `ZCL_<implementation>`. Created with one empty
  method per interface method if missing; an existing class is used as is.
- `filters`: `{"FILTER_NAME": "value"}`, combined with AND. Only filter
  names the BAdI defines are accepted.
- `active=False`: the implementation is saved and the ENHO activated, but
  the BAdI does not call it.

## Example

```
WriteBadiImplementation("DEV", "ZDEMO_ENHO", "ZDEMO_BADI", package="ZDEMO",
                        transport="DEVK900123", filters={"ACTION": "Z01"})
  OK: created class ZCL_ZDEMO_ENHO implementing ZIF_DEMO_BADI (2 empty methods);
  created enhancement implementation ZDEMO_ENHO; activated ZDEMO_ENHO: BAdI
  implementation ZDEMO_ENHO of ZDEMO_BADI, class ZCL_ZDEMO_ENHO, switched on
```

## Gotchas

- An active implementation with empty methods runs at once. For a
  multiple-use BAdI that is usually harmless; for a single-use BAdI it
  replaces the fallback. Write with `active=False`, fill the code, then
  write again with `active=True`.
- Filter values are single values with `=`. Ranges and OR combinations
  must be set in SE19.
- The filter's dictionary check is copied from the BAdI definition, as
  SAP requires for activation.
- `enhancement` must be a BAdI implementation (tool type `BADI_IMPL`);
  a source-code enhancement of the same name is refused.

## Related

`GetBadi`, `EditSource`, `WriteSource`, `ListTransports`,
`DeleteObject` (object type `ENHO`).
