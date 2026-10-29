---
name: sap-mcp-get-class-include
description: Reads one include of a global ABAP class (definitions, implementations, macros or testclasses), a thin wrapper around `GetSource` available only in expert mode. Use when the server runs in expert mode and the user asks for the local classes, local types, macros or unit tests of a class such as ZCL_DEMO. Prefer `GetSource` with object_type CLAS and include, which is always available and can return a line window. Tool `GetClassInclude` of the SAP-MCP server.
---

# GetClassInclude

Returns the source of one class include: local type definitions, local
class implementations, macros or ABAP Unit test classes.

**Access:** read-only · **Mode:** expert only · **Group:** none

## When to use

- Expert mode, reading the unit tests or local helper classes of a class.

## When not to use

- Any normal case → `GetSource("DEV", "CLAS", name, include="testclasses")`.
  Same result, always available, supports a line window.
- The main class source → `GetSource` / `GetClass`.

## Call

```
GetClassInclude(system, class_name, include)
```

- `include`: `definitions`, `implementations`, `macros`, `testclasses`
  (`main` is also accepted and returns the main source). Anything else is
  rejected with the list of valid values.

## Example

```
GetClassInclude("DEV", "ZCL_DEMO", "testclasses")
  CLASS ltc_demo DEFINITION FOR TESTING RISK LEVEL HARMLESS DURATION SHORT.
  ...
```

## Gotchas

- An include the class never used may return an error or only SAP's
  generated template comment.

## Related

`GetSource`, `GetClass`, `RunUnitTests`.
