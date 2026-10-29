---
name: sap-mcp-write-text-elements
description: Reads or sets the selection texts and text symbols of a program, class or function group (SE38 text elements), then activates them. Use when the user asks to label selection-screen parameters, add or change TEXT-001 style texts, or see the current text elements. Prefer `WriteMessageClass` for messages and `EditSource` for literals inside the code. Tool `WriteTextElements` of the SAP-MCP server.
---

# WriteTextElements

Without `selections` and `symbols` it only reads. With them it changes just
the given keys, activates, and returns the new state.

**Access:** read-only without changes; with changes writes to SAP (needs
`allow_write`, package in `write_packages`, `transport` for non-local
packages; ask the user first) · **Mode:** focused · **Group:** none

## When to use

- Selection screen shows `?...` instead of a label.
- New `TEXT-xxx` symbols used by code you just wrote.

## When not to use

- Messages (`MESSAGE e001(...)`) → `WriteMessageClass`.

## Call

```
WriteTextElements(system, name, selections=None, symbols=None,
                  object_type="PROG", transport=None)
```

- `selections`: parameter / select-option name → text (max 30 chars). Only
  names that exist on the selection screen are accepted. `""` clears a text.
- `symbols`: 3-character key → text (max 132 chars). New keys are added.
- `object_type`: PROG, FUGR, or CLAS (symbols only).
- `transport`: required for a non-local package while `require_transport`
  is on.

## Example

```
WriteTextElements("DEV", "ZDEMO_REPORT",
                  selections={"S_WERKS": "Plant"},
                  symbols={"001": "No stock found"})
  OK: wrote the text elements of PROG ZDEMO_REPORT and activated them
  ...current selection texts and symbols...
```

## Gotchas

- Texts are written in the logon language of `system`. To write English
  texts on a system configured in another language, call with `DEV:EN`.
- Keys you do not pass stay as they are; nothing is deleted except a
  selection text you set to `""`.
- Too long a text or an unknown selection name → error, nothing written.
- Text elements have their own lock, separate from the program's.

## Related

`WriteSource` (before), `WriteMessageClass`, `GetSource`.
