---
name: sap-mcp-get-annotation-chain
description: Lists the annotations in effect on a CDS entity or one of its elements, each with the object it comes from (the CDS itself, a base view, a metadata extension, a data element), and the values that are overridden. Use when the user asks why a Fiori field has a certain label, why a column is or is not shown, filterable or searchable, which metadata extension wins, or where a UI annotation comes from. Prefer `GetSource` with object_type DDLX to read one metadata extension in full. Tool `GetAnnotationChain` of the SAP-MCP server.
---

# GetAnnotationChain

Shows the effective annotations after propagation and metadata extensions,
like Eclipse's "Active Annotations" view.

**Access:** read-only · **Mode:** focused · **Group:** none

## When to use

- A Fiori elements app shows the wrong label, hides a field, or a filter is
  missing, and the annotation could sit on several layers.
- Checking which metadata extension variant or layer wins.

## When not to use

- Reading a metadata extension's source → `GetSource` (`DDLX`).
- The SQL sources of the view → `GetCdsDependencies`.

## Call

```
GetAnnotationChain(system, entity, element='', variant='')
```

- `entity`: CDS entity name.
- `element`: field name as written in the CDS; empty = entity-level only.
- `variant`: metadata extension variant, if the app uses one.

## Example

```
GetAnnotationChain("DEV", "ZDEMO_C_ITEM", "Amount")
  Annotations in effect on ZDEMO_C_ITEM.Amount ([source object]):
    EndUserText.label = Net amount   [DDLX ZDEMO_C_ITEM]
    UI.lineItem.position = 30   [DDLX ZDEMO_C_ITEM]
  Overridden (not in effect):
    EndUserText.label = Amount   [DTEL ZDEMO_AMOUNT]
```

## Gotchas

- SAP lists a propagated value twice (active and inactive); only values
  that differ are shown as overridden.

## Related

`GetSource`, `GetCdsDependencies`, `PublishServiceBinding`.
