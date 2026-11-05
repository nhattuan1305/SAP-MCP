---
name: sap-mcp-publish-service-binding
description: Publishes or unpublishes the local service endpoint of an OData V2 or V4 service binding (the Publish button of the ADT binding editor) and returns the service URL. Use after creating and activating a RAP service binding, when the user asks to publish a service, or when the Fiori preview or /IWFND/ says the service is not published. Prefer `Activate` first when the binding or service definition is still inactive. Tool `PublishServiceBinding` of the SAP-MCP server.
---

# PublishServiceBinding

Publishes the binding's local endpoint (or removes it) and reads back the
service URL.

**Access:** writes to SAP (needs `allow_write`, binding package in
`write_packages`; ask the user first) · **Mode:** focused · **Group:** none

## When to use

- The last step of a RAP service: SRVD → SRVB → activate → publish.
- A service URL answers 404 or "service not found".
- `unpublish=True` before deleting or renaming a binding.

## When not to use

- InA or SQL bindings: only OData V2 and V4 are supported.

## Call

```
PublishServiceBinding(system, name, unpublish=False)
```

- `name`: the service binding (SRVB). Its OData version, service name and
  version are read from the binding.

## Example

```
CreateObject("DEV", "SRVB", "ZUI_DEMO_O4", "$TMP",
             service_definition="ZUI_DEMO", binding_version="V4")
Activate("DEV", "SRVB", "ZUI_DEMO_O4")
PublishServiceBinding("DEV", "ZUI_DEMO_O4")
  OK: ZUI_DEMO_O4 published locally (OData V4)
    Service URL: /sap/opu/odata4/sap/zui_demo_o4/srvd/sap/zui_demo/0001/
```

## Gotchas

- Publishing writes no transport entry: each system needs its own publish.
- Publishing an already published service is harmless and answers OK.
- SAP answers HTTP 200 even when publishing fails; the tool turns that into
  `Error:` with SAP's text.

## Related

`CreateObject` (SRVB), `Activate`, `WriteSource` (SRVD), `DeleteObject`.
