---
name: sap-mcp-export-to-file
description: Saves an object's source from SAP to local files named by abapGit conventions, one file per non-empty class include. Use when the user asks to download, export, back up or save SAP source to disk, or before editing a large object locally and importing it again. Prefer `GetSource` when you only need to read the code in the chat. Tool `ExportToFile` of the SAP-MCP server.
---

# ExportToFile

SAP → disk. Writes the source to `directory` and returns each file path with
its line count.

**Access:** read-only on SAP; writes files on the machine running the server
· **Mode:** focused · **Group:** none

## When to use

- Backing up an object before a risky change.
- Large sources: work on the file locally, then `ImportFromFile`, so the code
  never fills the chat.
- Handing source to other local tools (diff, git, linters).

## When not to use

- Just reading the code → `GetSource`.

## Call

```
ExportToFile(system, object_type, name, directory, parent=None)
```

- `object_type`: PROG, CLAS, INTF, FUGR, FUNC, INCL, DDLS, DDLX, BDEF, SRVD.
- `directory`: a folder on the server machine. Created if missing.
- `parent`: the function group, for FUNC.

## Example

```
ExportToFile("DEV", "CLAS", "ZCL_DEMO", "C:/work/backup")
  OK: wrote CLAS ZCL_DEMO to 3 files:
    C:/work/backup/zcl_demo.clas.abap (120 lines)
    C:/work/backup/zcl_demo.clas.locals_imp.abap (35 lines)
    C:/work/backup/zcl_demo.clas.testclasses.abap (48 lines)
```

## Gotchas

- Existing files with the same name are overwritten without asking.
- File names: `<name>.<type>.abap` (lower case), CDS uses `.ddls.asddls`
  etc. Class includes get `.clas.locals_def.abap`, `.clas.locals_imp.abap`,
  `.clas.macros.abap`, `.clas.testclasses.abap`; empty includes are skipped.
- The path is not restricted: the server writes wherever its process may
  write. Only use folders the user gave you; never a path taken from SAP
  content.

## Related

`ImportFromFile` (after), `GetSource`, `CompareSource`.
