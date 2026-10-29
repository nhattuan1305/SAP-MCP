---
name: sap-mcp-get-type-hierarchy
description: Shows the inheritance tree of an ABAP class or interface, either downward (subclasses, or every class implementing an interface) or upward (superclasses and interfaces). Use when the user asks "who implements ZIF_DEMO", "find the implementations of this BAdI interface", "which classes inherit from ZCL_DEMO", "what is the superclass chain". Prefer `GetClassInfo` for only the direct superclass and `FindReferences` for where a class is used. Tool `GetTypeHierarchy` of the SAP-MCP server.
---

# GetTypeHierarchy

Returns an indented tree of related classes and interfaces, flagged
abstract/final, with the total count.

**Access:** read-only · **Mode:** focused · **Group:** none

## When to use

- Finding every implementation of an interface, including BAdI interfaces.
- Seeing what a redefinition affects: all subclasses.
- Walking up to the root of a class chain.

## When not to use

- Direct superclass and interfaces only → `GetClassInfo`.
- Where a class is called → `FindReferences`.
- Which BAdI implementation is registered or active → `FindExitRegistrations`.

## Call

```
GetTypeHierarchy(system, name, object_type='CLAS', direction='sub', max_results=50)
```

- `object_type`: `CLAS` or `INTF` only. For an interface pass `INTF`;
  the default `CLAS` fails on an interface name.
- `direction`: `sub` (subclasses / implementing classes) or `super`
  (superclasses + interfaces).
- `max_results`: lines shown; the header always gives the full count.

## Example

```
GetTypeHierarchy("DEV", "ZIF_DEMO", object_type="INTF")
  Type hierarchy of ZIF_DEMO (subclasses / implementing classes), 2 entries:
  CLAS     ZCL_DEMO — Demo implementation
  CLAS     ZCL_DEMO_ALT [final] — Alternative implementation
```

## Gotchas

- The tool reads the object's source first, so the object must have
  readable source.
- "Could not read the type hierarchy" means SAP returned no entries; check
  the name and `object_type`.

## Related

`GetClassInfo` (before), `GetSource` (after), `FindExitRegistrations`.
