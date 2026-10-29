---
name: sap-mcp-get-object-info
description: Shows an object's package, the transport requests it is in (open and released, with owner) and its version history with a uri per version. Use when the user asks "which transport is ZDEMO_REPORT in", "who changed this last", "when was it changed", "show the old version", or before choosing a transport for a change. Prefer `ListTransports` to list a user's open requests and `CompareSource` to diff two versions. Tool `GetObjectInfo` of the SAP-MCP server.
---

# GetObjectInfo

Returns package, transports (D = open, R = released) and up to 10 newest
versions with author, date and a content uri.

**Access:** read-only · **Mode:** focused · **Group:** none

## When to use

- Finding the transport that already holds an object before changing it.
- Answering who changed what and when.
- Reading an old version: pass its uri to `GetSource(uri=...)`.

## When not to use

- All open requests of a user → `ListTransports`.
- Line-by-line diff between versions or systems → `CompareSource`.

## Call

```
GetObjectInfo(system, object_type, name, parent=None, include=None)
```

- `object_type`: PROG, CLAS, INTF, INCL, FUNC, TABL, DDLS, DTEL, ...
- `parent`: function group for FUNC; empty = looked up in TFDIR.
- `include`: CLAS only, to see versions of `testclasses`, `definitions`, ...

## Example

```
GetObjectInfo("DEV", "PROG", "ZDEMO_REPORT")
  ZDEMO_REPORT — package ZDEMO

  Transports (D = open, R = released):
    DEVK900123  D  DEVUSER      2026-03-02  Demo report changes

  Versions (3, newest first); read the content with GetSource(uri=...):
    00002  2026-03-02T10:15:00  DEVUSER
        [/sap/bc/adt/programs/programs/zdemo_report/source/main/versions/...]
```

## Gotchas

- SAP's ADT endpoint lists only open requests. Released ones are added from
  the transport tables, which needs data-preview authorization; without it
  only open requests appear.
- "Not in any transport" usually means a `$TMP` object.
- VIEW has no version history in ADT; the tool says so.
- Only the 10 newest versions are listed; the rest are counted.

## Related

`GetSource` (after), `CompareSource`, `ListTransports`.
