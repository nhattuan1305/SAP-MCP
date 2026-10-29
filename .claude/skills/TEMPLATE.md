# Skill template (one per MCP tool)

Copy the block below to `.claude/skills/sap-mcp-<tool-name>/SKILL.md` and
fill it in. This file sits loose in `.claude/skills/`, not in a folder of its
own, so Claude Code does not load it as a skill.

The structure follows Anthropic Agent Skills: YAML frontmatter with `name` +
`description`, then a short Markdown body. The frontmatter is always in the
agent's context; the body is read only when the skill triggers. Keep the body
short and put long material in `references/` next to `SKILL.md`.

Rules:

- `name` = the folder name: `sap-mcp-` + the PascalCase tool name in
  kebab-case (`GetSource` → `sap-mcp-get-source`, `RunATC` →
  `sap-mcp-run-atc`, `GetSQLTraceState` → `sap-mcp-get-sql-trace-state`).
- `description` (≤ 1024 chars, one line, plain YAML: no `: ` and no ` #`
  inside it): what the tool does, then `Use when …` with the situations and
  phrasings that should trigger it, then `Prefer …` when a neighbouring tool
  fits better. Name the tool exactly in backticks (`` `GetSource` ``) and
  end with `Tool of the SAP-MCP server.`
- English, imperative, explain *why* a rule matters instead of shouting.
- Generic only: no real system names, hosts, IPs, users, packages,
  transports or customer object names. Use the placeholders below.
- Keep it in sync with the tool's docstring and signature in
  `src/sap_mcp/tools/*.py`. Signature, defaults, mode (focused/expert),
  group code and required switches must match the code.

Placeholders:

| Kind | Use |
| --- | --- |
| system / with client / with language | `DEV` / `DEV:200` / `DEV:EN` |
| package | `ZDEMO` (local: `$TMP`) |
| transport | `DEVK900123` |
| SAP user | `DEVUSER` |
| host | `sap.example.com:44300` |
| own objects | `ZCL_DEMO`, `ZIF_DEMO`, `ZDEMO_REPORT`, `ZDEMO_FG`, `Z_DEMO_FM`, `ZDEMO_TABLE` |

Standard SAP objects (`T001`, `MARA`, `CL_SALV_TABLE`, `BAPI_USER_GET_DETAIL`)
are fine.

````markdown
---
name: sap-mcp-<tool-name>
description: <What it does, one sentence>. Use when <situations / user phrasings>. Prefer `<OtherTool>` when <case>. Tool `<ToolName>` of the SAP-MCP server.
---

# <ToolName>

<One or two sentences: what it returns or changes.>

**Access:** read-only | writes to SAP (needs `allow_write`, package in
`write_packages`; ask the user first) | needs `allow_debug` ·
**Mode:** focused | expert only · **Group:** none | C | D | P

## When to use

- <situation>

## When not to use

- <situation> → use `<OtherTool>`.

## Call

```
<ToolName>(system, <required>, <optional>=<default>)
```

- `<param>`: <meaning, allowed values, why it matters>.

## Example

```
<ToolName>("DEV", ...)
  <shortened, anonymised output>
```

## Gotchas

- <behaviour that surprises: limits, timeouts, SAP quirks>.

## Related

`<ToolA>` (before), `<ToolB>` (after).
````
