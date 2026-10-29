---
name: sap-mcp-get-smart-form
description: Reads a Smart Form (SMARTFORMS) and draws it with its interface, global data, each page as a character grid at real coordinates, and the node tree of every window (texts line by line, tables, loops, templates, events, graphics, conditions), or returns the raw XML. Use when the user asks what a form prints, where a text or field sits on the page, what a window contains, or before changing a form with WriteSmartForm. Tool `GetSmartForm` of the SAP-MCP server.
---

# GetSmartForm

Draws the active version of a Smart Form; `as_xml=True` returns the raw
SMARTFORMS download XML instead.

**Access:** reads only your objects, but runs through helper objects in
`$TMP`, so needs `allow_write` and `allow_debug` · **Mode:** focused ·
**Group:** D

## When to use

- Explaining a form: interface parameters, global data, pages, windows and
  what each window prints, with its conditions.
- Before `WriteSmartForm`: `as_xml=True` gives the exact text to put in
  `edits[].old`.

## When not to use

- The generated function module's code (`/1BCDWB/SF…`) → `GetSource`.

## Call

```
GetSmartForm(system, name, as_xml=False)
```

- `name`: form name, e.g. `ZDEMO_FORM`.
- `as_xml=True`: the raw XML (the SMARTFORMS download/upload format).

## Example

```
GetSmartForm("DEV", "ZDEMO_FORM")
  Smart Form ZDEMO_FORM — Demo invoice
  package ZDEMO, original language EN, paper DINA4

  Interface (I=import, E=export, T=tables, X=exception):
    I IS_HEADER TYPE ZDEMO_S_HEADER

  Page FIRST "First page" → next page NEXT
    (grid, 1 column = 0.5 cm, 1 line = 1 cm)
    Node tree (type, object, name, position cm, attributes):
    ...
```

## Gotchas

- Reads the active version in the logon language. For a form written in
  another language, add it to the system: `DEV:JA`.
- Every node type is shown with its simple attributes; nothing is hidden.
- ADT has no Smart Form endpoint, so the read goes through
  `ZCL_MCP_RUNNER` in `$TMP`; that is why `allow_write` is needed.

## Related

`WriteSmartForm` (next, to change), `GetSource`.
