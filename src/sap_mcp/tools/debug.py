# src/sap_mcp/tools/debug.py
"""Nhóm D — ABAP debugger. Tắt bằng SAP_MCP_DISABLED_GROUPS=D.

Toàn nhóm còn bị chặn thêm bởi cờ allow_debug của từng hệ (mặc định tắt):
RunClass thực thi ABAP tuỳ ý, hậu quả lớn hơn một lần ghi source.
"""
from ..adt import debugger as dbg
from ..adt import execute, runner
from ..adt import source as source_mod
from ..adt import uri as uri_mod
from ..adt.debug_session import DebugManager
from ..transport.debug_pool import DebugSessionPool
from . import format as fmt
from ._registry import (ToolContext, guard, require_debug, require_write,
                        resolve_system)

GROUP = "D"

# Thả debuggee xong, code còn phải chạy nốt phần sau breakpoint mới có output.
# Chờ ngần này rồi mới trả lời; lâu hơn thì đẩy sang DebuggerPoll.
WAIT_AFTER_RELEASE = 10.0


def register(mcp, ctx: ToolContext, tool,
             debug_pool: DebugSessionPool | None = None) -> DebugManager:
    """Đăng ký tool nhóm D. Trả về DebugManager để server dọn lúc tắt."""
    manager = DebugManager(debug_pool or DebugSessionPool())

    def with_system(system_name: str, fn):
        """Giải tên hệ, kiểm allow_debug, rồi chạy fn(system) trong guard."""
        system = resolve_system(ctx, system_name)
        if isinstance(system, str):
            return system
        blocked = require_debug(system)
        if blocked:
            return blocked
        return guard(system_name, lambda: fn(system))

    def in_session(system_name: str, fn):
        """Như with_system nhưng đòi đã attach, và chạy dưới khoá phiên debug."""
        def run(system):
            missing = manager.require_attached(system)
            if missing:
                return missing
            return manager.run_attached(system, fn)
        return with_system(system_name, run)

    def execute_in_background(system_name: str, system, label: str, work):
        """Chạy `work(session)` ở nền trên kênh thực thi rồi tường thuật.

        work được bọc guard NGAY TẠI ĐÂY vì nó chạy ở luồng khác: exception
        ném ra ở đó không có đường nào tới được agent, nó chỉ làm luồng chết
        lặng lẽ và tool báo "vẫn đang chạy" mãi mãi.
        """
        outcome = manager.run_and_wait(
            system, lambda s: guard(system_name, lambda: work(s)))
        return fmt.run_outcome(outcome, label)

    # --- breakpoint ---

    @tool("SetBreakpoint", group=GROUP)
    def set_breakpoint(system: str, object_type: str, name: str, line: int = 0,
                       statement: str = "", occurrence: int = 1,
                       condition: str = "") -> str:
        """Đặt breakpoint. Dòng phải là câu lệnh THỰC THI.

        Đặt vào dòng khai báo (DATA, TYPES, METHODS) sẽ bị SAP từ chối.

        Hai cách chỉ chỗ, chọn một:
          line=55              — số dòng, nếu bạn đã biết chắc
          statement="SELECT"   — server tự tìm dòng chứa chuỗi này và báo lại
                                 số dòng. Bỏ qua chú thích, nên không bao giờ
                                 rơi vào một dòng không thực thi được.
          occurrence=2         — lấy lần xuất hiện thứ 2 thay vì lần đầu.
        """
        def run(sys_obj):
            target_line, resolved = int(line), ""
            if statement.strip():
                text = manager.run_control(
                    sys_obj,
                    lambda s: source_mod.get_source(s, object_type, name))
                target_line, _ = source_mod.locate(text, statement, occurrence)
                hit = text.split("\n")[target_line - 1].strip()
                resolved = (f"\nkhớp {statement!r} ở dòng {target_line}: "
                            f"{hit[:70]}")
            if target_line < 1:
                raise ValueError(
                    "cần line >= 1, hoặc statement để server tự tìm dòng")
            target = uri_mod.root_path(object_type, name) + "/source/main"
            spec = {"kind": "line", "uri": target, "line": target_line}
            if condition.strip():
                spec["condition"] = condition.strip()
            rows = manager.run_control(
                sys_obj, lambda s: dbg.set_breakpoints(s, [spec]))
            # Không có tool liệt kê breakpoint (xem đầu Task 12), nên id này
            # là đường duy nhất để dọn — nhớ lại để tắt server còn xoá được.
            manager.remember_breakpoints(sys_obj, [r["id"] for r in rows])
            return fmt.breakpoints(rows) + resolved
        return with_system(system, run)

    @tool("DeleteBreakpoint", group=GROUP)
    def delete_breakpoint(system: str, breakpoint_id: str) -> str:
        """Xoá một breakpoint theo id do SetBreakpoint trả về."""
        def run(sys_obj):
            manager.run_control(
                sys_obj, lambda s: dbg.delete_breakpoint(s, breakpoint_id))
            manager.forget_breakpoint(sys_obj, breakpoint_id)
            return f"OK: đã xoá breakpoint {breakpoint_id[:60]}"
        return with_system(system, run)

    # --- listener ---

    @tool("DebuggerListen", group=GROUP)
    def debugger_listen(system: str, seconds: int = 0) -> str:
        """Bắt đầu chờ debuggee ở NỀN, trả về ngay.

        Trả về ngay là chủ ý: bạn phải gọi RunClass TRONG KHI listener đang
        chờ. Sau khi chạy code, gọi DebuggerPoll để xem đã bắt được chưa.

        seconds=0 (mặc định) dùng `debug_listen_seconds` của hệ.
        """
        def run(sys_obj):
            wait = int(seconds) or int(sys_obj.debug_listen_seconds)
            failed = manager.start_listen(sys_obj, seconds=wait)
            if failed:
                return failed
            return (f"OK: đang chờ debuggee trên hệ {sys_obj.name} "
                    f"(tối đa {wait}s).\n"
                    f"→ chạy code bằng RunClass, rồi gọi DebuggerPoll")
        return with_system(system, run)

    @tool("DebuggerPoll", group=GROUP)
    def debugger_poll(system: str) -> str:
        """Trạng thái phiên debug: idle/listening/caught/attached/timeout/error."""
        return with_system(system, lambda s: fmt.debug_state(manager.poll(s)))

    @tool("DebuggerStopListener", group=GROUP)
    def debugger_stop_listener(system: str) -> str:
        """Dừng listener nền mà không thả debuggee đang gắn."""
        def run(sys_obj):
            manager.stop(sys_obj)
            return f"OK: đã dừng listener trên hệ {sys_obj.name}"
        return with_system(system, run)

    # --- phiên debug ---

    @tool("DebuggerAttach", group=GROUP)
    def debugger_attach(system: str) -> str:
        """Gắn vào debuggee đã bắt được (xem DebuggerPoll)."""
        def run(sys_obj):
            failed = manager.attach(sys_obj)
            if failed:
                return failed
            return fmt.debug_state(manager.poll(sys_obj))
        return with_system(system, run)

    @tool("DebuggerDetach", group=GROUP)
    def debugger_detach(system: str) -> str:
        """Thả debuggee cho chạy tiếp tới hết và xoá trạng thái phiên.

        Trả về luôn kết quả của lần chạy đang dở, nếu nó kịp xong: đây là chỗ
        duy nhất lấy được output của RunReport/RunClass đã dừng ở breakpoint.
        """
        def run(sys_obj):
            manager.release(sys_obj)
            out = manager.take_run_output(sys_obj, wait=WAIT_AFTER_RELEASE)
            done = f"OK: đã thả debuggee trên hệ {sys_obj.name}"
            if out:
                return f"{done}\n\nKết quả lần chạy:\n{out}"
            if manager.is_running(sys_obj):
                return f"{done}\n(code đang chạy nốt — DebuggerPoll để lấy kết quả)"
            return done
        return with_system(system, run)

    @tool("DebuggerGetStack", group=GROUP)
    def debugger_get_stack(system: str) -> str:
        """Call stack tại điểm đang dừng."""
        return in_session(system, lambda s: fmt.debug_stack(dbg.get_stack(s)))

    @tool("DebuggerGetVariables", group=GROUP)
    def debugger_get_variables(system: str, names: list[str]) -> str:
        """Giá trị biến tại điểm đang dừng. Dùng ['@ROOT'] để lấy nhóm gốc."""
        return in_session(
            system, lambda s: fmt.debug_variables(dbg.get_variables(s, names)))

    @tool("DebuggerStep", group=GROUP)
    def debugger_step(system: str, step_type: str = "stepOver",
                      target_uri: str = "") -> str:
        """Bước một lần: stepInto/stepOver/stepReturn/stepContinue/
        stepRunToLine/stepJumpToLine."""
        def run(session):
            dbg.step(session, step_type, target_uri)
            return fmt.debug_stack(dbg.get_stack(session))
        return in_session(system, run)

    # --- thực thi ---

    @tool("RunClass", group=GROUP)
    def run_class(system: str, name: str) -> str:
        """Chạy một class implement IF_OO_ADT_CLASSRUN, trả output console.

        Đây là cơ chế F9 của Eclipse. Không chạy được report cổ điển có màn
        hình chọn — ADT REST không có endpoint cho việc đó.
        """
        def run(sys_obj):
            limit = manager.exec_timeout(sys_obj)
            return execute_in_background(
                system, sys_obj, "RunClass",
                lambda s: execute.run_class(s, name, timeout=limit)
                or "(class chạy xong, không có output)")
        return with_system(system, run)

    @tool("RunReport", group=GROUP)
    def run_report(system: str, name: str, parameters: dict | None = None,
                   variant: str = "",
                   max_rows: int = runner.DEFAULT_MAX_ROWS,
                   trace: bool = False) -> str:
        """Chạy report ABAP có selection-screen, trả về dữ liệu ALV.

        Đây cũng là cách DUY NHẤT để debug report: external breakpoint không
        bắt được phiên dialog của SE38, chỉ bắt được phiên external mà tool
        này tạo ra.

        parameters: {"S_BUKRS": "1000"} hoặc {"S_BUKRS": ["1000","2000"]} cho
        khoảng. Tên bắt đầu bằng S_ được hiểu là select-option. Không truyền
        parameters cùng lúc với variant.

        trace=True đo hiệu năng ĐÚNG lần chạy này (không phải các lệnh ghi
        tham số đi trước nó); sau đó dùng ListTraces + GetTrace để xem báo cáo
        SQL theo bảng.

        GHI vào SAP: tool này sửa một class trung gian trong $TMP, nên cần cả
        allow_write lẫn allow_debug.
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

    @tool("RunUnitTests", group=GROUP)
    def run_unit_tests(system: str, object_type: str, name: str) -> str:
        """Chạy ABAP Unit cho một object."""
        def work(session, limit):
            rows = execute.run_unit_tests(session, object_type, name,
                                          timeout=limit)
            if not rows:
                return f"Không có test method nào trong {name.upper()}."
            lines = [f"{'PASS' if r['ok'] else 'FAIL'}  {r['name']}"
                     + (f" — {r['message']}" if r["message"] else "")
                     for r in rows]
            failed = sum(1 for r in rows if not r["ok"])
            lines.append(f"\n{len(rows)} test, {failed} lỗi")
            return "\n".join(lines)

        return with_system(system, lambda sys_obj: execute_in_background(
            system, sys_obj, "RunUnitTests",
            lambda s: work(s, manager.exec_timeout(sys_obj))))

    return manager
