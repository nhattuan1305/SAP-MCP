---
name: sap-mcp-list-transports
description: Lists the logged-on SAP user's open (modifiable) workbench transport requests in the current client. Use when a write tool needs a transport number, when the user asks which transport requests are open, or before creating a new request. Prefer `GetObjectInfo` to find which transport an existing object is already recorded in. Tool `ListTransports` of the SAP-MCP server.
---

# ListTransports

Returns the open workbench requests with number, type/status, description,
owner and target.

**Access:** read-only · **Mode:** focused · **Group:** C

## When to use

- Before writing to a transportable (non-`$`) package: write tools need a
  `transport` number when `require_transport` is on.
- Before `CreateTransport`, to reuse an open request that fits.

## When not to use

- Which request holds a given object → `GetObjectInfo`.
- Objects inside one request → `GetTransport` (expert mode).

## Call

```
ListTransports(system)
```

## Example

```
ListTransports("DEV")
  Open transport requests:
  - DEVK900123 [K/D] Demo enhancement (owner DEVUSER)
```

Nothing open → `(no open transport requests)`.

## Gotchas

- Only requests of the SAP user in `systems.json`, only status modifiable
  (D), only workbench (K). Customizing requests do not appear.
- Requests are per client: use `DEV:200` to list the ones in client 200.
- Ask the user which request to use. Do not pick one just because it is
  open: it may belong to an unrelated change.
- Group C can be switched off on the server; then this tool is missing.
  On a system without the CTS service the tool returns an error.

## Related

`CreateTransport` (after, if none fits), `WriteSource`, `GetTransport`.
