---
name: sap-mcp-search-object
description: Searches ABAP repository objects by name or wildcard (for example 'ZCL_DEMO*') and returns type, name, description and a uri for each hit; transactions also show the program they call. Use when the object type or exact name is unknown, when the user mentions an object or transaction code by name ("find ZDEMO*", "what program is behind transaction X"), or as the first step before reading code. Prefer `GetPackage` to list everything in one package and `GrepPackages` to search inside source code. Tool `SearchObject` of the SAP-MCP server.
---

# SearchObject

Quick search by object name. Each line gives type, name, description and a
uri in `[ ]` that other tools accept directly.

**Access:** read-only · **Mode:** focused · **Group:** none

## When to use

- The first step when you know a name but not the type or function group.
- Finding which program a transaction code starts.
- Getting a correct description for an object (`GetPackage` omits them).

## When not to use

- Everything in one package → `GetPackage`.
- Text inside the code → `GrepPackages` / `GrepObjects`.
- Where an object is used → `FindReferences`.

## Call

```
SearchObject(system, query, max_results=20)
```

- `query`: name or wildcard, `*` for any characters (`ZCL_DEMO*`,
  `*DEMO*`).
- `max_results`: hits returned; raise it for broad patterns.

## Example

```
SearchObject("DEV", "ZDEMO*")
  PROG/P     ZDEMO_REPORT — Demo report	[/sap/bc/adt/programs/programs/zdemo_report]
  TRAN/T     ZDEMO — Demo transaction → program ZDEMO_REPORT	[/sap/bc/adt/vit/wb/object_type/trant/object_name/zdemo]
```

## Gotchas

- Pass the uri straight to `GetSource(uri=...)` or `GrepObjects`; you do not
  need the object type or function group.
- The transaction → program link comes from table TSTC. If the user may not
  read it, the search still works but without the program.
- It matches object names. To find text inside code use `GrepPackages`.

## Related

`GetSource` (after), `GrepObjects` (after), `GetPackage`, `FindReferences`.
