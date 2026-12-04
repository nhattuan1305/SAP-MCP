---
name: sap-mcp-get-source
description: Reads the ABAP source of an SAP object (program, class, interface, include, function module, CDS, behaviour definition, table, enhancement hook), whole or as a line window. Use when the user asks to show, read, explain or review code ("show me ZDEMO_REPORT", "what does method X do", "read the SELECT in…"), or to read an old version from `GetObjectInfo`. Prefer `SearchObject` first when the type is unknown and pass its uri. Tool `GetSource` of the SAP-MCP server.
---

# GetSource

Returns the source text of one object, or only a window of it with a header
line that marks it as an excerpt.

**Access:** read-only · **Mode:** focused · **Group:** none

## When to use

- Reading or explaining code, before editing it, or before setting a breakpoint.
- Reading an old version: `GetObjectInfo` lists version uris.

## When not to use

- Name or type unknown → `SearchObject`, then `GetSource(uri=...)`.
- Only the method list of a class → `GetObjectStructure`.
- Searching text across many objects → `GrepObjects` / `GrepPackages`.

## Call

```
GetSource(system, object_type='', name='', parent=None, include=None,
          around='', from_line=0, to_line=0, context=40, uri='')
```

- `uri`: the uri in `[ ]` from `SearchObject` / `GetPackage` / version list.
  Replaces `object_type` + `name`.
- `object_type`: PROG, CLAS, INTF, INCL, FUNC, FUGR, DDLS, DDLX, BDEF, SRVD,
  DCLS, TABL, STRU, ENHO. FUGR reads the group's main program
  (`SAPL<group>`, a list of `INCLUDE` lines). A function group include
  (`LZDEMOTOP`, `LZDEMOF01`) is read as INCL; the server finds its group from
  the name.
- `parent`: function group for FUNC. Leave empty and the server looks it up
  in TFDIR.
- `include`: CLAS only. `definitions`, `implementations`, `macros`,
  `testclasses` (local classes live there, not in the main source).
- `around`: window of ±`context` lines around the first match outside comments
  (case-insensitive). `from_line` / `to_line`: exact range.

## Example

```
GetSource("DEV", "PROG", "ZDEMO_REPORT", around="SELECT", context=5)
  * [sap-mcp] lines 37–47 / 212. THIS IS AN EXCERPT, not the whole object. ...
  SELECT bukrs, butxt FROM t001 ...
```

## Gotchas

- Only the full source may go to `WriteSource` / `UpdateSource`. Writing a
  window back deletes the rest of the object.
- VIEW has no readable source and returns an error. Use `GetFunctionGroup`
  for a group's modules.
- ENHO reads source-code (hook) enhancements only, not BAdI implementations.
- Use a window on big objects: it saves context and gives the line numbers
  `SetBreakpoint` needs.

## Related

`SearchObject` (before), `GetObjectInfo`, `GrepObjects`, `WriteSource` (after).
