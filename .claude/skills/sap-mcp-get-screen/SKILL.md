---
name: sap-mcp-get-screen
description: Reads a classic dynpro screen of an ABAP program and draws it as a character grid, with its element list, table controls and flow logic, or lists all screens of a program. Use when the user asks what a screen looks like, which fields screen 0100 has, what its PBO and PAI modules are, or wants to copy or change a screen (as_json=True gives input for CreateScreen). Tool `GetScreen` of the SAP-MCP server.
---

# GetScreen

Draws a dynpro (SE51) at exact line/column positions and lists its
elements and flow logic. Empty `dynnr` lists the program's screens.

**Access:** reads only your objects, but runs through helper objects in
`$TMP`, so needs `allow_write` and `allow_debug` · **Mode:** focused ·
**Group:** D

## When to use

- Understanding a screen's layout, fields (name, position, length,
  input/output) and PBO/PAI modules.
- Copying or changing a screen: `as_json=True`, edit, pass to
  `CreateScreen`.

## When not to use

- The program's ABAP source → `GetSource`.
- GUI status / toolbar of the screen → `GetGuiStatus`.

## Call

```
GetScreen(system, program, dynnr='', as_json=False)
```

- `program`: the program owning the screen, e.g. `ZDEMO_REPORT`.
- `dynnr`: screen number, e.g. `"0100"`. Empty = list the screens.
- `as_json=True`: SAP's raw attributes `{header, raw_containers,
  raw_fields, flow_logic}`. Pass them straight to `CreateScreen`; this
  covers element types the typed spec does not support.

## Example

```
GetScreen("DEV", "ZDEMO_REPORT")
  Screens of ZDEMO_REPORT:
    0100  type N
    0200  type I
GetScreen("DEV", "ZDEMO_REPORT", "0100")
  (grid drawing, element list, flow logic)
```

## Gotchas

- ADT has no endpoint for dynpros, so the read goes through
  `ZCL_MCP_RUNNER` (RPY_DYNPRO_READ). The server installs it and rewrites
  `ZMCP_RUNNER_ARGS` in `$TMP`; that is why `allow_write` is needed.
- A program with no screens returns "exists but has no screens"; a wrong
  name returns "not found".

## Related

`CreateScreen` (next, to change), `GetGuiStatus`, `GetSource`.
