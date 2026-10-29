---
name: sap-mcp-delete-transport
description: Deletes a transport request that is still modifiable, expert mode only. Use only when the user explicitly asks to delete a named request, for example one created by mistake or left empty. Prefer `GetTransport` to check it is empty or unneeded first, and reusing the request instead of deleting it. Tool `DeleteTransport` of the SAP-MCP server.
---

# DeleteTransport

Deletes one modifiable request and returns `OK: deleted transport …`.

**Access:** deletes on SAP (needs `allow_write` and `allow_delete`; ask the
user first, naming the request) · **Mode:** expert only · **Group:** C

## When to use

- A request created by mistake, e.g. a duplicate from `CreateTransport`.
- The user explicitly asks to remove a named request.

## When not to use

- Released requests: SAP refuses them.
- To undo changes: deleting a request does not delete or restore the objects
  that were written.

## Call

```
DeleteTransport(system, number)
```

- `number`: e.g. `DEVK900123`.

## Example

```
DeleteTransport("DEV", "DEVK900123")
  OK: deleted transport DEVK900123
```

## Gotchas

- Refused unless the system has both `allow_write` and `allow_delete`.
  It cannot be undone, so confirm with the user even when allowed.
- Run `GetTransport` first: if it holds objects, the user should decide
  where those changes go before the request disappears.
- Use the client suffix (`DEV:200`) of the client the request lives in.

## Related

`GetTransport` (before), `ListTransports`, `CreateTransport`.
