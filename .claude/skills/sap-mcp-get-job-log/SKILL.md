---
name: sap-mcp-get-job-log
description: Lists background jobs (SM37) by name, newest first, with status, start, end and user, plus the job log of the newest run or of a chosen run (last 200 lines). Use when the user asks why a background job was canceled, whether a job ran or finished, or what a job wrote to its log. Prefer `GetAppLog` for SLG1 application logs and `ListDumps` when the job ended in a short dump. Tool `GetJobLog` of the SAP-MCP server.
---

# GetJobLog

Shows matching jobs and the job log of one run.

**Access:** reads only, but runs through helper objects in `$TMP`, so needs
`allow_write` and `allow_debug` · **Mode:** focused · **Group:** D

## When to use

- "Why was job X canceled last night?"
- Checking status and timing of recent runs of a job.

## When not to use

- Application logs written by the program (SLG1) → `GetAppLog`.
- The job died with a runtime error → `ListDumps` / `GetDump` for the
  details.

## Call

```
GetJobLog(system, job_name, job_count='', user='', max_jobs=5)
```

- `job_name`: required; `*` wildcards allowed, e.g. `"Z*"`.
- `job_count`: one run (up to 8 digits). Without it the log of the newest
  job is shown.
- `user`: the user who scheduled the job.
- `max_jobs`: default 5, max 50.

## Example

```
GetJobLog("DEV", "ZDEMO_JOB")
  OK: 2 job(s), newest first
    ZDEMO_JOB  10360700  canceled   start 2026-10-28 02:00:05  end 2026-10-28 02:00:09  user DEVUSER
    ZDEMO_JOB  10350100  finished   start 2026-10-27 02:00:04  end 2026-10-27 02:01:12  user DEVUSER

  Job log of ZDEMO_JOB 10360700:
    2026-10-28 02:00:05  S 00 516        Job started
    2026-10-28 02:00:09  A 00 518        Job canceled
```

## Gotchas

- Only the last 200 lines of the log are shown; the header says when lines
  were cut.
- Job data is client-dependent: use `DEV:200` for client 200.
- The read goes through `ZCL_MCP_RUNNER` (BP_JOBLOG_READ) in `$TMP`; that
  is why `allow_write` is needed.

## Related

`GetAppLog`, `ListDumps`, `GetDump`.
