from ..adt import diagnostics as diag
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
        """Most recent short dumps on the system (equivalent to ST22).

        user/error/program are case-insensitive CONTAINS matches; since is a
        date, YYYY-MM-DD (also YYYYMMDD, DD.MM.YYYY, DD/MM/YYYY). Filtering runs on the MCP server side
        because SAP ignores the $filter parameter of this endpoint and always
        returns the full list.
        """
        return call(ctx, system, lambda s: fmt.dumps(diag.list_dumps(
            s, user=user, error=error, program=program, since=since,
            limit=max_rows)))

    @tool("GetDump", group=GROUP)
    def get_dump(system: str, dump_id: str, section: str = "summary") -> str:
        """Content of one short dump. Get dump_id from ListDumps.

        section: summary (default: what happened, error analysis, where it
        stopped, call stack) | source (the 20 lines before and after the
        crash line, marked >>>>>; use GetSource for more) |
        full (complete text, truncated) | meta (attributes and the chapter
        index only).
        """
        return call(ctx, system, lambda s: fmt.dump_detail(
            diag.get_dump(s, dump_id, section)))

    @tool("StartTrace", group=GROUP)
    def start_trace(system: str, object_name: str,
                    object_type: str = "any", process_type: str = "") -> str:
        """Create a measurement (trace) request restricted to one specific object.

        object_name is REQUIRED: an unrestricted trace request immediately
        captures the very call that created it, and returns figures for the
        ADT machinery instead of your code, while still looking genuine.
        Verified on NW 758.

        object_type: any (default) | report | transaction | functionmodule |
        url | sharedobjectsarea | sqlservice.

        Sequence: StartTrace('ZPG_X', 'report') -> RunReport -> ListTraces ->
        GetTrace. An unused request stays on the system and will measure a
        later run; remove it with DeleteTraceRequest if you change your mind.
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
        """Recorded performance measurements (traces)."""
        return call(ctx, system,
                    lambda s: fmt.traces(diag.list_traces(s, limit=max_rows)))

    @tool("GetTrace", group=GROUP)
    def get_trace(system: str, trace_id: str, view: str = "hitlist") -> str:
        """Content of one measurement. Get trace_id from ListTraces.

        view='hitlist' (default) returns the time profile per call, sorted by
        descending net time. This is where you see what is slow.

        view='db' returns database accesses per table: count, buffered count,
        time. VERIFIED caveat: with the default trace parameters, the
        program's own Open SQL is merged into the `<DB Access from Kernel>`
        row, so this table is useful for comparing total time but cannot yet
        pinpoint which SELECT statement in your code is responsible.
        """
        def run(session):
            if (view or "").strip().lower() == "db":
                return fmt.db_accesses(diag.db_accesses(session, trace_id))
            return fmt.hitlist(diag.hitlist(session, trace_id))
        return call(ctx, system, run)

    @tool("DeleteTrace", group=GROUP)
    def delete_trace(system: str, trace_id: str) -> str:
        """Delete one measurement. Accumulated traces take up space on the system."""
        def run(session):
            diag.delete_trace(session, trace_id)
            return f"OK: deleted measurement {trace_id.rsplit('/', 1)[-1]}"
        return with_debug(system, run)

    @tool("DeleteTraceRequest", group=GROUP)
    def delete_trace_request(system: str, request_id: str) -> str:
        """Cancel a trace request (id as listed by StartTrace). Measurements
        already recorded are not deleted."""
        def run(session):
            diag.delete_trace_request(session, request_id)
            return f"OK: cancelled trace request {request_id.rsplit('/', 1)[-1]}"
        return with_debug(system, run)

    @tool("GetSQLTraceState", group=GROUP)
    def sql_trace_state(system: str) -> str:
        """ST05 trace state: which trace types are on, who they filter on, who enabled them.

        Use it to detect a trace that was forgotten in the on state: it slows
        down the whole system without any visible sign from outside. Trace
        records are NOT served over ADT REST on NetWeaver 758; to see the
        actual SQL statements use StartTrace + GetTrace, or open the Fiori
        link this tool returns.
        """
        return call(ctx, system,
                    lambda s: fmt.sql_trace_state(diag.sql_trace_state(s)))
