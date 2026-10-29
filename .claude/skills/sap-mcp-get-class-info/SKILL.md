---
name: sap-mcp-get-class-info
description: Returns metadata of an ABAP class or interface (description, package, visibility, final/abstract, superclass, implemented interfaces, includes and the component list). Use when the user asks "what does ZCL_DEMO inherit from", "which interfaces does it implement", "which package is CL_SALV_TABLE in", or wants an overview before reading code. Prefer `GetObjectStructure` for only the method list and `GetTypeHierarchy` for the whole inheritance tree. Tool `GetClassInfo` of the SAP-MCP server.
---

# GetClassInfo

One-screen overview of a class or interface: header data plus its
components by visibility.

**Access:** read-only · **Mode:** focused · **Group:** none

## When to use

- First look at an unknown class: where it lives, what it extends.
- Checking whether a class is final before planning a subclass.

## When not to use

- Only methods and attributes → `GetObjectStructure`.
- Sub- or superclasses across several levels → `GetTypeHierarchy`.
- The code → `GetSource`.

## Call

```
GetClassInfo(system, class_name)
```

- `class_name`: class or interface. A class is tried first, then an
  interface, so no type is needed. Interfaces are shown with `(interface)`.

## Example

```
GetClassInfo("DEV", "ZCL_DEMO")
  ZCL_DEMO — Demo report logic
    package: ZDEMO
    visibility: public, final
    inherits from: ZCL_DEMO_BASE
    interfaces: ZIF_DEMO
    includes: definitions, implementations, testclasses
    components:
      public:
        - RUN (CLAS/OM)
```

## Gotchas

- Only the direct superclass is shown. For the full chain use
  `GetTypeHierarchy(..., direction="super")`.
- If neither a class nor an interface exists, the class lookup error is
  returned.

## Related

`GetObjectStructure`, `GetTypeHierarchy`, `GetSource` (after).
