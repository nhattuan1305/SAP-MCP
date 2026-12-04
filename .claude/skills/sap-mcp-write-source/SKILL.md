---
name: sap-mcp-write-source
description: Writes the full ABAP source of an object, creating the object first if it does not exist, then activates it. Use when the user asks to create a new program, class, interface, include, function module or CDS object, or to replace an object's whole source. Prefer `EditSource` for a small change to existing code, and `ImportFromFile` when the source sits in a local file. Tool `WriteSource` of the SAP-MCP server.
---

# WriteSource

Upsert in one call: create if missing, syntax-check, lock, write, unlock,
activate.

**Access:** writes to SAP (needs `allow_write`, package in `write_packages`,
`transport` for non-local packages; ask the user first) · **Mode:** focused ·
**Group:** none

## When to use

- Creating a new object together with its source.
- Replacing the whole source when you hold the complete text.

## When not to use

- Changing a few lines → `EditSource`; resending the whole source risks
  dropping code you did not read.
- Source is in a file on disk → `ImportFromFile`.
- Domains, data elements, table types, lock objects, message classes,
  text elements → `WriteDomain`, `WriteDataElement`, `WriteTableType`,
  `WriteLockObject`, `WriteMessageClass`, `WriteTextElements`.

## Call

```
WriteSource(system, object_type, name, source, package=None, transport=None,
            activate=True, parent=None, include=None, description=None)
```

- `package`: required only to create. An existing object stays in its own
  package; the argument is then only a fallback for FUNC and INCL.
- `transport`: required for a non-local package (not `$...`) while
  `require_transport` is on. Get one from `ListTransports` or
  `CreateTransport`.
- `parent`: the function group, for FUNC.
- Source-based types: PROG, INCL, CLAS, INTF, FUNC, FUGR (main program
  `SAPL<group>`), TABL and STRU (DDL source, `define table ...`), DDLS, DDLX,
  BDEF, SRVD, DCLS (CDS access control, `define role ...`).
- Function group include (forms, PBO/PAI modules): INCL with the SAP name
  `L<group><3 chars>`, e.g. `LZDEMOF01` for group `ZDEMO`; no `parent`
  needed. The server creates it inside the group and SAP adds the
  `INCLUDE lzdemof01.` line to the main program itself: do NOT add it by
  hand (a second line breaks the group). Writing INCL or PROG `SAPLZDEMO`
  goes to the main program.
- `include`: CLAS only; `main`, `definitions`, `implementations`, `macros`,
  `testclasses`. A missing include (e.g. test classes) is created first.
- `description`: used only on create; default `<TYPE> <NAME>`.
- `activate=False`: leave the new version inactive.

## Example

```
WriteSource("DEV", "PROG", "ZDEMO_REPORT", "REPORT zdemo_report.\nWRITE 'Hi'.", package="$TMP")
  OK: created PROG ZDEMO_REPORT and activated it
```

## Gotchas

- Syntax errors → nothing is written; the errors come back with line numbers.
- A new object whose write or activation fails is deleted again. An existing
  object whose activation fails keeps the new source as an inactive version.
- SAP standard and SAP-reserved namespaces are always refused; only `Z*`,
  `Y*`, `$*`, customer `/XXX/` names and the includes and main program of a
  customer function group (`LZ*`, `LY*`, `SAPLZ*`, `SAPLY*`) pass. If
  `write_objects` is set, the name must match it too.
- A result with "lock could NOT be released" → call `UnlockObject`.

## Related

`GetSource` (before), `ListTransports`, `EditSource`, `GetInactiveObjects`.
