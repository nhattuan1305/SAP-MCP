---
name: sap-mcp-run-http
description: Sends one HTTP request to the SAP system (OData V2 or V4 service, RAP action, ICF service) and returns the status, content type and body, running in the background like RunClass so a breakpoint can stop it. Use to test a published service end to end, read an OData response or $metadata, or run code only an HTTP request reaches such as RAP determinations, validations and actions, also under the debugger. Prefer `RunClass` for console classes and `GetTableContents` to read table data directly. Tool `RunHttp` of the SAP-MCP server.
---

# RunHttp

Calls a path on the system with the server's logon and returns what the
service answered, error statuses included.

**Access:** needs `allow_debug`; anything but GET changes real data (ask
the user first) · **Mode:** focused · **Group:** D

## When to use

- After `PublishServiceBinding`, to check the service answers.
- Running RAP behavior (create, update, action) to test or debug it:
  `SetBreakpoint` → `DebuggerListen` → `RunHttp` → `DebuggerAttach`.
- Reading `$metadata` to get entity set and property names.

## When not to use

- A class with `IF_OO_ADT_CLASSRUN` → `RunClass`; a report → `RunReport`.
- Reading table rows → `GetTableContents`, `RunQuery`.

## Call

```
RunHttp(system, method, path, body='', content_type='', accept='*/*',
        headers=None, max_chars=20000)
```

- `path`: path with query, starting with `/`; `sap-client` is added.
- `method`: GET, HEAD, POST, PUT, PATCH, DELETE.
- `headers`: extra headers, e.g. `{"If-Match": "*"}`. Cookie,
  Authorization and X-CSRF-Token are managed by the server; the CSRF token
  is fetched from the service root.
- `max_chars`: cut of the body, e.g. 60000 for a whole `$metadata`.

## Example

```
RunHttp("DEV", "GET", "/sap/opu/odata/sap/ZDEMO_SRV/Items?$top=2&$format=json")
  HTTP 200 application/json
  {"d":{"results":[...]}}

RunHttp("DEV", "POST",
  "/sap/opu/odata4/sap/zdemo_ui_item_o4/srvd/sap/zdemo_ui_item/0001/Item(ItemId='1',IsActiveEntity=true)/SAP__self.approve",
  body="{}", content_type="application/json", headers={"If-Match": "*"})
  HTTP 200 application/json
  ...
```

## Gotchas

- Does not work over an RFC connection: only ADT paths are reachable there.
- A redirect to a login page (SSO-only service) is reported as an error.
- RAP determinations run on the create, update or activate that triggers
  them; entity set names are the aliases in the service definition.
- If the run stops at a breakpoint the reply says so: `DebuggerAttach`,
  then `DebuggerDetach` returns the HTTP result.

## Related

`PublishServiceBinding` (before), `ReadFeed` (gateway error log),
`SetBreakpoint`, `DebuggerListen`, `DebuggerAttach`.
