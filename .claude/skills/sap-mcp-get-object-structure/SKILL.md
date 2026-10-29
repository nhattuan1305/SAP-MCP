---
name: sap-mcp-get-object-structure
description: Returns the outline of an ABAP class or interface, its methods and attributes grouped by visibility (public, protected, private). Use when the user asks "which methods does ZCL_DEMO have", "what is public in this interface", or before reading a large class to find the right method. Prefer `GetClassInfo` when you also need superclass, interfaces and includes, and `GetSource` for the code itself. Tool `GetObjectStructure` of the SAP-MCP server.
---

# GetObjectStructure

Lists the components of a class or interface by visibility, without the
source code.

**Access:** read-only · **Mode:** focused · **Group:** none

## When to use

- Getting the shape of a large class before reading code.
- Checking which methods are public before calling or redefining them.

## When not to use

- Superclass, implemented interfaces, includes, final/abstract →
  `GetClassInfo` (it includes the same component list).
- The code of a method → `GetSource` with `around="METHOD name"`.

## Call

```
GetObjectStructure(system, name)
```

- `name`: class or interface name. The tool tries a class first and falls
  back to an interface, so no type is needed.

## Example

```
GetObjectStructure("DEV", "ZCL_DEMO")
  public:
    - CONSTRUCTOR (CLAS/OM)
    - RUN (CLAS/OM)
  private:
    - MT_DATA (CLAS/OA)
```

## Gotchas

- `(no components)` can mean an empty class; check the name with
  `SearchObject` if that is unexpected.
- If neither a class nor an interface exists, the class lookup error is
  returned.
- It reads the active version. Saved but not yet activated changes do not
  show up until `Activate`.
- The type in brackets is SAP's ADT element type, not a plain word.

## Related

`GetClassInfo`, `GetSource` (after), `GetTypeHierarchy`.
