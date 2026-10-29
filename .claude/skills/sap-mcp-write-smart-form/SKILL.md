---
name: sap-mcp-write-smart-form
description: Edits or creates a Smart Form by text replacements on its SMARTFORMS XML (or from a full XML, or as a copy of another form), saves it active, generates it, then reads it back and draws it. Use when the user wants to change a text, label or field on a form, copy a form to a new Z name, or upload a form XML. Read the form with `GetSmartForm` (as_xml=True) first to get the exact text to replace. Tool `WriteSmartForm` of the SAP-MCP server.
---

# WriteSmartForm

Builds the form XML, applies `edits`, then uploads, checks, saves active
and generates the form, and returns its function module and drawing.

**Access:** writes to SAP (needs `allow_write` and `allow_debug`, Z/Y name,
package in `write_packages`, a transport if the package is not local; ask
the user first) · **Mode:** focused · **Group:** D

## When to use

- Changing a text line or label: small `edits` on the existing form.
- Copying a form: `source="ZDEMO_FORM"`, new `name`, `package`.

## When not to use

- Only reading → `GetSmartForm`.

## Call

```
WriteSmartForm(system, name, edits=None, source='', xml='', package='',
               transport='', replace=False)
```

- Base XML, first match wins: `xml` (verbatim) → `source` (another form;
  the name is changed automatically) → the form `name` itself.
- `edits`: `[{old, new}]` text replacements on that XML. Each `old` must be
  present; every match is replaced (a text appears in both `TEXT` and
  `T_TEXT`). Copy `old` character-exact from `GetSmartForm(as_xml=True)`.
- `replace=True`: required to overwrite an existing form. Its package stays.
- `package`: required for a new form.

## Example

```
WriteSmartForm("DEV", "ZDEMO_FORM", replace=True,
  edits=[{"old": "<TDLINE>Email :</TDLINE>", "new": "<TDLINE>E-mail :</TDLINE>"}])
  OK: overwrote ZDEMO_FORM (package ZDEMO, transport DEVK900123), active,
  function module /1BCDWB/SF00000123
  (drawing)
```

## Gotchas

- Prefer copying or editing an existing form over writing XML from scratch:
  the XML holds many internal IDs.
- Check errors save nothing; the error list is returned.
- Writes in the language it was read in (`sf:language` in the XML). If that
  differs from the logon language you get an error naming the suffix to
  use, e.g. `DEV:JA`.
- The package of an existing form cannot be changed here.
- Runs through `ZCL_MCP_RUNNER` in `$TMP`, since ADT has no Smart Form
  endpoint.

## Related

`GetSmartForm` (before), `ListTransports`, `CreateTransport`.
