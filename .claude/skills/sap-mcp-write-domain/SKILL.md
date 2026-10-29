---
name: sap-mcp-write-domain
description: Creates or updates a DDIC domain (type, length, decimals, fixed values) and activates it. Use when the user asks to create a domain, add or change fixed values of a domain, or prepare a domain before a data element. Prefer `WriteDataElement` for the data element on top of it. Tool `WriteDomain` of the SAP-MCP server.
---

# WriteDomain

Writes the whole domain definition, then activates it.

**Access:** writes to SAP (needs `allow_write`, package in `write_packages`,
`transport` for non-local packages; ask the user first) · **Mode:** focused
· **Group:** none

## When to use

- New domain with fixed values (status, type codes).
- Changing length or fixed values of a customer domain.

## When not to use

- Data elements → `WriteDataElement` (it can use a predefined type directly,
  no domain needed).

## Call

```
WriteDomain(system, name, description, data_type, length, decimals=0,
            fixed_values=None, lowercase=False, package=None, transport=None)
```

- `data_type`: DDIC type such as CHAR, NUMC, DEC, INT4, DATS. Unknown types
  are refused before anything is written.
- `fixed_values`: value → text, e.g. `{"A": "Active", "I": "Inactive"}`.
  Each value must fit the length; NUMC takes digits only, numeric types
  numbers only.
- `package`: required only to create. On update it is ignored: the domain
  keeps its own package, and that package must be in `write_packages`.
- `transport`: required for a non-local package while `require_transport`
  is on.

## Example

```
WriteDomain("DEV", "ZDO_STATUS", "Status", "CHAR", 1,
            fixed_values={"A": "Active", "I": "Inactive"}, package="$TMP")
  OK: created DOMA ZDO_STATUS and activated it
```

## Gotchas

- An update replaces the whole definition. Settings this tool does not
  cover (conversion exit, value table) are cleared. Warn the user before
  updating a domain that may use them.
- Pass all fixed values you want to keep, not only the new one.
- A new domain that fails is deleted again. An update that fails to
  activate leaves an inactive version; the active one still runs.

## Related

`WriteDataElement` (after), `Activate`, `DeleteObject`.
