---
name: sap-mcp-release-transport
description: Releases a transport request so it can be imported into the next systems, expert mode only. This cannot be undone. Use only when the user explicitly asks to release a named transport request. Prefer leaving the release to the user in SE09 / SE10, and `GetTransport` to review the content first. Tool `ReleaseTransport` of the SAP-MCP server.
---

# ReleaseTransport

Starts the release of one request and returns `OK: released transport …`.

**Access:** writes to SAP (needs `allow_write`; ask the user first, naming
the request) · **Mode:** expert only · **Group:** C

## When to use

- The user names a request and explicitly asks to release it.

## When not to use

- As a final step of a write task "to be done". Release moves the change
  towards QA and production; that is the user's decision.
- In focused mode the tool does not exist; the user releases in SE09/SE10.

## Call

```
ReleaseTransport(system, number)
```

- `number`: e.g. `DEVK900123`.

## Example

```
ReleaseTransport("DEV", "DEVK900123")
  OK: released transport DEVK900123
```

## Gotchas

- Irreversible. After release the request can no longer take objects or be
  deleted.
- Run `GetTransport` first and show the object list to the user.
- The server only checks `allow_write`. Ownership, open tasks, inactive
  objects and release checks are decided by SAP; its error comes back as is.
- Use the client suffix (`DEV:200`) of the client the request lives in.

## Related

`GetTransport` (before), `ListTransports`.
