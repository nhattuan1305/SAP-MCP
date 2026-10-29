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


def test_allow_debug_off_blocks_every_tool(tmp_path):
    """Fail-safe: cờ tắt thì KHÔNG tool nào của nhóm D chạm được vào SAP."""
    mcp, _ = build(tmp_path, allow_debug=False)
    assert "allow_debug" in mcp.tools["RunClass"]("DEV", "zz_a")
    assert "allow_debug" in mcp.tools["DebuggerListen"]("DEV")
    assert "allow_debug" in mcp.tools["SetBreakpoint"]("DEV", "CLAS", "zz_a", 13)
    assert "allow_debug" in mcp.tools["DebuggerGetStack"]("DEV")


def test_unknown_system_is_reported_not_raised(tmp_path):
    mcp, _ = build(tmp_path)
    assert "không biết hệ" in mcp.tools["DebuggerPoll"]("KHONGCO")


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
    assert "chưa gắn" in mcp.tools["DebuggerStep"]("DEV", "stepOver")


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
    assert "dòng 3" in out, "không nói cho agent biết đã chọn dòng nào"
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
    assert out.startswith("Error") and "không thấy" in out


def test_set_breakpoint_still_takes_a_plain_line_number(tmp_path):
    mcp, seen = build_with_source(tmp_path)
    out = mcp.tools["SetBreakpoint"]("DEV", "PROG", "ZP", line=4)
    assert "start=4" in seen["body"]
    assert not out.startswith("Error")


def test_set_breakpoint_needs_a_line_or_a_statement(tmp_path):
    mcp, _ = build_with_source(tmp_path)
    out = mcp.tools["SetBreakpoint"]("DEV", "PROG", "ZP")
    assert out.startswith("Error") and "statement" in out
