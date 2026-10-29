# tests/unit/test_tools_debug.py
import httpx
import pytest

from sap_mcp.config.capabilities import Capabilities
from sap_mcp.config.registry import SystemRegistry
from sap_mcp.tools import debug as debug_tools
from sap_mcp.tools._registry import ToolContext
from sap_mcp.transport.debug_pool import DebugSessionPool
from sap_mcp.transport.pool import SessionPool


class FakeMCP:
    def __init__(self):
        self.tools = {}

    def tool(self, name):
        def deco(fn):
            self.tools[name] = fn
            return fn
        return deco


def build(tmp_path, allow_debug=True, payload=b"<ok/>", allow_write=True):
    import json
    path = tmp_path / "systems.json"
    path.write_text(json.dumps({"DEV": {
        "url": "https://sap:44300", "username": "NHATPD",
        "allow_debug": allow_debug, "allow_write": allow_write}}),
        encoding="utf-8")

    def factory(_system):
        def handler(request):
            if request.headers.get("x-csrf-token") == "fetch":
                return httpx.Response(200, headers={"x-csrf-token": "T"})
            return httpx.Response(200, content=payload)
        return httpx.MockTransport(handler)

    ctx = ToolContext(registry=SystemRegistry(str(path)), pool=SessionPool(factory),
                      caps=Capabilities())
    mcp = FakeMCP()

    def gate(name, group=None, expert=False):
        def deco(fn):
            mcp.tools[name] = fn
            return fn
        return deco

    manager = debug_tools.register(mcp, ctx, gate, DebugSessionPool(factory))
    return mcp, manager


def test_every_tool_is_registered(tmp_path):
    mcp, _ = build(tmp_path)
    assert set(mcp.tools) >= {
        "DebuggerListen", "DebuggerPoll", "DebuggerStopListener",
        "DebuggerAttach", "DebuggerDetach", "DebuggerStep",
        "DebuggerGetStack", "DebuggerGetVariables",
        "SetBreakpoint", "DeleteBreakpoint", "RunClass", "RunUnitTests",
        "RunReport"}


def test_run_report_is_registered_in_group_d(tmp_path):
    mcp, _ = build(tmp_path)
    assert "RunReport" in mcp.tools


def test_run_report_blocked_when_debug_is_off(tmp_path):
    mcp, _ = build(tmp_path, allow_debug=False)
    assert "allow_debug" in mcp.tools["RunReport"]("DEV", "ZPG_DEMO_AI")


def test_run_report_blocked_when_write_is_off(tmp_path):
    """RunReport GHI vào SAP (sửa class trung gian) nên allow_debug là chưa
    đủ — phải qua cả cổng allow_write."""
    mcp, _ = build(tmp_path, allow_debug=True, allow_write=False)
    assert "allow_write" in mcp.tools["RunReport"]("DEV", "ZPG_DEMO_AI")


@pytest.mark.parametrize("name,args", [("GetAppLog", ()),
                                       ("GetJobLog", ("ZJOB",))])
def test_log_tools_need_debug_and_write(tmp_path, name, args):
    mcp, _ = build(tmp_path, allow_debug=False)
    assert "allow_debug" in mcp.tools[name]("DEV", *args)
    mcp, _ = build(tmp_path, allow_write=False)
    assert "allow_write" in mcp.tools[name]("DEV", *args)


def test_log_tools_render_runner_output(tmp_path, monkeypatch):
    from sap_mcp.adt import runner
    mcp, _ = build(tmp_path)
    monkeypatch.setattr(runner, "run_action", lambda *a, **k: runner.OUT_OK)
    assert mcp.tools["GetAppLog"]("DEV", object="Z*") == "OK: no application logs match."
    assert mcp.tools["GetJobLog"]("DEV", "ZJOB") == "OK: no jobs match."
    assert mcp.tools["GetJobLog"]("DEV", "").startswith("Error: job_name")


def test_allow_debug_off_blocks_every_tool(tmp_path):
    """Fail-safe: cờ tắt thì KHÔNG tool nào của nhóm D chạm được vào SAP."""
    mcp, _ = build(tmp_path, allow_debug=False)
    assert "allow_debug" in mcp.tools["RunClass"]("DEV", "zz_a")
    assert "allow_debug" in mcp.tools["DebuggerListen"]("DEV")
    assert "allow_debug" in mcp.tools["SetBreakpoint"]("DEV", "CLAS", "zz_a", 13)
    assert "allow_debug" in mcp.tools["DebuggerGetStack"]("DEV")


