---
name: sap-mcp-write-data-element
description: Creates or updates a DDIC data element, based on a domain or on a predefined type with length, sets its field labels and activates it. Use when the user asks to create a data element, change its labels or type, or needs a data element for a new table field or parameter. Prefer `WriteDomain` first when the data element needs fixed values. Tool `WriteDataElement` of the SAP-MCP server.
---

# WriteDataElement

Writes the whole data element definition, then activates it.

**Access:** writes to SAP (needs `allow_write`, package in `write_packages`,
`transport` for non-local packages; ask the user first) · **Mode:** focused
· **Group:** none

## When to use

- A new data element for a table field, structure or parameter.
- Fixing field labels shown on screens and in ALV.

## When not to use

- Fixed values or a shared technical type → `WriteDomain` first, then this
  tool with `domain=`.

## Call

```
WriteDataElement(system, name, description, domain=None, data_type=None,
                 length=None, decimals=0, labels=None, package=None,
                 transport=None)
```

- Give either `domain`, or `data_type` + `length` (e.g. CHAR 30).
- `domain`: must exist and be active; otherwise the error says to create or
  activate it first, and nothing is written.
- `labels`: keys `short` (max 10), `medium` (20), `long` (40), `heading`
  (55). Missing labels default to `description`.
- `package`: required only to create. On update it is ignored: the data
  element keeps its own package, and that package must be in
  `write_packages`.
- `transport`: required for a non-local package while `require_transport`
  is on.

## Example

```
WriteDataElement("DEV", "ZDE_STATUS", "Status", domain="ZDO_STATUS",
                 labels={"short": "Status"}, package="$TMP")
  OK: created DTEL ZDE_STATUS and activated it
```

## Gotchas

- An update replaces the whole definition: search help and parameter ID are
  cleared. Warn the user before updating an element that may use them.
- Texts are sent in the logon language of `system` (`DEV:EN` → English).
  An existing data element keeps its master language.
- A new data element that fails is deleted again. An update that fails to
  activate leaves an inactive version; the active one still runs.

## Related

`WriteDomain` (before), `Activate`, `DeleteObject`.
