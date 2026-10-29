---
name: sap-mcp-run-atc
description: Runs the ABAP Test Cockpit (like Eclipse Run As > ATC) on one object or a whole package and returns the findings by priority with location. Use when the user asks for a code review, quality or performance check, "run ATC on ZDEMO_REPORT", "are there P1 findings in ZDEMO", or before releasing a transport. Prefer `SyntaxCheck` when you only need to know whether code compiles. Tool `RunATC` of the SAP-MCP server.
---

# RunATC

Runs an ATC check and lists findings as `P<priority> <object>[part]:<line>
<check>: <message>`. P1 = error, must fix; P2 = should fix; P3 = information.

**Access:** read-only (creates an ATC worklist in SAP, changes no code) ·
**Mode:** focused · **Group:** none

## When to use

- Reviewing code quality before release or after a large change.
- Checking a whole package in one call.

## When not to use

- Just compile errors → `SyntaxCheck` (seconds instead of half a minute).
- Running only unit tests → `RunUnitTests`.

## Call

```
RunATC(system, object_type='', name='', package='', variant='', max_findings=100)
```

- Give `object_type` + `name`, or `package`. `package` wins if both are set.
- `variant`: empty = the system's check variant from ATC customizing
  (`DEFAULT` if none is set).
- `max_findings`: cap sent to SAP and on the output.

## Example

```
RunATC("DEV", "PROG", "ZDEMO_REPORT")
  ATC (variant DEFAULT): 2 findings
    P2 ZDEMO_REPORT:57  Performance: SELECT in loop
    P3 ZDEMO_REPORT:12  Naming: Variable name too short
```

## Gotchas

- Slow: about 20–40 seconds per object; a large package can take several
  minutes. The run waits up to 10 minutes.
- Also runs any ABAP Unit tests in the object.
- ABAP Cloud variants flag every dynpro, FORM and `sy-` field in classic
  code as P1/P2. For classic programs rerun with `variant='DEFAULT'`; the
  output adds this hint.
- Exempted findings are not shown.
- Lines `(SAP: ...)` at the end are SAP's own run messages.

## Related

`SyntaxCheck` (before), `GetSource`, `RunUnitTests`.
