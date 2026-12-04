---
name: sap-mcp-find-user
description: Finds SAP users whose user id or full name contains a text, ignoring case and Vietnamese accents, and returns user id and full name. Use when the user names a person and a user id is needed (filter dumps, traces, transports or the SQL trace by user), or asks who a user id belongs to. Tool `FindUser` of the SAP-MCP server.
---

# FindUser

Looks up users by id or name ("hoa" also matches "Hòa": a name written with
accents matches without them).

**Access:** read-only · **Mode:** focused · **Group:** none

## When to use

- "Show the dumps of the colleague named Hòa" → find the user id first, then `ListDumps`.
- "Who is DEVUSER?" when a transport or dump only shows the id.

## Call

```
FindUser(system, query='', max_results=20)
```

- `query`: part of the user id or full name; empty lists all users.

## Example

```
FindUser("DEV", "devu")
  DEVUSER        Demo Developer
```

## Gotchas

- The whole user list is read on every call (up to 5000 users).

## Related

`ListDumps`, `ListTransports`, `SetSQLTrace`.