def test_unknown_system_is_reported_not_raised(tmp_path):
    mcp, _ = build(tmp_path)
    assert "unknown system" in mcp.tools["DebuggerPoll"]("KHONGCO")


def test_tools_never_raise_even_on_internal_error(tmp_path):
    """Bất biến của lớp tools: lỗi phải thành chuỗi, không được đứt phiên MCP.

    Phải BẬT attached trước khi gọi, nếu không lời gọi dừng ở nhánh 'chưa
    gắn debuggee' — cũng trả chuỗi 'Error:' nên test xanh, nhưng nó chưa hề
    chạm tới guard(). Đó là một test tự lừa mình.
    """
    from sap_mcp.config.registry import System

    mcp, manager = build(tmp_path)
    dev = System.from_dict("DEV", {"url": "https://sap:44300",
                                   "username": "NHATPD", "allow_debug": True})
    manager._state(dev).attached = True

    out = mcp.tools["DebuggerStep"]("DEV", "nhay_lung_tung")
    assert out.startswith("Error:")
    assert "step_type" in out, (
        "phải là lỗi ValueError từ debugger.step đi qua guard(), "
        f"không phải nhánh chưa-attach: {out!r}")


def test_step_before_attach_is_refused(tmp_path):
    mcp, _ = build(tmp_path)
    assert "is not attached" in mcp.tools["DebuggerStep"]("DEV", "stepOver")


def test_poll_starts_idle(tmp_path):
    mcp, _ = build(tmp_path)
    assert "idle" in mcp.tools["DebuggerPoll"]("DEV")


def test_set_breakpoint_builds_the_source_uri(tmp_path):
    bp = ('<?xml version="1.0" encoding="utf-8"?>'
          '<dbg:breakpoints xmlns:dbg="http://www.sap.com/adt/debugger" '
          'xmlns:adtcore="http://www.sap.com/adt/core">'
          '<breakpoint kind="line" id="BP1" '
          'adtcore:uri="/sap/bc/adt/oo/classes/zz_a/source/main#start=13"/>'
          '</dbg:breakpoints>').encode("utf-8")
    mcp, _ = build(tmp_path, payload=bp)
    out = mcp.tools["SetBreakpoint"]("DEV", "CLAS", "zz_a", 13)
    assert "BP1" in out and "13" in out


# --- SetBreakpoint theo câu lệnh, khỏi phải đoán số dòng ---

BP_OK = ('<?xml version="1.0" encoding="utf-8"?>'
         '<dbg:breakpoints xmlns:dbg="http://www.sap.com/adt/debugger" '
         'xmlns:adtcore="http://www.sap.com/adt/core">'
         '<breakpoint kind="line" id="KIND=0.LINE_NR=3" '
         'uri="/sap/bc/adt/programs/programs/ZP/source/main#start=3"/>'
         '</dbg:breakpoints>').encode("utf-8")

PROG = "\n".join([
    "REPORT zp.",
    "* SELECT nhac trong chu thich, khong thuc thi duoc",
    "  SELECT * FROM t001 INTO TABLE @DATA(lt).",
    "  WRITE 'x'.",
    "  SELECT * FROM t002 INTO TABLE @DATA(lt2).",
])


def build_with_source(tmp_path, source_text=PROG):
    """Như build() nhưng GET source trả về mã thật, để tool tự tìm dòng."""
    import json
    path = tmp_path / "systems.json"
    path.write_text(json.dumps({"DEV": {
        "url": "https://sap:44300", "username": "NHATPD",
        "allow_debug": True, "allow_write": True}}), encoding="utf-8")
    seen = {}

    def factory(_system):
        def handler(request):
            if request.headers.get("x-csrf-token") == "fetch":
                return httpx.Response(200, headers={"x-csrf-token": "T"})
            if request.method == "GET":
                return httpx.Response(200, text=source_text)
            seen["body"] = request.content.decode()
            return httpx.Response(200, content=BP_OK)
        return httpx.MockTransport(handler)

    ctx = ToolContext(registry=SystemRegistry(str(path)),
                      pool=SessionPool(factory), caps=Capabilities())
    mcp = FakeMCP()

    def gate(name, group=None, expert=False):
        def deco(fn):
            mcp.tools[name] = fn
            return fn
        return deco

    debug_tools.register(mcp, ctx, gate, DebugSessionPool(factory))
    return mcp, seen


