from ..adt import debugger as dbg
from ..adt import execute, runner
from ..adt import cua as cua_mod
from ..adt import ddic as ddic_mod
from ..adt import logs as logs_mod
from ..adt import screen as screen_mod
from ..adt import sform as sform_mod
from ..adt import source as source_mod
from ..config.safety import check_write
from ..adt import uri as uri_mod
import re

from ..adt.debug_session import DebugManager
from ..transport.debug_pool import DebugSessionPool
from ..transport.errors import AdtError
from . import format as fmt
from ._registry import (ToolContext, guard, require_debug, require_write,
                        resolve_system)

GROUP = "D"

_ROWS = re.compile(r"^(.+)\[(\d+):(\d+)\](.*)$")
_MAX_ROWS = 100


def _expand_rows(names: list[str]) -> list[str]:
    out = []
    for name in names or []:
        m = _ROWS.match((name or "").strip())
        if not m:
            out.append(name)
            continue
        first, last = int(m.group(2)), int(m.group(3))
        last = min(last, first + _MAX_ROWS - 1)
        out.extend(f"{m.group(1)}[{i}]{m.group(4)}"
                   for i in range(first, last + 1))
    return out


WAIT_AFTER_RELEASE = 10.0


def register(mcp, ctx: ToolContext, tool,
             debug_pool: DebugSessionPool | None = None) -> DebugManager:
    manager = DebugManager(debug_pool or DebugSessionPool())

    def with_system(system_name: str, fn):
        system = resolve_system(ctx, system_name)
        if isinstance(system, str):
            return system
        blocked = require_debug(system)
        if blocked:
            return blocked
        return guard(system_name, lambda: fn(system))

    def in_session(system_name: str, fn):
        def run(system):
            missing = manager.require_attached(system)
            if missing:
                return missing
            return manager.run_attached(system, fn)
        return with_system(system_name, run)

    def execute_in_background(system_name: str, system, label: str, work):
        outcome = manager.run_and_wait(
            system, lambda s: guard(system_name, lambda: work(s)))
        return fmt.run_outcome(outcome, label)

    @tool("SetBreakpoint", group=GROUP)
    def set_breakpoint(system: str, object_type: str = "", name: str = "",
                       line: int = 0, statement: str = "", occurrence: int = 1,
                       condition: str = "", kind: str = "line",
                       exception: str = "", msg_id: str = "", msg_no: str = "",
                       msg_type: str = "", include: str = "",
                       parent: str = "") -> str:
        """Set an external debugger breakpoint; returns its id and the resolved line. Previously set breakpoints stay active.

        Use to start debugging: SetBreakpoint -> DebuggerListen -> RunReport /
        RunClass / RunUnitTests -> DebuggerPoll -> DebuggerAttach. Prefer
        DebuggerSetWatchpoint when the line is unknown but the variable is.
        Needs allow_debug.

        kind="line" (default): stop at a line of object_type/name. The line
        must be an EXECUTABLE statement (SAP rejects DATA/TYPES/METHODS):
          line=55              — line number, if you know it for sure
          statement="SELECT"   — the server finds the line containing this
                                 text (ignoring comments) and reports the
                                 line number
          occurrence=2         — the 2nd occurrence instead of the first
          condition="lv_x > 3" — stop only when the condition is true
          include="implementations" — local class / RAP handler (CLAS)
          parent="SDTX"        — function group of a FUNC (empty: looked up
                                 automatically)

        No object needed, stop ANYWHERE in the run:
          kind="statement", statement="AUTHORITY-CHECK" (or "COMMIT WORK",
                            "CALL FUNCTION", "SELECT"...) — every statement of that type
          kind="exception", exception="CX_SY_ZERODIVIDE" — when the exception is RAISEd
          kind="message", msg_id="00", msg_no="001", msg_type="E" — when
                            that MESSAGE is sent (empty msg_no = any number)
        """
        def run(sys_obj):
            spec = _breakpoint_spec(sys_obj, object_type, name, line,
                                    statement, occurrence, kind, exception,
                                    msg_id, msg_no, msg_type, include, parent)
            resolved = spec.pop("resolved", "")
            if condition.strip():
                spec["condition"] = condition.strip()
            specs = manager.breakpoint_specs(sys_obj) + [spec]
            rows = manager.run_control(
                sys_obj, lambda s: dbg.set_breakpoints(s, specs))
            by_client = {r["client"]: r for r in rows if r["client"]}
            ordered = ([by_client.get(str(i), {}) for i in range(len(specs))]
                       if by_client else rows)
            manager.remember_breakpoints(
                sys_obj, [r.get("id", "") for r in ordered], specs)
            new = [ordered[-1]] if ordered[-1] else rows[-1:]
            others = (f"\n({len(specs) - 1} previously set breakpoint(s) still active)"
                      if len(specs) > 1 else "")
            return fmt.breakpoints(new) + resolved + others
        return with_system(system, run)

    def _breakpoint_spec(sys_obj, object_type, name, line, statement,
                         occurrence, kind, exception, msg_id, msg_no,
                         msg_type, include, parent) -> dict:
        what = (kind or "line").strip().lower()
        if what == "statement":
            return {"kind": "statement", "statement": statement}
        if what == "exception":
            return {"kind": "exception", "exception": exception}
        if what == "message":
            return {"kind": "message", "msg_id": msg_id, "msg_no": msg_no,
                    "msg_type": msg_type}
        if what != "line":
            raise ValueError(f"invalid kind: {kind!r} "
                             f"(line/statement/exception/message)")
        if not (object_type.strip() and name.strip()):
            raise ValueError("kind='line' requires object_type and name")
        group = parent.strip() or None
        if uri_mod.kind(object_type).code == "FUNC" and not group:
            group = manager.run_control(
                sys_obj, lambda s: source_mod.function_group_of(s, name))
        inc = include.strip() or None
        target_line, resolved = int(line), ""
        if statement.strip():
            text = manager.run_control(
                sys_obj, lambda s: source_mod.get_source(
                    s, object_type, name, group, inc))
            target_line, _ = source_mod.locate(text, statement, occurrence)
            hit = text.split("\n")[target_line - 1].strip()
            resolved = (f"\nmatched {statement!r} at line {target_line}: "
                        f"{hit[:70]}")
        if target_line < 1:
            raise ValueError(
                "line must be >= 1, or pass statement so the server can find the line")
        if inc and uri_mod.kind(object_type).code == "CLAS":
            target = uri_mod.class_include_path(name, inc)
        else:
            target = uri_mod.root_path(object_type, name, group) + "/source/main"
        return {"kind": "line", "uri": target, "line": target_line,
                "resolved": resolved}

    @tool("DeleteBreakpoint", group=GROUP)
    def delete_breakpoint(system: str, breakpoint_id: str) -> str:
        """Delete a breakpoint by the id SetBreakpoint returned, or every breakpoint this server set with breakpoint_id="*".

        Use when debugging is finished, a breakpoint fires too often (inside a
        loop) or sits on the wrong line. Only ids set by this server are
        accepted. An attached session still stops at the old breakpoints until
        DebuggerDetach."""
        def run(sys_obj):
            known = manager.breakpoint_ids(sys_obj)
            wanted = known if breakpoint_id.strip() == "*" else [breakpoint_id.strip()]
            unknown = [i for i in wanted if i not in known]
            if unknown:
                return (f"Error: breakpoint id {unknown[0][:80]!r} not found on system "
                        f"{sys_obj.name}. Breakpoints set by this server: "
                        f"{', '.join(known) or '(none)'}")
            for ident in wanted:
                manager.run_control(
                    sys_obj, lambda s, i=ident: dbg.delete_breakpoint(s, i))
                manager.forget_breakpoint(sys_obj, ident)
            if breakpoint_id.strip() == "*":
                return f"OK: deleted {len(wanted)} breakpoints"
            return f"OK: deleted breakpoint {breakpoint_id[:60]}"
        return with_system(system, run)

    @tool("DebuggerListen", group=GROUP)
    def debugger_listen(system: str, seconds: int = 0) -> str:
        """Start a background listener that waits for code to stop at a breakpoint; returns immediately.

        Use right after SetBreakpoint and BEFORE running the code with
        RunReport, RunClass or RunUnitTests: without a waiting listener
        breakpoints do not fire. Then call DebuggerPoll.
        seconds=0 (default) uses the system's `debug_listen_seconds`.
        """
        def run(sys_obj):
            wait = int(seconds) or int(sys_obj.debug_listen_seconds)
            failed = manager.start_listen(sys_obj, seconds=wait)
            if failed:
                return failed
            return (f"OK: waiting for a debuggee on system {sys_obj.name} "
                    f"(up to {wait}s).\n"
                    f"→ run code with RunClass, then call DebuggerPoll")
        return with_system(system, run)

    @tool("DebuggerPoll", group=GROUP)
    def debugger_poll(system: str) -> str:
        """Debug session state of a system (idle, listening, caught, attached, timeout, error), where the code is stopped, and the output of a finished background run.

        Use after running code under a listener to see whether a breakpoint
        was hit (caught -> DebuggerAttach), or when a run tool said it is
        still running in the background."""
        return with_system(system, lambda s: fmt.debug_state(manager.poll(s)))

    @tool("DebuggerStopListener", group=GROUP)
    def debugger_stop_listener(system: str) -> str:
        """Stop the background debug listener without releasing a debuggee that is already attached.

        Use when a listener was started by mistake or DebuggerListen says one
        is already running. Prefer DebuggerDetach to end a whole debug session
        and get the run result."""
        def run(sys_obj):
            manager.stop(sys_obj)
            return f"OK: stopped the listener on system {sys_obj.name}"
        return with_system(system, run)

    @tool("DebuggerAttach", group=GROUP)
    def debugger_attach(system: str) -> str:
        """Attach the debugger to code stopped at a breakpoint so its stack and variables can be read and it can be stepped; returns the stop position.

        Use when DebuggerPoll shows state caught, or a run tool answered
        "Stopped at breakpoint"."""
        def run(sys_obj):
            failed = manager.attach(sys_obj)
            if failed:
                return failed
            return fmt.debug_state(manager.poll(sys_obj))
        return with_system(system, run)

    @tool("DebuggerDetach", group=GROUP)
    def debugger_detach(system: str) -> str:
        """End the debug session: release the stopped code to run to the end, clear the session state, and return the run's output if it finishes in time.

        Use to finish every debug session, when the user says continue / let
        it finish / stop debugging, or a run tool reports the system is
        stopped at a debuggee. This is the only way to get the output of a
        RunReport/RunClass that stopped at a breakpoint.
        """
        def run(sys_obj):
            had = manager.release(sys_obj)
            out = manager.take_run_output(sys_obj, wait=WAIT_AFTER_RELEASE if had else 0)
            done = (f"OK: released the debuggee on system {sys_obj.name}" if had else
                    f"OK: nothing to detach on system {sys_obj.name} "
                    f"(no debuggee was caught or attached)")
            if out:
                return f"{done}\n\nRun output:\n{out}"
            if manager.is_running(sys_obj):
                return f"{done}\n(code is still finishing; use DebuggerPoll to get the result)"
            return done
        return with_system(system, run)

    @tool("DebuggerGetStack", group=GROUP)
    def debugger_get_stack(system: str) -> str:
        """ABAP call stack where the debugged code is stopped: program, line and event/method per frame.

        Use after DebuggerAttach or DebuggerStep when the user asks where
        execution is, who called this, or how the code got here."""
        return in_session(system, lambda s: fmt.debug_stack(dbg.get_stack(s)))

    @tool("DebuggerGetVariables", group=GROUP)
    def debugger_get_variables(system: str, names: list[str]) -> str:
        """Read values of named variables where the debugged code is stopped: scalars, structure fields, object attributes, internal table size and rows.

        Use after DebuggerAttach when the user asks what a variable holds,
        why a condition is false or what a table contains. Names are required
        (there is no "list all"), e.g. ['LV_TOTAL', 'LS_ROW-BUKRS',
        'LT_TAB[1]', 'ME->MV_X']. Internal tables: 'LT_TAB' gives row count,
        'LT_TAB[1:20]' rows 1-20 (max 100), 'LT_TAB[3]-BUKRS' one cell."""
        return in_session(
            system, lambda s: fmt.debug_variables(
                dbg.get_variables(s, _expand_rows(names))))

    @tool("DebuggerSetValue", group=GROUP)
    def debugger_set_value(system: str, variable: str, value: str) -> str:
        """Change a variable's value where the debugged code is stopped; execution continues with the new value.

        Use to test a branch without changing code, force a condition, or
        skip past bad data. E.g. variable='LV_TOTAL', value='99'."""
        def run(session):
            got = dbg.set_variable(session, variable, value)
            return f"OK: {variable.upper()} = {got or value}"
        return in_session(system, run)

    @tool("DebuggerSetWatchpoint", group=GROUP)
    def debugger_set_watchpoint(system: str, variable: str,
                                condition: str = "") -> str:
        """Set a watchpoint in the attached debug session: stop when a variable changes value, optionally only when condition is true (e.g. 'LV_X > 10').

        Use when the user asks where a variable gets changed and the line is
        unknown. Set it AFTER DebuggerAttach, then DebuggerStep('stepContinue').
        Releasing the debuggee removes it. Prefer SetBreakpoint when the line
        is known."""
        def run(session):
            rows = dbg.set_watchpoint(session, variable, condition)
            return "\n".join(
                f"watchpoint {r['id']}: {r['variable']} ({r['procedure']})"
                + (f" when {r['condition']}" if r["condition"] else "")
                + f"  current = {r['current'] or '-'}" for r in rows)
        return in_session(system, run)

    @tool("DebuggerStep", group=GROUP)
    def debugger_step(system: str, step_type: str = "stepOver",
                      target_uri: str = "") -> str:
        """Move the debugged code forward and return the line where it stopped next.

        Use after DebuggerAttach to step through code, follow a call, leave a
        method or continue to the next breakpoint/watchpoint.
        step_type: stepInto | stepOver (default) | stepReturn | stepContinue |
        stepRunToLine / stepJumpToLine (target_uri = the target position).
        If the program ends, returns its output. DebuggerGetStack shows the
        full call stack."""
        def step(sys_obj):
            missing = manager.require_attached(sys_obj)
            if missing:
                return missing

            def run(session):
                dbg.step(session, step_type, target_uri)
                stack = fmt.debug_stack(dbg.get_stack(session)).splitlines()
                return stack[0] if stack else "(could not read the position)"
            try:
                return manager.run_attached(sys_obj, run)
            except AdtError:
                text = manager.take_run_output(sys_obj, wait=5)
                if not text and manager.is_running(sys_obj):
                    raise
                manager.release(sys_obj)
                return ("The program has finished; there are no more stops.\n"
                        f"Run output:\n{text or '(no output)'}")
        return with_system(system, step)

    @tool("RunClass", group=GROUP)
    def run_class(system: str, name: str) -> str:
        """Run a global class that implements IF_OO_ADT_CLASSRUN (its main method) and return the console output, like F9 in Eclipse.

        Use to execute test or helper code written as a class. Prefer
        RunReport for reports with a selection screen, RunUnitTests for ABAP
        Unit test classes. Needs allow_debug.
        """
        def run(sys_obj):
            limit = manager.exec_timeout(sys_obj)
            return execute_in_background(
                system, sys_obj, "RunClass",
                lambda s: execute.run_class(s, name, timeout=limit)
                or "(class finished with no output)")
        return with_system(system, run)

    @tool("RunHttp", group=GROUP)
    def run_http(system: str, method: str, path: str, body: str = "",
                 content_type: str = "", accept: str = "*/*",
                 headers: dict[str, str] | None = None,
                 max_chars: int = execute.HTTP_BODY_LIMIT) -> str:
        """Send one HTTP request to the system (OData V2/V4 service, RAP action, ICF service) and return "HTTP <status> <type>" and the body.

        Use to test a published service end to end, read an OData response
        or $metadata, or reach code only an HTTP request runs (RAP
        determinations, validations, actions). Runs in the background like
        RunClass: a breakpoint in the code stops it, then DebuggerAttach.
        Anything but GET changes real data: ask the user first.
        Needs allow_debug and an HTTP connection (not RFC).

        path: a path on the system with its query, e.g.
        /sap/opu/odata/sap/ZDEMO_SRV/Items?$top=5&$format=json, or a RAP
        action: POST /sap/opu/odata4/sap/<srvb>/srvd/sap/<srvd>/0001/<Set>(<key>)/SAP__self.<Action>
        with body="{}", content_type="application/json", headers={"If-Match": "*"}.
        sap-client is added; the CSRF token is fetched from the service.
        The body is cut at max_chars (e.g. 60000 for a whole $metadata).
        """
        def run(sys_obj):
            limit = manager.exec_timeout(sys_obj)
            return execute_in_background(
                system, sys_obj, "RunHttp",
                lambda s: execute.run_http(s, method, path, body,
                                           content_type, accept, headers,
                                           timeout=limit, max_chars=max_chars))
        return with_system(system, run)

    @tool("RunReport", group=GROUP)
    def run_report(system: str, name: str, parameters: dict | None = None,
                   variant: str = "",
                   max_rows: int = runner.DEFAULT_MAX_ROWS,
                   trace: bool = False) -> str:
        """Run an executable ABAP report with selection-screen values or a variant; returns the ALV data or the classic WRITE list (first max_rows lines).

        Use when the user wants a report's output, or to debug a report: it is
        the ONLY way, since breakpoints do not catch SE38 dialog sessions.
        Prefer RunClass for IF_OO_ADT_CLASSRUN classes, RunQuery or
        GetTableContents to read table data directly.

        parameters: {"S_BUKRS": "1000"} or {"S_BUKRS": ["1000", "2000"]} for a
        range; a value with * or + is a pattern ({"S_MATNR": "TG1*"}). Do not
        combine parameters with variant. Error messages (type E/A) come back
        as errors; status messages (type S) are lost.
        trace=True measures exactly this run; then ListTraces + GetTrace.
        WRITES to SAP: rewrites the comment-only helper program
        ZMCP_RUNNER_ARGS in $TMP before each run (installs ZCL_MCP_RUNNER if
        missing), so needs allow_write and allow_debug.
        """
        def run(sys_obj):
            blocked = require_write(sys_obj)
            if blocked:
                return blocked
            limit = manager.exec_timeout(sys_obj)
            return execute_in_background(
                system, sys_obj, "RunReport",
                lambda s: fmt.report_result(runner.run_report(
                    s, name, parameters, variant, max_rows, timeout=limit,
                    trace=trace)))
        return with_system(system, run)

    @tool("GetScreen", group=GROUP)
    def get_screen(system: str, program: str, dynnr: str = "",
                   as_json: bool = False) -> str:
        """Read a classic dynpro screen (SE51) of a program: layout drawn as a character grid at real line/column, element list (name, position, length, input/output), table controls and flow logic. Empty dynnr lists the program's screens.

        Use to understand a screen, or before changing it with
        CreateScreen(replace=True). Prefer GetGuiStatus for its toolbar and
        function keys.
        as_json=True returns SAP's raw attributes ({header, raw_containers,
        raw_fields, flow_logic}) to edit and pass straight to CreateScreen,
        also for element types CreateScreen does not support natively.
        Needs allow_write and allow_debug (reads via a helper class in $TMP)."""
        def run(sys_obj):
            blocked = require_write(sys_obj)
            if blocked:
                return blocked
            with ctx.pool.use(sys_obj) as s:
                if not dynnr.strip():
                    rows = screen_mod.list_screens(s, program)
                    if not rows:
                        if not screen_mod.program_exists(s, program):
                            return f"Error: program {program.strip().upper()} not found"
                        return f"OK: {program.upper()} exists but has no screens."
                    return "\n".join([f"Screens of {program.upper()}:"] +
                                     [f"  {r[0]}  type {r[1] or 'N'}" for r in rows])
                read = screen_mod.read(s, program, dynnr)
                if as_json:
                    import json
                    return json.dumps(screen_mod.to_json(read),
                                      ensure_ascii=False, indent=1)
                return screen_mod.render(read)
        return with_system(system, run)

    @tool("CreateScreen", group=GROUP)
    def create_screen(system: str, spec: dict, transport: str = "",
                      replace: bool = False) -> str:
        """Create or overwrite a classic dynpro screen (SE51) of an existing program from a JSON spec, then read it back and draw it.

        Use for a new screen, or with replace=True to change layout or flow
        logic (read it with GetScreen first). Prefer CreateGuiStatus for the
        screen's toolbar and title.

        spec = {program, screen: "0100", description, lines: 20, columns: 100,
          okcode: "OK_CODE",
          elements: [{type: text|input|output|checkbox|button|dropdown|icon|
                      frame, name, line, column, text?, length?,
                      format?: CHAR|NUMC|DATS|..., dict?: true if the name is
                      TABLE-FIELD in the DDIC, required?,
                      fcode? (button; checkbox/dropdown: triggers PAI on change),
                      icon?: "ICON_DISPLAY" (button), visible_length?
                      (dropdown/icon), height? (frame — surrounding box)}],
          radio_groups: [{line, column, fcode?, buttons: [{name, text}]}]
                       (stacked vertically; each name is a CHAR1 variable in the program),
          raw_containers / raw_fields: [{TYPE, NAME, LINE, COLUMN, ...}]
                       raw RPY_DYCATT / RPY_DYFATC attributes, taken from
                       GetScreen(as_json=True) — for any element type,
          table_controls: [{name, line, column, length, height, title?,
                            selection_field?, columns: [{name, heading,
                            length, format?, dict?, input?: true}]}],
          tabstrips: [{name, line, column, length, height, area,
                       tabs: [{name, text, fcode}]}]   (area = the subscreen
                       area inside; each tab is a subscreen of type I),
          subscreens: [{name, line, column, length, height}],
          custom_controls: [{name, line, column, length, height}] (container
                       for OOP ALV: cl_gui_custom_container( container_name ) ),
          type: "N" normal | "I" subscreen | "M" popup,
          flow_logic: "PROCESS BEFORE OUTPUT. MODULE status_0100. ..."
            (multi-line, as in SE51)}

        Fields must be global variables of the program (declared beforehand,
        program activated); a table control needs CONTROLS <tc> TYPE TABLEVIEW
        USING SCREEN <nr> and LOOP ... WITH CONTROL <tc> in PBO, plus a LOOP in PAI.
        Without replace nothing is overwritten (SAP reports ALREADY_EXISTS); a
        new screen that fails to generate is removed automatically.
        Needs allow_write and allow_debug, the program's package in
        write_packages, and transport for a non-local package."""
        def run(sys_obj):
            blocked = require_write(sys_obj)
            if blocked:
                return blocked
            with ctx.pool.use(sys_obj) as s:
                langs = ddic_mod._languages(s)
                built = screen_mod.build(spec or {}, langs[-1])
                prog = built["header"]["PROGRAM"]
                package = source_mod.object_package(s, "PROG", prog)
                if not package:
                    return f"Error: program {prog} not found (create it first)"
                gate = check_write(sys_obj, package, prog, transport or None,
                                   enforce_transport=True)
                if gate:
                    return gate
                missing = screen_mod.undeclared_fields(s, built)
                if missing:
                    return (f"Error: screen field(s) not declared in program {prog} or its "
                            f"includes: {', '.join(missing)}. Declare them as global data "
                            f"(DATA/PARAMETERS/TABLES) and activate {prog} first; nothing "
                            f"was created. (Checked by scanning the source; fields with "
                            f"dict: true are not checked.)")
                screen_mod.insert(s, built, transport, replace=replace)
                drawn = screen_mod.render(screen_mod.read(
                    s, prog, built["header"]["SCREEN"]))
                verb = "overwrote" if replace else "created"
                return (f"OK: {verb} screen {prog} "
                        f"{built['header']['SCREEN']}\n\n{drawn}")
        return with_system(system, run)

    @tool("GetGuiStatus", group=GROUP)
    def get_gui_status(system: str, program: str, status: str = "") -> str:
        """Read a program's GUI statuses and title bars (SE41): application toolbar, F3/Shift+F3/F12 keys, other function keys, menus, active function codes. Empty status = all statuses.

        Use to see which buttons and function codes a screen offers, or
        before CreateGuiStatus(replace=True). Prefer GetScreen for the screen
        layout. Needs allow_write and allow_debug (reads via a helper class)."""
        def run(sys_obj):
            blocked = require_write(sys_obj)
            if blocked:
                return blocked
            with ctx.pool.use(sys_obj) as s:
                return cua_mod.render(cua_mod.read(s, program), program, status)
        return with_system(system, run)

    @tool("CreateGuiStatus", group=GROUP)
    def create_gui_status(system: str, program: str, spec: dict,
                          transport: str = "", replace: bool = False) -> str:
        """Add or replace a GUI status (application toolbar, function keys, menu) and optional title bar of an existing program (SE41), then read it back.

        Use when a new screen needs its toolbar and title, or the user wants
        to add or change buttons. Prefer CreateScreen for the screen layout.

        spec = {status: "STATUS_0100", description?,
          back?: "BACK", exit?: "EXIT", cancel?: "CANCEL", save?: "SAVE"
            (fcodes for F3 / Shift+F3 / F12 / Ctrl+S; "" to drop that key),
          buttons: [{fcode, text, icon?: "ICON_REFRESH"}] (application toolbar),
          menu?: "Edit", title_code?: "0100", title?: "Screen title"}
        Exit/Cancel are type E: handle them with MODULE ... AT EXIT-COMMAND.
        Use in PBO: SET PF-STATUS 'STATUS_0100'. SET TITLEBAR '0100'.
        Toolbar buttons get free function keys automatically (F5–F9, Shift/Ctrl+F...).
        An existing status is an error unless replace=True (replaces that status entirely).
        Needs allow_write and allow_debug, the program's package in
        write_packages, and transport for a non-local package."""
        def run(sys_obj):
            blocked = require_write(sys_obj)
            if blocked:
                return blocked
            with ctx.pool.use(sys_obj) as s:
                prog = cua_mod._prog(program)
                package = source_mod.object_package(s, "PROG", prog)
                if not package:
                    return f"Error: program {prog} not found (create it first)"
                gate = check_write(sys_obj, package, prog, transport or None,
                                   enforce_transport=True)
                if gate:
                    return gate
                icons = cua_mod.icon_ids(
                    s, [b.get("icon", "") for b in (spec or {}).get("buttons") or []])
                base = cua_mod.read(s, prog)
                if replace:
                    base = cua_mod.drop_status(base, (spec or {}).get("status"))
                merged = cua_mod.add_status(base, spec or {}, icons)
                cua_mod.write(s, prog, merged)
                return (f"OK: {'replaced' if replace else 'added'} status "
                        f"{spec.get('status', '').upper()} "
                        f"for {prog}\n\n" + cua_mod.render(
                            cua_mod.read(s, prog), prog, spec.get("status", "")))
        return with_system(system, run)

    @tool("GetSmartForm", group=GROUP)
    def get_smart_form(system: str, name: str, as_xml: bool = False) -> str:
        """Read a Smart Form (SMARTFORMS): form interface, global data, each page drawn as a character grid at real coordinates (1 column = 0.5 cm, 1 line = 1 cm), and each window's node tree (texts, tables/loops/templates, events, graphics, conditions).

        Use to understand a form's layout, texts or logic, or before changing
        it with WriteSmartForm. as_xml=True returns the raw XML (SMARTFORMS
        download format) to copy exact snippets for WriteSmartForm(edits=...).
        Reads the active version in the logon language: for a form maintained
        in Japanese call with 'SYS:JA'. Needs allow_write and allow_debug
        (reads via a helper class)."""
        def run(sys_obj):
            blocked = require_write(sys_obj)
            if blocked:
                return blocked
            with ctx.pool.use(sys_obj) as s:
                data = sform_mod.read_xml(s, name)
                if as_xml:
                    return data.decode("utf-8")
                return sform_mod.render(sform_mod.parse(data))
        return with_system(system, run)

    @tool("WriteSmartForm", group=GROUP)
    def write_smart_form(system: str, name: str, edits: list[dict] | None = None,
                         source: str = "", xml: str = "", package: str = "",
                         transport: str = "", replace: bool = False) -> str:
        """Change or create a Smart Form from its XML, save it active, generate it, then read it back and draw it.

        Use to change a form's texts or layout, or to create a new form by
        copying an existing one (preferred over writing XML from scratch:
        many internal ids). Read it first with GetSmartForm.

        Base XML, first match wins: xml (verbatim) -> source (another form,
        renamed automatically) -> the form `name` itself. Then edits apply:
        [{old, new}] replaces text in the XML; each old must be present and
        EVERY match is replaced (text sits in both TEXT and T_TEXT). Copy old
        character-exact from GetSmartForm(as_xml=True), e.g.
          edits=[{old: "<TDLINE>Email :</TDLINE>", new: "<TDLINE>E-mail :</TDLINE>"}]
        Existing form: replace=True is required and the package stays. New
        form: package is required. On check errors nothing is saved and the
        errors are returned. Writes in the language recorded in the XML
        (sf:language); the logon language must match.
        Needs allow_write and allow_debug, a Z/Y name, the package in
        write_packages, and transport for a non-local package."""
        def run(sys_obj):
            blocked = require_write(sys_obj)
            if blocked:
                return blocked
            form = sform_mod.check_name(name)
            with ctx.pool.use(sys_obj) as s:
                base = sform_mod.check_name(source) if source.strip() else form
                data = xml.encode("utf-8") if xml.strip() else sform_mod.read_xml(s, base)
                if base != form:
                    data = sform_mod.rename(data, base, form)
                data, notes = sform_mod.apply_edits(data, edits)
                lang = sform_mod.language(data).upper()
                login = (sys_obj.language or "EN").upper()
                if lang and lang != login:
                    return (f"Error: the XML is in language {lang} but the logon language is "
                            f"{login}; call again with system '{system.split(':')[0]}:{lang}'")
                current = sform_mod.package(s, form)
                wanted = package.strip().upper()
                if current and not replace:
                    return (f"Error: {form} already exists (package {current}); "
                            f"pass replace=True to overwrite")
                if current and wanted and wanted != current:
                    return (f"Error: {form} belongs to package {current}; the "
                            f"package cannot be changed through this tool")
                pkg = current or wanted
                if not pkg:
                    return f"Error: {form} is a new form; package is required"
                gate = check_write(sys_obj, pkg, form, transport or None,
                                   enforce_transport=True)
                if gate:
                    return gate
                done = sform_mod.write_xml(s, form, data, pkg, transport,
                                           replace=bool(current))
                lines = [f"OK: {'overwrote' if current else 'created'} {form} "
                         f"(package {pkg}"
                         f"{', transport ' + done['transport'] if done['transport'] else ''})"
                         f", active, function module {done['fm'] or '?'}"]
                lines += notes + [f"warning: {m}" for m in done["messages"]]
                drawn = sform_mod.render(sform_mod.parse(sform_mod.read_xml(s, form)))
                return "\n".join(lines) + "\n\n" + drawn
        return with_system(system, run)

    @tool("GetAppLog", group=GROUP)
    def get_app_log(system: str, object: str = "", subobject: str = "",
                    external_id: str = "", user: str = "", date_from: str = "",
                    date_to: str = "", lognumber: str = "", max_logs: int = 10,
                    problems_only: bool = False) -> str:
        """Read application logs (SLG1), newest first, each with its messages (type E/W/I/S/A, message id and number, text; up to 100 per log).

        Use when an error left no short dump but was written to a log:
        background processing, interfaces, IDocs, workflows, APIs, or "check
        SLG1". Prefer ListDumps for runtime errors that dumped, GetJobLog for
        background job logs (SM37).
        Filters, all optional and combined with AND; '*' allowed in object,
        subobject, external_id, user:
          object="ZDEMO", subobject="IMPORT"  log object / subobject (SLG0)
          external_id="4500001234"            external number, e.g. a document
          user="DEVUSER", date_from="2026-10-28", date_to="20261028"
          lognumber="12345678"                one log (leading zeros optional)
          max_logs=10 (max 50)
          problems_only=True                  only logs with E/A/X/W messages
        Without filters the newest logs of the whole client are returned.
        Needs allow_write and allow_debug (reads via a helper class in $TMP)."""
        def run(sys_obj):
            blocked = require_write(sys_obj)
            if blocked:
                return blocked
            with ctx.pool.use(sys_obj) as s:
                return logs_mod.render_app_logs(logs_mod.read_app_logs(
                    s, object, subobject, external_id, user, date_from,
                    date_to, lognumber, max_logs, problems_only), problems_only)
        return with_system(system, run)

    @tool("GetJobLog", group=GROUP)
    def get_job_log(system: str, job_name: str, job_count: str = "",
                    user: str = "", max_jobs: int = 5) -> str:
        """Read background job runs (SM37), newest first: status, start/end, user, plus the job log (last 200 lines) of the newest run or of job_count.

        Use when a background job failed or was canceled, or the user asks
        what a job did. Prefer GetAppLog for application logs (SLG1) the job
        wrote, ListDumps if it dumped.
        job_name is required ('*' allowed, e.g. "Z*"). job_count picks one
        run; user = who scheduled the job; max_jobs=5 (max 50).
        Needs allow_write and allow_debug (reads via a helper class in $TMP)."""
        def run(sys_obj):
            blocked = require_write(sys_obj)
            if blocked:
                return blocked
            with ctx.pool.use(sys_obj) as s:
                return logs_mod.render_job_logs(logs_mod.read_job_logs(
                    s, job_name, job_count, user, max_jobs))
        return with_system(system, run)

    @tool("RunUnitTests", group=GROUP)
    def run_unit_tests(system: str, object_type: str, name: str) -> str:
        """Run the ABAP Unit tests of one object (class, program, function group); returns PASS/FAIL per test method with the failure message, and totals.

        Use when the user asks to run tests or to check that a change did not
        break them. Prefer RunATC for static quality checks (it also runs
        unit tests, but is slower). Needs allow_debug."""
        def work(session, limit):
            rows = execute.run_unit_tests(session, object_type, name,
                                          timeout=limit)
            if not rows:
                return f"No test methods in {name.upper()}."
            lines = [f"{'PASS' if r['ok'] else 'FAIL'}  {r['name']}"
                     + (f" — {r['message']}" if r["message"] else "")
                     for r in rows]
            failed = sum(1 for r in rows if not r["ok"])
            lines.append(f"\n{len(rows)} tests, {failed} failed")
            return "\n".join(lines)

        return with_system(system, lambda sys_obj: execute_in_background(
            system, sys_obj, "RunUnitTests",
            lambda s: work(s, manager.exec_timeout(sys_obj))))

    return manager
