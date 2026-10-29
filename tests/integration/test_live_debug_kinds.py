# tests/integration/test_live_debug_kinds.py
"""Các kiểu dừng ngoài breakpoint dòng, qua ĐÚNG lớp tool agent gọi.

Mỗi điều ở đây đã đo trên NW 758 và từng hỏng/thiếu: SetBreakpoint thứ hai
từng tắt im lặng cái thứ nhất; message/exception/watchpoint chưa có tool;
stepContinue tới hết từng trả 500.
"""
import pytest

from sap_mcp.adt import crud, edit
from sap_mcp.config.capabilities import Capabilities
from sap_mcp.tools import debug as debug_tools
from sap_mcp.tools._registry import ToolContext
from sap_mcp.transport.debug_pool import DebugSessionPool
from sap_mcp.transport.pool import SessionPool

pytestmark = pytest.mark.integration

CLASS_NAME = "ZZ_MCP_DBG_KINDS"
CLASS_SOURCE = """CLASS zz_mcp_dbg_kinds DEFINITION PUBLIC FINAL CREATE PUBLIC.
  PUBLIC SECTION.
    INTERFACES if_oo_adt_classrun.
ENDCLASS.

CLASS zz_mcp_dbg_kinds IMPLEMENTATION.
  METHOD if_oo_adt_classrun~main.
    DATA lt_rows TYPE STANDARD TABLE OF t000 WITH EMPTY KEY.
    SELECT * FROM t000 INTO TABLE @lt_rows.
    DATA(lv_total) = lines( lt_rows ).
    MESSAGE e001(00) WITH 'MCP' INTO DATA(lv_msg).
    TRY.
        RAISE EXCEPTION TYPE cx_sy_zerodivide.
      CATCH cx_sy_zerodivide.
    ENDTRY.
    out->write( |total={ lv_total } msg={ lv_msg }| ).
  ENDMETHOD.
ENDCLASS."""


class _MCP:
    def __init__(self):
        self.tools = {}


@pytest.fixture
def tools(session, debug_system, system):
    edit.write_source(session, "CLAS", CLASS_NAME, CLASS_SOURCE, package="$TMP")
    from sap_mcp.config.registry import SystemRegistry
    import os
    registry = SystemRegistry(os.environ.get("SAP_MCP_SYSTEMS", "systems.json"))
    pool = SessionPool()
    mcp = _MCP()

    def gate(name, group=None, expert=False):
        def deco(fn):
            mcp.tools[name] = fn
            return fn
        return deco

    manager = debug_tools.register(
        mcp, ToolContext(registry=registry, pool=pool, caps=Capabilities()),
        gate, DebugSessionPool())
    yield mcp.tools, system.name
    mcp.tools["DeleteBreakpoint"](system.name, "*")
    manager.close_all()
    pool.close_all()
    if crud.exists(session, "CLAS", CLASS_NAME):
        crud.delete(session, "CLAS", CLASS_NAME)


def test_message_exception_watchpoint_and_set_value(tools):
    t, sys_name = tools
    assert "KIND=12" in t["SetBreakpoint"](
        sys_name, kind="message", msg_id="00", msg_no="001", msg_type="E")
    out = t["SetBreakpoint"](sys_name, kind="exception",
                             exception="CX_SY_ZERODIVIDE")
    assert "1 previously set breakpoint(s) still active" in out, out

    assert t["DebuggerListen"](sys_name, 90).startswith("OK")
    assert "line 11" in t["RunClass"](sys_name, CLASS_NAME)   # MESSAGE line
    t["DebuggerAttach"](sys_name)

    rows = t["DebuggerGetVariables"](sys_name, ["LT_ROWS[1:2]-MANDT"])
    assert "LT_ROWS[1]-MANDT" in rows and "LT_ROWS[2]-MANDT" in rows
    assert "77" in t["DebuggerSetValue"](sys_name, "LV_TOTAL", "77")
    assert "LV_MSG" in t["DebuggerSetWatchpoint"](sys_name, "LV_MSG")

    assert ":12" in t["DebuggerStep"](sys_name, "stepContinue")   # watchpoint
    # Exception stop: SAP reports the RAISE line or the CATCH line (seen both).
    stop = t["DebuggerStep"](sys_name, "stepContinue")
    assert ":13" in stop or ":14" in stop, stop
    end = t["DebuggerStep"](sys_name, "stepContinue")
    assert "has finished" in end and "total=77 msg=MCP" in end, end