def test_set_breakpoint_resolves_a_statement_to_a_line(tmp_path):
    mcp, seen = build_with_source(tmp_path)
    out = mcp.tools["SetBreakpoint"]("DEV", "PROG", "ZP", statement="SELECT")
    assert "start=3" in seen["body"], "gửi sai dòng cho SAP"
    assert "at line 3" in out, "không nói cho agent biết đã chọn dòng nào"
    assert not out.startswith("Error")


def test_set_breakpoint_never_lands_on_a_comment(tmp_path):
    """Dòng 2 chứa chữ SELECT nhưng là chú thích — SAP sẽ từ chối đặt
    breakpoint ở đó, và triệu chứng chỉ là 'không bắt được gì'."""
    mcp, seen = build_with_source(tmp_path)
    mcp.tools["SetBreakpoint"]("DEV", "PROG", "ZP", statement="SELECT")
    assert "start=2" not in seen["body"]


def test_set_breakpoint_takes_the_nth_occurrence(tmp_path):
    mcp, seen = build_with_source(tmp_path)
    mcp.tools["SetBreakpoint"]("DEV", "PROG", "ZP", statement="SELECT",
                               occurrence=2)
    assert "start=5" in seen["body"]


def test_set_breakpoint_reports_a_statement_that_is_not_there(tmp_path):
    mcp, _ = build_with_source(tmp_path)
    out = mcp.tools["SetBreakpoint"]("DEV", "PROG", "ZP",
                                     statement="KHONG_CO_DAU")
    assert out.startswith("Error") and "not found" in out


def test_set_breakpoint_still_takes_a_plain_line_number(tmp_path):
    mcp, seen = build_with_source(tmp_path)
    out = mcp.tools["SetBreakpoint"]("DEV", "PROG", "ZP", line=4)
    assert "start=4" in seen["body"]
    assert not out.startswith("Error")


def test_set_breakpoint_needs_a_line_or_a_statement(tmp_path):
    mcp, _ = build_with_source(tmp_path)
    out = mcp.tools["SetBreakpoint"]("DEV", "PROG", "ZP")
    assert out.startswith("Error") and "statement" in out


def test_breakpoints_are_resent_because_sap_replaces_the_set(tmp_path):
    """Measured on 758: each POST replaces the whole set, so a second
    SetBreakpoint used to disarm the first one silently."""
    import json
    import re
    path = tmp_path / "systems.json"
    path.write_text(json.dumps({"DEV": {
        "url": "https://sap:44300", "username": "NHATPD",
        "allow_debug": True}}), encoding="utf-8")
    bodies = []

    def factory(_system):
        def handler(request):
            if request.headers.get("x-csrf-token") == "fetch":
                return httpx.Response(200, headers={"x-csrf-token": "T"})
            if request.method == "POST" and request.url.path.endswith("/breakpoints"):
                body = request.content.decode()
                bodies.append(body)
                sent = re.findall(r'clientId="(\d+)"[^>]*#start=(\d+)', body)
                # Reversed on purpose: rows must pair by clientId, not order.
                rows = "".join(f'<breakpoint kind="line" clientId="{c}" '
                               f'id="BP{n}" adtcore:uri="/x#start={n}"/>'
                               for c, n in reversed(sent))
                return httpx.Response(200, content=(
                    '<dbg:breakpoints xmlns:dbg="http://www.sap.com/adt/debugger" '
                    f'xmlns:adtcore="http://www.sap.com/adt/core">{rows}'
                    '</dbg:breakpoints>').encode())
            return httpx.Response(200, content=b"<ok/>")
        return httpx.MockTransport(handler)

    ctx = ToolContext(registry=SystemRegistry(str(path)),
                      pool=SessionPool(factory), caps=Capabilities())
    mcp = FakeMCP()

    def gate(name, group=None, expert=False):
        def deco(fn):
            mcp.tools[name] = fn
            return fn
        return deco

    debug_tools.register(mcp, ctx, gate, DebugSessionPool(factory))
    mcp.tools["SetBreakpoint"]("DEV", "CLAS", "zz_a", 13)
    out = mcp.tools["SetBreakpoint"]("DEV", "CLAS", "zz_a", 17)
    assert "#start=13" in bodies[1] and "#start=17" in bodies[1]
    assert "BP17" in out and "1 previously set breakpoint(s) still active" in out
    mcp.tools["DeleteBreakpoint"]("DEV", "BP13")
    mcp.tools["SetBreakpoint"]("DEV", "CLAS", "zz_a", 20)
    assert "#start=13" not in bodies[2]
    assert "#start=17" in bodies[2] and "#start=20" in bodies[2]


