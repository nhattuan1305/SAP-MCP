---
name: sap-mcp-get-dump
description: Reads one ABAP short dump (ST22) as a summary, the source around the crash line, the full text or just its attributes. Use when the user asks why a program dumped, what the error analysis says, where it stopped or what the call stack was, after `ListDumps` gave the dump id. Prefer `ListDumps` when no dump id is known yet. Tool `GetDump` of the SAP-MCP server.
---

# GetDump

Returns the header (error, program, user, time, instance) plus one section of
a short dump.

**Access:** read-only · **Mode:** focused · **Group:** P

## When to use

- Explaining a crash: what happened, error analysis, where it stopped.
- Seeing the code at the crash point without opening the whole include.

## When not to use

- No dump id yet → `ListDumps` first.
- You need more than 20 lines of context → `GetSource` with `around` or a
  line range.

## Call

```
GetDump(system, dump_id, section='summary')
```

- `dump_id`: the `id` from `ListDumps`, passed as printed.
- `section`:
  - `summary` (default): what happened, error analysis, where it stopped,
    call stack. Start here.
  - `source`: 20 lines before and after the crash line, crash line marked
    `>>>>>`.
  - `full`: the complete dump text, cut at 20,000 characters.
  - `meta`: attributes and the chapter list only.

## Example

```
GetDump("DEV", "<id from ListDumps>", section="source")
  COMPUTE_INT_ZERODIVIDE — Division by 0 (type I or INT8)
    program: ZDEMO_REPORT
  --- source ---
  ZDEMO_REPORT, crash at line 42 (lines 22-62 of 120; current source, ...)
     41|   lv_total = lv_sum.
  >>>>>|   lv_avg = lv_total / lv_count.
```

## Gotchas

- `source` reads the *current* source. If the program changed after the dump,
  the lines may not match what crashed. The output says so.
- When SAP gives no line number, `source` falls back to the dump's own
  "Source Code Extract" chapter.
- A full dump is around 180 KB. Use `summary` first and `full` only when a
  specific chapter is missing.

## Related

`ListDumps` (before), `GetSource`, `FindDefinition` (after).
