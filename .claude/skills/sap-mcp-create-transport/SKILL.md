---
name: sap-mcp-create-transport
description: Creates a new workbench transport request owned by the logged-on SAP user and returns its number. Use when a write to a transportable package needs a request and `ListTransports` shows none that fits, or when the user asks for a new transport request. Prefer reusing an open request from `ListTransports`. Tool `CreateTransport` of the SAP-MCP server.
---

# CreateTransport

Creates a workbench (K) request with the given short text and returns
`OK: created transport <number>`.

**Access:** writes to SAP (needs `allow_write`; ask the user first) ·
**Mode:** focused · **Group:** C

## When to use

- No open request fits the change and the target package is transportable.
- The user explicitly asks for a new request.

## When not to use

- An open request already fits → reuse it (`ListTransports`). New requests
  for every small edit clutter the transport landscape.
- Local packages (`$TMP`, `$...`) need no transport at all.

## Call

```
CreateTransport(system, description)
```

- `description`: required; it becomes the request's short text. Use what
  the user tells you, e.g. the ticket or change name.

## Example

```
CreateTransport("DEV", "Demo report: new plant filter")
  OK: created transport DEVK900123
```

## Gotchas

- Refused on systems whose `write_packages` only allow local (`$...`)
  packages: requests are not used there.
- The request is created in the current client; use the client suffix
  (`DEV:200`) that the write will use.
- The tool does not release or delete; those are expert tools
  (`ReleaseTransport`, `DeleteTransport`) and usually the user's job.

## Related

`ListTransports` (before), `WriteSource`, `GetTransport`.
