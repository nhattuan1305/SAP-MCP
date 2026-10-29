---
name: sap-mcp-get-app-log
description: Reads SAP application logs (SLG1), newest first, each with its messages (type, message id and number, text), filtered by log object, subobject, external id, user, date range or log number. Use when an error left no short dump but was written to a log, e.g. in background processing, interfaces, IDocs, workflows or API calls, or when the user says "check SLG1" or "what does the log say for document 4500001234". Prefer `ListDumps` for runtime errors that dumped and `GetJobLog` for background job logs. Tool `GetAppLog` of the SAP-MCP server.
---

# GetAppLog

Lists matching application logs, newest first, with up to 100 messages per
log.

**Access:** reads only, but runs through helper objects in `$TMP`, so needs
`allow_write` and `allow_debug` · **Mode:** focused · **Group:** D

## When to use

- A process failed quietly and logs to BAL / SLG1.
- Finding the log of one document via its external id.

## When not to use

- Runtime error with a short dump → `ListDumps`, `GetDump`.
- Background job log (SM37) → `GetJobLog`.

## Call

```
GetAppLog(system, object='', subobject='', external_id='', user='',
          date_from='', date_to='', lognumber='', max_logs=10,
          problems_only=False)
```

- All filters are optional and combined with AND. `*` wildcards work in
  `object`, `subobject`, `external_id`, `user`.
- `object` / `subobject`: log object and subobject (SLG0).
- `external_id`: external number, e.g. a document number.
- `date_from` / `date_to`: `2026-10-28`; `20261028`, `28.10.2026` also work.
- `lognumber`: one log; leading zeros optional.
- `max_logs`: default 10, max 50.
- `problems_only=True`: only logs with errors/warnings, and only their
  E/A/X/W messages.

## Example

```
GetAppLog("DEV", object="ZDEMO", date_from="2026-10-28", problems_only=True)
  OK: 1 application log(s), newest first

  Log 57820816  ZDEMO/IMPORT  ext 4500001234
    2026-10-28 09:15:02  user DEVUSER  program ZDEMO_REPORT
    3 message(s): 1 error(s), 0 warning(s)
    E ZDEMO 012               Vendor 100234 is blocked
```

## Gotchas

- Without filters you get the newest logs of the whole client. Filter at
  least by object or date.
- Logs are client-dependent: use `DEV:200` for client 200.
- ADT has no endpoint for log content, so the read goes through
  `ZCL_MCP_RUNNER` (BAL_DB_LOAD) in `$TMP`; that is why `allow_write` is
  needed.

## Related

`ListDumps`, `GetDump`, `GetJobLog`.