def test_message_and_exception_breakpoints_need_no_object():
    from sap_mcp.adt import debugger as dbg
    body = dbg.build_breakpoints_body(
        [{"kind": "message", "msg_id": "00", "msg_no": "001", "msg_type": "e"},
         {"kind": "exception", "exception": "cx_sy_zerodivide"},
         {"kind": "statement", "statement": "authority-check"}], "U", "T")
    assert 'clientId="0" kind="message"' in body and 'msgTy="E"' in body
    assert 'clientId="1" kind="exception"' in body
    assert 'exceptionClass="CX_SY_ZERODIVIDE"' in body
    assert 'statement="AUTHORITY-CHECK"' in body
    with pytest.raises(ValueError):
        dbg.build_breakpoints_body([{"kind": "message", "msg_id": "00"}], "U", "T")


def test_table_slices_expand_to_one_name_per_row():
    out = debug_tools._expand_rows(["LV_A", "LT_X[2:4]", "LT_Y[1:3]-BUKRS"])
    assert out == ["LV_A", "LT_X[2]", "LT_X[3]", "LT_X[4]",
                   "LT_Y[1]-BUKRS", "LT_Y[2]-BUKRS", "LT_Y[3]-BUKRS"]
    assert len(debug_tools._expand_rows(["LT_Z[1:5000]"])) == 100


def test_set_variable_and_watchpoint_requests():
    from sap_mcp.adt import debugger as dbg
    from sap_mcp.config.registry import System
    from sap_mcp.transport.session import AdtSession
    seen = []
    wp = (b'<dbg:watchpoints xmlns:dbg="http://www.sap.com/adt/debugger">'
          b'<watchpoint id="1" variableName="LV_TOTAL" procedure="MAIN">'
          b'<condition/><oldValue>12</oldValue><currentValue>99</currentValue>'
          b'</watchpoint></dbg:watchpoints>')

    def handler(request):
        if request.headers.get("x-csrf-token") == "fetch":
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        seen.append((request.method, request.url.path,
                     dict(request.url.params), request.content.decode()))
        return httpx.Response(200, content=wp if "watch" in request.url.path
                              else b"99")

    s = AdtSession(System.from_dict("DEV", {"url": "https://sap:44300"}),
                   transport=httpx.MockTransport(handler))
    assert dbg.set_variable(s, "lv_total", 99) == "99"
    assert seen[0][2]["method"] == "setVariableValue"
    assert seen[0][2]["variableName"] == "LV_TOTAL"
    assert seen[0][3] == "99"
    rows = dbg.set_watchpoint(s, "lv_total", "LV_TOTAL > 50")
    assert seen[1][2]["variableName"] == "LV_TOTAL"
    assert seen[1][2]["condition"] == "LV_TOTAL > 50"
    assert rows[0]["current"] == "99" and rows[0]["old"] == "12"


def test_detach_with_nothing_attached_says_so(tmp_path):
    mcp, _ = build(tmp_path)
    out = mcp.tools["DebuggerDetach"]("DEV")
    assert out.startswith("OK: nothing to detach") and "released" not in out


def test_unknown_breakpoint_id_is_refused_with_the_known_ids(tmp_path):
    mcp, _ = build(tmp_path)
    out = mcp.tools["DeleteBreakpoint"]("DEV", "KHONGCO123")
    assert out.startswith("Error: breakpoint id 'KHONGCO123' not found")
    assert "(none)" in out
