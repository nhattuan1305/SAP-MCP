---
name: sap-mcp-read-feed
description: Reads an ABAP feed of the system newest first - SAP Gateway error log, ABAP system messages, URI creation errors, event enablement errors and the other feeds of Eclipse's Feed Reader - or lists the feeds available. Use when an OData service or Fiori app fails ("check the gateway error log", /IWFND/ERROR_LOG), to read system messages, or to see what feeds a system offers. Prefer `ListDumps` and `GetDump` for short dumps and `GetAppLog` for SLG1 logs. Tool `ReadFeed` of the SAP-MCP server.
---

# ReadFeed

Reads one ABAP feed (an Atom feed the ADT Feed Reader shows), or lists them.

**Access:** read-only · **Mode:** focused · **Group:** P

## When to use

- A `RunHttp` call or a Fiori app got an OData error: the gateway error
  log has the backend exception and the service.
- Checking system messages or URI creation errors.

## When not to use

- Short dumps → `ListDumps` + `GetDump` (full dump text).
- Application logs (SLG1) → `GetAppLog`; job logs → `GetJobLog`.

## Call

```
ReadFeed(system, feed='', since='', user='', text='', max_rows=30, entry=0)
```

- `feed`: alias `gateway_log`, `system_messages`, `uri_errors`,
  `event_log`, `atc`, `contract_violations`, or part of a feed title;
  empty lists the feeds.
- `since`: date `YYYY-MM-DD`; `user`, `text`: contains filters.
- `entry`: `N` returns the N-th listed entry in full.

## Example

```
ReadFeed("DEV", "gateway_log", since="2026-01-15")
  SAP Gateway Error Log (2 entries, newest first; entry=N reads one in full):
     1. 2026-01-15T09:12:03  DEVUSER       ZDEMO_SRV: Resource not found
```

## Gotchas

- Filters are applied after reading the feed, so `max_rows` counts
  filtered entries.

## Related

`RunHttp`, `ListDumps`, `GetAppLog`.
