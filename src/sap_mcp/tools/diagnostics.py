from ..adt import diagnostics as diag
from ..adt import feeds
from . import format as fmt
from ._registry import ToolContext, call, require_debug, resolve_system, guard

GROUP = "P"


def register(mcp, ctx: ToolContext, tool) -> None:
    def with_debug(system_name: str, fn):
        system = resolve_system(ctx, system_name)
        if isinstance(system, str):
            return system
        blocked = require_debug(system)
        if blocked:
            return blocked

        def run():
            with ctx.pool.use(system) as session:
                return fn(session)
        return guard(system_name, run)

    @tool("ListDumps", group=GROUP)
    def list_dumps(system: str, user: str = "", error: str = "",
                   program: str = "", since: str = "", max_rows: int = 20) -> str:
        """List recent ABAP short dumps (ST22 runtime errors), newest first: time, user, error id, program, dump id.

        Use when the user reports a crash, runtime error or "dump"; then read
        one with GetDump. Prefer GetAppLog for errors written to an
        application log without dumping, GetJobLog for failed background jobs.
        user/error/program: case-insensitive contains matches. since: a date,
        YYYY-MM-DD (also YYYYMMDD, DD.MM.YYYY, DD/MM/YYYY).
        """
        return call(ctx, system, lambda s: fmt.dumps(diag.list_dumps(
            s, user=user, error=error, program=program, since=since,
            limit=max_rows)))

    @tool("GetDump", group=GROUP)
    def get_dump(system: str, dump_id: str, section: str = "summary") -> str:
        """Read one short dump by dump_id (from ListDumps).

        Use after ListDumps to explain why a program crashed and where.
        section: summary (default: what happened, error analysis, crash
        location, call stack) | source (20 lines before and after the crash
        line, marked >>>>>; GetSource for more) | full (complete text,
        truncated) | meta (attributes and chapter index only).
        """
        return call(ctx, system, lambda s: fmt.dump_detail(
            diag.get_dump(s, dump_id, section)))

    @tool("StartTrace", group=GROUP)
    def start_trace(system: str, object_name: str,
                    object_type: str = "any", process_type: str = "") -> str:
        """Create an ABAP runtime trace request (SAT performance measurement) for one object; its next run is measured.

        Use when the user asks why something is slow or wants a performance
        or SQL profile. Flow: StartTrace("ZDEMO_REPORT", "report") ->
        RunReport/RunClass -> ListTraces -> GetTrace. RunReport(trace=True)
        replaces this tool for one report run. Prefer GetSQLTraceState only to
        check whether an ST05 trace is switched on.

        object_name is REQUIRED: an unrestricted request measures the ADT call
        itself instead of your code (verified on NW 7.58).
        object_type: any (default) | report | transaction | functionmodule |
        url | sharedobjectsarea | sqlservice. An unused request stays and
        measures a later run; cancel it with DeleteTraceRequest.
        Needs allow_debug.
        """
        def run(session):
            result = diag.start_trace(session, object_name,
                                      object_type=object_type,
                                      process_type=process_type)
            if not result["created"]:
                return ("Error: SAP accepted the command but created no trace "
                        "request (this endpoint returns 200 even on failure)")
            ids = ", ".join(r["id"].rsplit("/", 1)[-1] for r in result["created"])
            pending = ", ".join(r["id"].rsplit("/", 1)[-1]
                                for r in result["pending"])
            return (f"OK: trace request created ({ids}).\n"
                    f"→ run RunClass or RunReport, then call ListTraces\n"
                    f"   ({len(result['pending'])} request(s) currently on the system: "
                    f"{pending}. Used requests remain as well; remove them with "
                    f"DeleteTraceRequest once you have read the measurement.)")
        return with_debug(system, run)

    @tool("ListTraces", group=GROUP)
    def list_traces(system: str, max_rows: int = 20) -> str:
        """List recorded ABAP runtime traces (performance measurements): time, title, trace id.

        Use after a traced run to get the trace_id for GetTrace, or to find
        old traces to delete with DeleteTrace."""
        return call(ctx, system,
                    lambda s: fmt.traces(diag.list_traces(s, limit=max_rows)))

    @tool("GetTrace", group=GROUP)
    def get_trace(system: str, trace_id: str, view: str = "hitlist") -> str:
        """Read one runtime trace by trace_id (from ListTraces): where the time went.

        Use to find what is slow in a measured run.
        view="hitlist" (default): time per call, sorted by net time.
        view="db": database accesses per table (count, buffered count, time).
        With default trace settings the program's own Open SQL is merged into
        the `<DB Access from Kernel>` row, so "db" compares totals but cannot
        pinpoint one SELECT.
        """
        def run(session):
            if (view or "").strip().lower() == "db":
                return fmt.db_accesses(diag.db_accesses(session, trace_id))
            return fmt.hitlist(diag.hitlist(session, trace_id))
        return call(ctx, system, run)

    @tool("DeleteTrace", group=GROUP)
    def delete_trace(system: str, trace_id: str) -> str:
        """Delete one recorded runtime trace (measurement) by trace_id.

        Use to clean up traces no longer needed; they take space on the
        system. Prefer DeleteTraceRequest to cancel a pending request that has
        not measured anything yet. Needs allow_debug."""
        def run(session):
            diag.delete_trace(session, trace_id)
            return f"OK: deleted measurement {trace_id.rsplit('/', 1)[-1]}"
        return with_debug(system, run)

    @tool("DeleteTraceRequest", group=GROUP)
    def delete_trace_request(system: str, request_id: str) -> str:
        """Cancel a pending trace request (id as listed by StartTrace) so it does not measure later runs.

        Use when the request is no longer wanted or the measurement was read.
        Recorded measurements stay; delete them with DeleteTrace.
        Needs allow_debug."""
        def run(session):
            diag.delete_trace_request(session, request_id)
            return f"OK: cancelled trace request {request_id.rsplit('/', 1)[-1]}"
        return with_debug(system, run)

    @tool("GetSQLTraceState", group=GROUP)
    def sql_trace_state(system: str) -> str:
        """Show the ST05 trace state: which trace types are switched on, their user/filter, and who switched them on and when.

        Use to detect a forgotten ST05 trace that slows down the whole
        system. Does NOT return trace records (not served over ADT on NW
        7.58); for SQL timing use StartTrace + GetTrace, or open the Fiori
        link this tool returns.
        """
        return call(ctx, system,
                    lambda s: fmt.sql_trace_state(diag.sql_trace_state(s)))

    @tool("SetSQLTrace", group=GROUP)
    def set_sql_trace(system: str, on: bool, user: str = "") -> str:
        """Switch the ST05 SQL trace on (for one user) or off; returns the new trace state and the link to the records.

        Use when the user wants the SQL statements a transaction or app
        really sends (Fiori app, SAP GUI transaction, RFC), which StartTrace
        cannot reach. Switch it off again right after: a running ST05 trace
        slows down the application server. Prefer StartTrace + GetTrace for
        one ABAP program run from here. Needs allow_debug.
        user: whose statements to record; empty = the logged-on user.
        The records are read in the Fiori app the reply links (not over ADT).
        """
        return with_debug(system, lambda s: fmt.sql_trace_state(
            diag.set_sql_trace(s, on, user), switched=True))

    @tool("ReadFeed", group=GROUP)
    def read_feed(system: str, feed: str = "", since: str = "",
                  user: str = "", text: str = "", max_rows: int = 30,
                  entry: int = 0) -> str:
        """Read an ABAP feed of the system, newest first: SAP Gateway error log, ABAP system messages, URI creation errors, event enablement errors and the other feeds Eclipse's Feed Reader offers. Empty feed lists the feeds available.

        Use when an OData or Fiori call fails ("check the gateway log",
        /IWFND/ERROR_LOG), or to read system messages. Prefer ListDumps and
        GetDump for short dumps, GetAppLog for SLG1.
        feed: alias (gateway_log, system_messages, uri_errors, event_log,
        atc, contract_violations) or part of the feed title.
        since: date YYYY-MM-DD. user/text: contains filters on the author
        and on title or text. entry=N returns the N-th listed entry in full.
        """
        def run(s):
            available = feeds.catalog(s)
            if not feed.strip():
                return fmt.feed_catalog(available, feeds.alias_of)
            match = feeds.find(available, feed)
            if match is None:
                return (f"Error: unknown feed {feed!r}. Aliases: "
                        f"{', '.join(sorted(feeds.ALIASES))}. Available: "
                        + "; ".join(f["title"] for f in available))
            rows = feeds.entries(s, match["href"])
            day = diag.parse_date(since, "since")
            rows = [r for r in rows
                    if (not user or user.lower() in r["author"].lower())
                    and (not text or text.lower() in
                         (r["title"] + " " + r["summary"]).lower())
                    and r["date"][:10].replace("-", "") >= day]
            rows.sort(key=lambda r: r["date"], reverse=True)
            return fmt.feed_entries(match["title"], rows, max(1, int(max_rows)),
                                    entry, diag.html_to_text)
        return call(ctx, system, run)
